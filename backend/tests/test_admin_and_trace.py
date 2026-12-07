import hashlib
import hmac
import json
import os
import time
import unittest
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, patch
from uuid import UUID

os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///:memory:")
os.environ.setdefault("JWT_SECRET", "test-jwt-secret-at-least-32-chars-long")
os.environ.setdefault("FOSSAPAY_API_KEY", "fk_test_key")
os.environ.setdefault("FOSSAPAY_SECRET", "test_secret")
os.environ.setdefault("FOSSAPAY_WEBHOOK_SECRET", "whsec_test_secret")
os.environ.setdefault("PAJCASH_APIKEY", "paj_test_key")
os.environ.setdefault("PAJCASH_WEBHOOK_SECRET", "whsec_paj_test_secret")

import base58
import nacl.signing
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlmodel import SQLModel, select

import app.models  # noqa: F401
from app.models.admin import (
    AdminAuditLog,
    AdminRole,
    AdminUser,
    PajWebhookEvent,
    ProviderApiLog,
    RefundStatus,
)
from app.models.payment import (
    FiatPayment,
    FiatPaymentFlow,
    FiatPaymentStatus,
    MerchantBankAccount,
    PajOfframpOrder,
    PajOrderStatus,
    PaymentIntent,
    PaymentTraceEvent,
    SettlementTarget,
)
from app.models.payroll import PayrollGroup
from app.models.site import Site
from app.models.user import User
from app.routers.auth import create_jwt_token
from app.routers.dashboard import _load_recent_activity, _ngn_expression
from app.services.admin_auth import (
    ADMIN_WALLET_LOGIN_PREFIX,
    _hotp_code,
    create_admin_session,
    create_or_update_admin_user,
    decrypt_totp_secret,
    seed_admin_wallets,
)
from app.services.pajcash import PAJ_SOLANA_TOKENS, PajCashError, PajCashService
from app.services.payment import FossaPayError
from core.config import settings
from core.session import get_session
from main import app


def _new_wallet_keypair() -> tuple[nacl.signing.SigningKey, str]:
    signing_key = nacl.signing.SigningKey.generate()
    address = base58.b58encode(bytes(signing_key.verify_key)).decode("utf-8")
    return signing_key, address


def _sign_text(signing_key: nacl.signing.SigningKey, message: str) -> str:
    return base58.b58encode(signing_key.sign(message.encode("utf-8")).signature).decode("utf-8")


def _sign_paj_webhook(raw_body: bytes, secret: str = "whsec_paj_test_secret") -> dict[str, str]:
    timestamp = str(int(time.time()))
    digest = hmac.new(
        secret.encode("utf-8"),
        f"{timestamp}.".encode("utf-8") + raw_body,
        hashlib.sha256,
    ).hexdigest()
    return {"X-PAJ-Timestamp": timestamp, "X-PAJ-Signature": f"v1={digest}"}


class AdminAndTraceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with self.engine.begin() as conn:
            await conn.run_sync(SQLModel.metadata.create_all)
        self.session_factory = async_sessionmaker(
            self.engine, class_=AsyncSession, expire_on_commit=False
        )

        async def override_get_session():
            async with self.session_factory() as session:
                yield session

        app.dependency_overrides[get_session] = override_get_session
        self.client = TestClient(app)

    async def asyncTearDown(self) -> None:
        app.dependency_overrides.clear()
        self.client.close()
        await self.engine.dispose()

    def _merchant_header(self, user: User) -> dict[str, str]:
        token = create_jwt_token(str(user.id), user.address)
        return {"Authorization": f"Bearer {token}"}

    async def _create_merchant(self, address: str | None = None) -> User:
        async with self.session_factory() as db:
            _, generated = _new_wallet_keypair()
            user = User(address=address or generated)
            db.add(user)
            await db.commit()
            await db.refresh(user)
            return user

    async def _create_admin_with_header(
        self,
        *,
        email: str | None = None,
        password: str = "StrongAdminPass123!",
        role: str = AdminRole.SUPER_ADMIN.value,
        wallet_address: str | None = None,
    ) -> tuple[AdminUser, dict[str, str]]:
        async with self.session_factory() as db:
            admin = await create_or_update_admin_user(
                db,
                email=email or f"admin-{os.urandom(4).hex()}@yourveil.xyz",
                password=password,
                full_name="Ops Admin",
                wallet_address=wallet_address,
                role=role,
            )
            access, _, _ = await create_admin_session(
                db,
                admin=admin,
                auth_method="password",
                setup_only=False,
            )
            return admin, {"Authorization": f"Bearer {access}"}

    async def test_detached_admin_wallet_seed_setup_gate_totp_and_rbac(self) -> None:
        # Unauthenticated hits 401
        self.assertEqual(self.client.get("/v1/admin/overview").status_code, 401)

        # Merchant wallet JWT is isolated and rejected on /v1/admin/*, and /v1/auth/me exposes no isAdmin
        sk_merchant, merchant_addr = _new_wallet_keypair()
        merchant = await self._create_merchant(merchant_addr)
        merchant_headers = self._merchant_header(merchant)
        self.assertEqual(self.client.get("/v1/admin/overview", headers=merchant_headers).status_code, 401)
        me_merchant = self.client.get("/v1/auth/me", headers=merchant_headers)
        self.assertEqual(me_merchant.status_code, 200)
        self.assertNotIn("isAdmin", me_merchant.json())

        # Seed a wallet from env-style list via CLI helper
        sk_admin, seed_wallet = _new_wallet_keypair()
        async with self.session_factory() as db:
            seeded = await seed_admin_wallets(db, [seed_wallet])
            self.assertEqual(len(seeded), 1)
            self.assertTrue(seeded[0].must_complete_setup)

        # Non-seeded wallet cannot request admin challenge
        self.assertEqual(
            self.client.post("/v1/admin/auth/wallet/challenge", json={"address": merchant_addr}).status_code,
            403,
        )

        # Seeded wallet signs in -> receives setupOnly session that blocks /v1/admin/overview until email+password are set
        ch_res = self.client.post("/v1/admin/auth/wallet/challenge", json={"address": seed_wallet})
        self.assertEqual(ch_res.status_code, 200)
        msg = ch_res.json()["message"]
        self.assertTrue(msg.startswith(ADMIN_WALLET_LOGIN_PREFIX))
        sig = _sign_text(sk_admin, msg)

        w_login = self.client.post(
            "/v1/admin/auth/wallet/login",
            json={"address": seed_wallet, "signature": sig, "message": msg},
        )
        self.assertEqual(w_login.status_code, 200)
        self.assertTrue(w_login.json()["setupOnly"])
        setup_headers = {"Authorization": f"Bearer {w_login.json()['accessToken']}"}

        # Setup-only token blocked from admin operations
        blocked = self.client.get("/v1/admin/overview", headers=setup_headers)
        self.assertEqual(blocked.status_code, 403)
        self.assertEqual(blocked.json()["detail"], "admin_setup_required")

        # Complete credential setup (email + password) -> lifts setup gate immediately
        setup_res = self.client.post(
            "/v1/admin/auth/setup-credentials",
            json={
                "email": "lead@yourveil.xyz",
                "password": "VerySecurePassword!99",
                "fullName": "Lead Operator",
            },
            headers=setup_headers,
        )
        self.assertEqual(setup_res.status_code, 200)
        self.assertFalse(setup_res.json()["setupOnly"])
        full_headers = {"Authorization": f"Bearer {setup_res.json()['accessToken']}"}
        self.assertEqual(self.client.get("/v1/admin/overview", headers=full_headers).status_code, 200)

        # Enroll and verify TOTP 2FA
        totp_setup = self.client.post("/v1/admin/auth/totp/setup", headers=full_headers)
        self.assertEqual(totp_setup.status_code, 200)
        secret = totp_setup.json()["secret"]
        code = _hotp_code(secret, int(time.time()) // 30)
        totp_confirm = self.client.post(
            "/v1/admin/auth/totp/confirm",
            json={"code": code},
            headers=full_headers,
        )
        self.assertEqual(totp_confirm.status_code, 200)
        self.assertTrue(totp_confirm.json()["admin"]["totpEnabled"])

        # Password login now requires TOTP challenge completion
        pw_login = self.client.post(
            "/v1/admin/auth/login",
            json={"email": "lead@yourveil.xyz", "password": "VerySecurePassword!99"},
        )
        self.assertEqual(pw_login.status_code, 200)
        self.assertTrue(pw_login.json()["mfaRequired"])
        mfa_verify = self.client.post(
            "/v1/admin/auth/totp/verify",
            json={"mfaToken": pw_login.json()["mfaToken"], "code": code},
        )
        self.assertEqual(mfa_verify.status_code, 200)
        mfa_headers = {"Authorization": f"Bearer {mfa_verify.json()['accessToken']}"}
        self.assertEqual(self.client.get("/v1/admin/overview", headers=mfa_headers).status_code, 200)

        # Super admin creates a support admin; support admin cannot create team members or deactivate
        team_create = self.client.post(
            "/v1/admin/team",
            json={
                "email": "support@yourveil.xyz",
                "password": "SupportPassword!23",
                "fullName": "Support Agent",
                "role": "support",
            },
            headers=mfa_headers,
        )
        self.assertEqual(team_create.status_code, 201)
        support_login = self.client.post(
            "/v1/admin/auth/login",
            json={"email": "support@yourveil.xyz", "password": "SupportPassword!23"},
        )
        support_headers = {"Authorization": f"Bearer {support_login.json()['accessToken']}"}
        self.assertEqual(self.client.get("/v1/admin/overview", headers=support_headers).status_code, 200)
        self.assertEqual(
            self.client.post(
                "/v1/admin/team",
                json={"email": "x@yourveil.xyz", "password": "Password12345!", "role": "readonly"},
                headers=support_headers,
            ).status_code,
            403,
        )

        # Revoking support session via /v1/admin/sessions/{id} immediately blocks support token
        sess_list = self.client.get("/v1/admin/sessions", headers=mfa_headers)
        support_sess = next(
            s for s in sess_list.json()["items"] if s["adminEmail"] == "support@yourveil.xyz"
        )
        rev_res = self.client.delete(
            f"/v1/admin/sessions/{support_sess['id']}",
            headers=mfa_headers,
        )
        self.assertEqual(rev_res.status_code, 200)
        self.assertEqual(self.client.get("/v1/admin/overview", headers=support_headers).status_code, 401)

    async def test_paj_trace_layer_and_webhook_audit(self) -> None:
        merchant = await self._create_merchant()
        _, admin_headers = await self._create_admin_with_header(role=AdminRole.OPS_ADMIN.value)

        async with self.session_factory() as db:
            paj_service = PajCashService(api_key="paj_test_key")
            with patch.object(
                paj_service,
                "_request",
                new=AsyncMock(
                    side_effect=[
                        {
                            "id": "paj_acc_99",
                            "bank": "First Bank",
                            "accountName": "ADA OBI",
                            "accountNumber": "0025635480",
                            "address": merchant.address,
                        },
                        {
                            "id": "paj_ord_99",
                            "address": merchant.address,
                            "mint": PAJ_SOLANA_TOKENS["USDC"]["mint"],
                            "amount": 10,
                            "fiatAmount": 15000,
                            "rate": 1500,
                            "fee": 0.1,
                            "status": "INIT",
                            "chain": "SOLANA",
                        },
                        PajCashError("Offramp expired", status_code=404),
                    ]
                ),
            ):
                bank = await paj_service.register_bank_account(
                    db,
                    user_id=merchant.id,
                    bank_code="011",
                    account_number="0025635480",
                )
                order = await paj_service.create_offramp_order(
                    db,
                    user_id=merchant.id,
                    bank_code="011",
                    account_number="0025635480",
                    mint=PAJ_SOLANA_TOKENS["USDC"]["mint"],
                    token_symbol="USDC",
                    fiat_amount=15000,
                    bank_account_id=bank.id,
                    bank_name=bank.bank_name,
                    account_name=bank.account_name,
                )
                expired = await paj_service.reconcile_offramp_order(db, order)
                self.assertEqual(expired.status, PajOrderStatus.ERROR.value)

        # Invalid Paj webhook signature is recorded in paj_webhook_events even when returning 401
        bad_wh = self.client.post(
            "/v1/webhook/pajcash",
            content=json.dumps({"id": "paj_ord_99", "status": "COMPLETED"}),
            headers={"X-PAJ-Timestamp": str(int(time.time())), "X-PAJ-Signature": "v1=deadbeef"},
        )
        self.assertEqual(bad_wh.status_code, 401)

        # Valid Paj webhook matches and records event
        good_body = json.dumps({
            "id": "paj_ord_99",
            "status": "COMPLETED",
            "signature": "7" * 88,
        }).encode("utf-8")
        with patch.object(settings, "PAJCASH_WEBHOOK_SECRET", "whsec_paj_test_secret"):
            good_wh = self.client.post(
                "/v1/webhook/pajcash",
                content=good_body,
                headers=_sign_paj_webhook(good_body),
            )
        self.assertEqual(good_wh.status_code, 200)
        self.assertTrue(good_wh.json()["matched"])

        # Admin Paj trace endpoints surface order, traces, and both valid/invalid webhook hits
        orders_res = self.client.get("/v1/admin/paj/orders", headers=admin_headers)
        self.assertEqual(orders_res.status_code, 200)
        self.assertEqual(orders_res.json()["total"], 1)

        detail_res = self.client.get(f"/v1/admin/paj/orders/{order.id}", headers=admin_headers)
        self.assertEqual(detail_res.status_code, 200)
        trace_types = {t["eventType"] for t in detail_res.json()["traces"]}
        self.assertIn("paj_offramp_created", trace_types)
        self.assertIn("paj_order_expired_404", trace_types)
        self.assertIn("paj_webhook", trace_types)
        self.assertEqual(len(detail_res.json()["webhooks"]), 2)

        invalid_wh_res = self.client.get("/v1/admin/paj/webhooks?onlyInvalid=true", headers=admin_headers)
        self.assertEqual(invalid_wh_res.status_code, 200)
        self.assertEqual(invalid_wh_res.json()["total"], 1)
        self.assertFalse(invalid_wh_res.json()["items"][0]["signatureValid"])

    async def test_refund_threshold_dual_control_and_double_refund_guard(self) -> None:
        merchant = await self._create_merchant()
        _, ops1_headers = await self._create_admin_with_header(
            email="ops1@yourveil.xyz", role=AdminRole.OPS_ADMIN.value
        )
        _, ops2_headers = await self._create_admin_with_header(
            email="ops2@yourveil.xyz", role=AdminRole.OPS_ADMIN.value
        )

        async with self.session_factory() as db:
            intent = PaymentIntent(
                user_id=merchant.id,
                merchant_ref="DUP-RAIL-1",
                mint=settings.USDC_MINT,
                amount_atomic="15000000",
                amount_ngn="25000",
                rate_ngn_per_token="1500",
                recipient_address=merchant.address,
                receive_mode="public",
                settlement_target=SettlementTarget.CRYPTO.value,
                status="funded",
                paid_via="crypto",
                fund_signature="8" * 88,
            )
            db.add(intent)
            await db.flush()
            checkout = FiatPayment(
                user_id=merchant.id,
                payment_intent_id=intent.id,
                flow=FiatPaymentFlow.CHECKOUT.value,
                reference="CHK-DUP-1",
                idempotency_key="chk-dup-1",
                fossapay_id="fp_chk_dup_1",
                amount="25000",
                received_amount="25000",
                status=FiatPaymentStatus.COMPLETED.value,
            )
            db.add(checkout)
            await db.commit()
            await db.refresh(intent)
            await db.refresh(checkout)

        # Refund <= ₦10,000 (₦5,000) does NOT require dual approval and can auto-execute
        async def fake_payout(_service, db_s, **kw):
            row = FiatPayment(
                user_id=kw["user_id"],
                payment_intent_id=kw["payment_intent_id"],
                flow=FiatPaymentFlow.PAYOUT.value,
                reference=kw["reference"],
                idempotency_key=kw["idempotency_key"],
                fossapay_id=f"fp_ref_{os.urandom(3).hex()}",
                amount=str(kw["amount_ngn"]),
                bank_code=kw["bank_code"],
                bank_name=kw["bank_name"],
                account_number=kw["account_number"],
                account_name=kw["account_name"],
                status=FiatPaymentStatus.PROCESSING.value,
            )
            db_s.add(row)
            await db_s.commit()
            await db_s.refresh(row)
            return row

        with (
            patch("app.services.refunds.FossaPayService.get_master_ngn_wallet", new=AsyncMock(return_value={"availableBalance": "100000"})),
            patch("app.services.refunds.FossaPayService.create_payout", new=fake_payout),
        ):
            small_res = self.client.post(
                "/v1/admin/refunds",
                json={
                    "paymentIntentId": str(intent.id),
                    "fiatPaymentId": str(checkout.id),
                    "rail": "fossapay_payout",
                    "reasonCode": "overpayment",
                    "reasonNote": "Partial NGN refund <= 10k",
                    "amountNgn": 5000,
                    "destinationBankCode": "058",
                    "destinationBankName": "GTBank",
                    "destinationAccountNumber": "0123456789",
                    "destinationAccountName": "Customer One",
                    "autoExecute": True,
                },
                headers=ops1_headers,
            )
            self.assertEqual(small_res.status_code, 201)
            self.assertFalse(small_res.json()["requiresDualApproval"])
            self.assertEqual(small_res.json()["status"], RefundStatus.PROCESSING.value)

        # Refund > ₦10,000 (₦20,000) requires dual approval and cannot be executed by requester alone
        big_res = self.client.post(
            "/v1/admin/refunds",
            json={
                "paymentIntentId": str(intent.id),
                "fiatPaymentId": str(checkout.id),
                "rail": "fossapay_payout",
                "reasonCode": "duplicate_rail_payment",
                "reasonNote": "Customer paid both crypto and NGN checkout",
                "amountNgn": 20000,
                "destinationBankCode": "058",
                "destinationBankName": "GTBank",
                "destinationAccountNumber": "0123456789",
                "destinationAccountName": "Customer One",
                "autoExecute": True,
            },
            headers=ops1_headers,
        )
        self.assertEqual(big_res.status_code, 201)
        big_id = big_res.json()["id"]
        self.assertTrue(big_res.json()["requiresDualApproval"])
        self.assertEqual(big_res.json()["status"], RefundStatus.REQUESTED.value)

        # Double-refund exceeding remaining ₦0 is rejected (5000 + 20000 == 25000 already claimed)
        over_res = self.client.post(
            "/v1/admin/refunds",
            json={
                "paymentIntentId": str(intent.id),
                "fiatPaymentId": str(checkout.id),
                "rail": "fossapay_payout",
                "reasonCode": "other",
                "reasonNote": "Attempt double refund",
                "amountNgn": 1000,
                "destinationBankCode": "058",
                "destinationBankName": "GTBank",
                "destinationAccountNumber": "0123456789",
                "destinationAccountName": "Customer One",
            },
            headers=ops1_headers,
        )
        self.assertEqual(over_res.status_code, 409)

        # Requester cannot self-approve above ₦10,000
        self_app = self.client.post(
            f"/v1/admin/refunds/{big_id}/approve",
            json={"note": "Self approve attempt"},
            headers=ops1_headers,
        )
        self.assertEqual(self_app.status_code, 409)

        # Second admin approves & executes
        app_res = self.client.post(
            f"/v1/admin/refunds/{big_id}/approve",
            json={"note": "Verified duplicate rail on Solana"},
            headers=ops2_headers,
        )
        self.assertEqual(app_res.status_code, 200)
        self.assertEqual(app_res.json()["status"], RefundStatus.APPROVED.value)

        with (
            patch("app.services.refunds.FossaPayService.get_master_ngn_wallet", new=AsyncMock(return_value={"availableBalance": "100000"})),
            patch("app.services.refunds.FossaPayService.create_payout", new=fake_payout),
        ):
            exec_res = self.client.post(
                f"/v1/admin/refunds/{big_id}/execute",
                json={"note": "Disburse refund"},
                headers=ops2_headers,
            )
            self.assertEqual(exec_res.status_code, 200)
            self.assertEqual(exec_res.json()["status"], RefundStatus.PROCESSING.value)
            payout_id = exec_res.json()["payoutFiatPaymentId"]

        # FossaPay payout.completed webhook marks the refund completed
        async with self.session_factory() as db:
            payout_row = await db.get(FiatPayment, UUID(payout_id))
            payout_ref = payout_row.reference

        with patch("app.routers.webhook.verify_fossapay_webhook", return_value=True):
            wh_res = self.client.post(
                "/v1/webhook/fossapay",
                json={
                    "eventId": "evt_refund_done_1",
                    "eventType": "payout.completed",
                    "data": {
                        "payoutId": "fp_ref_done",
                        "reference": payout_ref,
                        "status": "completed",
                        "amount": "20000.00",
                    },
                },
            )
            self.assertEqual(wh_res.status_code, 200)

        refund_detail = self.client.get(f"/v1/admin/refunds/{big_id}", headers=ops2_headers)
        self.assertEqual(refund_detail.status_code, 200)
        self.assertEqual(refund_detail.json()["refund"]["status"], RefundStatus.COMPLETED.value)

        # Duplicate-rail anomaly clears once refund completes
        flow_res = self.client.get(f"/v1/admin/flows/{intent.id}", headers=ops2_headers)
        self.assertEqual(flow_res.status_code, 200)
        self.assertEqual(flow_res.json()["anomalies"], [])

    async def test_payout_failure_creates_trace_anomaly_and_admin_retry_recovers(self) -> None:
        merchant = await self._create_merchant()
        _, admin_headers = await self._create_admin_with_header(role=AdminRole.OPS_ADMIN.value)

        async with self.session_factory() as db:
            bank = MerchantBankAccount(
                user_id=merchant.id,
                paj_account_id="paj_acc_1",
                bank_code="999992",
                bank_name="OPay",
                account_number="8012345678",
                account_name="Ada Obi",
                solana_address="7EcDhSYGxXyscszYEp35KHN8vvw3svAuLKTzXwCFLtV",
                is_default=True,
            )
            db.add(bank)
            await db.commit()
            await db.refresh(bank)

        with (
            patch("app.services.payment_intents.get_rates", new=AsyncMock(return_value={"usdc": Decimal("1500"), "sol": Decimal("220000")})),
            patch("app.routers.payments.FossaPayService.create_checkout", new=AsyncMock(side_effect=self._persist_fake_checkout)),
        ):
            create_res = self.client.post(
                "/v1/payments/intents",
                json={
                    "merchantRef": "ORDER-TRACE-1",
                    "token": "USDC",
                    "amount_ngn": "5000",
                    "recipientAddress": merchant.address,
                    "receiveMode": "public",
                    "settlementTarget": "fiat",
                    "bankAccountId": str(bank.id),
                    "includeFiatCheckout": True,
                },
                headers=self._merchant_header(merchant),
            )
            self.assertEqual(create_res.status_code, 200)
            intent_id = create_res.json()["id"]
            checkout_ref = create_res.json()["fiatCheckout"]["reference"]

        with (
            patch("app.routers.webhook.verify_fossapay_webhook", return_value=True),
            patch("app.routers.payments.FossaPayService.create_payout", new=AsyncMock(side_effect=FossaPayError("Master wallet timeout", status_code=502))),
        ):
            wh = self.client.post(
                "/v1/webhook/fossapay",
                json={
                    "eventId": "evt_1001",
                    "eventType": "checkout.completed",
                    "data": {
                        "checkoutId": "chk_1001",
                        "reference": checkout_ref,
                        "status": "completed",
                        "amount": "5000.00",
                        "settlementAmount": "5000.00",
                    },
                },
            )
            self.assertEqual(wh.status_code, 200)

        anomalies_res = self.client.get("/v1/admin/flows?status=anomalies", headers=admin_headers)
        self.assertEqual(anomalies_res.status_code, 200)
        items = anomalies_res.json()["items"]
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["id"], intent_id)
        self.assertEqual(items[0]["recommendedAction"], "retry_payout")
        self.assertEqual(items[0]["anomalies"][0]["code"], "funded_without_payout")

        async def fake_completed_payout(_service, db_s, **kw):
            row = FiatPayment(
                user_id=kw["user_id"],
                payment_intent_id=kw["payment_intent_id"],
                flow=FiatPaymentFlow.PAYOUT.value,
                reference=kw["reference"],
                idempotency_key=kw["idempotency_key"],
                fossapay_id="pay_retry_1",
                amount=str(kw["amount_ngn"]),
                settlement_amount=str(kw["amount_ngn"]),
                bank_code=kw["bank_code"],
                bank_name=kw["bank_name"],
                account_number=kw["account_number"],
                account_name=kw["account_name"],
                status=FiatPaymentStatus.COMPLETED.value,
            )
            db_s.add(row)
            await db_s.commit()
            await db_s.refresh(row)
            return row

        with patch("app.routers.payments.FossaPayService.create_payout", new=fake_completed_payout):
            retry_res = self.client.post(
                f"/v1/admin/flows/{intent_id}/retry-payout",
                json={"note": "Retried after FossaPay 502 recovered"},
                headers=admin_headers,
            )
            self.assertEqual(retry_res.status_code, 200)
            detail = retry_res.json()
            self.assertEqual(detail["settlementStatus"], "settled")
            self.assertEqual(detail["anomalies"], [])

        # Audit log captured the payout retry
        audit_res = self.client.get("/v1/admin/audit-logs?action=flow_retry_payout", headers=admin_headers)
        self.assertEqual(audit_res.status_code, 200)
        self.assertGreaterEqual(audit_res.json()["total"], 1)

    async def _persist_fake_checkout(self, db_s: AsyncSession, **kw) -> FiatPayment:
        row = FiatPayment(
            user_id=kw["user_id"],
            payment_intent_id=kw["payment_intent_id"],
            flow=FiatPaymentFlow.CHECKOUT.value,
            reference=kw["reference"],
            idempotency_key=f"chk:{kw['reference']}",
            fossapay_id=f"fp_{kw['reference']}",
            amount=str(kw["amount_ngn"]),
            bank_name="Wema Bank",
            account_number="9988776655",
            account_name="Veil Checkout",
            status=FiatPaymentStatus.PENDING.value,
        )
        db_s.add(row)
        await db_s.commit()
        await db_s.refresh(row)
        return row

    async def test_expired_intent_pre_expiry_tx_reconciles_and_direct_crypto_flags_accurately(self) -> None:
        merchant = await self._create_merchant()
        _, admin_headers = await self._create_admin_with_header(role=AdminRole.OPS_ADMIN.value)
        payer_sig = "5" * 88
        now = datetime.now(timezone.utc).replace(tzinfo=None)

        async with self.session_factory() as db:
            bank = MerchantBankAccount(
                user_id=merchant.id,
                paj_account_id="paj_acc_2",
                bank_code="999992",
                bank_name="OPay",
                account_number="8099998888",
                account_name="Chidi",
                solana_address="7EcDhSYGxXyscszYEp35KHN8vvw3svAuLKTzXwCFLtV",
                is_default=True,
            )
            db.add(bank)
            await db.commit()
            await db.refresh(bank)

            intent = PaymentIntent(
                user_id=merchant.id,
                merchant_ref="EXP-PRE-1",
                mint=settings.USDC_MINT,
                amount_atomic="10000000",
                amount_ngn="15000",
                rate_ngn_per_token="1500",
                recipient_address=merchant.address,
                receive_mode="public",
                settlement_target=SettlementTarget.FIAT.value,
                bank_account_id=bank.id,
                status="failed",
                failure_reason="expired",
                created_at=now - timedelta(minutes=40),
                updated_at=now - timedelta(minutes=5),
                expires_at=datetime.now(timezone.utc) - timedelta(minutes=5),
            )
            db.add(intent)
            await db.commit()
            await db.refresh(intent)

        with patch("app.routers.admin.verify_transfer", new=AsyncMock(return_value=True)):
            dry_res = self.client.post(
                f"/v1/admin/flows/{intent.id}/verify-signature",
                json={"signature": payer_sig, "rail": "direct", "dryRun": True},
                headers=admin_headers,
            )
            self.assertEqual(dry_res.status_code, 200)
            self.assertTrue(dry_res.json()["matchedWithMemo"])
            self.assertFalse(dry_res.json()["applied"])

            apply_res = self.client.post(
                f"/v1/admin/flows/{intent.id}/verify-signature",
                json={"signature": payer_sig, "rail": "direct", "dryRun": False, "note": "Customer sent direct to merchant"},
                headers=admin_headers,
            )
            self.assertEqual(apply_res.status_code, 200)
            self.assertTrue(apply_res.json()["applied"])
            flow = apply_res.json()["flow"]
            self.assertEqual(flow["intentStatus"], "funded")
            self.assertEqual(flow["paidVia"], "crypto")
            self.assertEqual(flow["settlementStatus"], "settled")
            self.assertEqual(flow["anomalies"][0]["code"], "direct_crypto_on_fiat_intent")

        async with self.session_factory() as db:
            activity = await _load_recent_activity(db, merchant.id, _ngn_expression())
        act = activity[0]
        self.assertEqual(act["paid_via"], "crypto")
        self.assertEqual(act["settlement_status"], "settled")

    async def test_admin_payroll_merchants_and_unlinked_fiat_endpoints(self) -> None:
        merchant = await self._create_merchant()
        _, admin_headers = await self._create_admin_with_header(role=AdminRole.OPS_ADMIN.value)

        async with self.session_factory() as db:
            group = PayrollGroup(
                user_id=merchant.id,
                employer_ref="PAY-ADMIN-1",
                title="March Ops",
                token="SOL",
                release_at=datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(days=1),
                recipients_json='[{"name":"Tunde","walletAddress":"11111111111111111111111111111111","amountNgn":"50000","amountAtomic":"500000000"}]',
                status="locked",
                vault_signature="4" * 88,
            )
            standalone = FiatPayment(
                user_id=merchant.id,
                payment_intent_id=None,
                flow=FiatPaymentFlow.PAYOUT.value,
                reference="STANDALONE-PAYOUT-1",
                idempotency_key="standalone-1",
                amount="25000",
                bank_name="GTBank",
                account_number="0123456789",
                account_name="Vendor",
                status=FiatPaymentStatus.PROCESSING.value,
            )
            db.add(group)
            db.add(standalone)
            await db.commit()

        payroll_res = self.client.get("/v1/admin/payroll", headers=admin_headers)
        self.assertEqual(payroll_res.status_code, 200)
        self.assertEqual(payroll_res.json()["total"], 1)
        self.assertEqual(payroll_res.json()["items"][0]["totalAmountNgn"], "50000")

        unlinked_res = self.client.get("/v1/admin/unlinked-fiat", headers=admin_headers)
        self.assertEqual(unlinked_res.status_code, 200)
        self.assertEqual(unlinked_res.json()["total"], 1)
        self.assertEqual(unlinked_res.json()["items"][0]["reference"], "STANDALONE-PAYOUT-1")

        # Suspend merchant blocks new payment intents
        susp_res = self.client.post(
            f"/v1/admin/merchants/{merchant.id}/suspend",
            json={"suspended": True, "reason": "Chargeback review"},
            headers=admin_headers,
        )
        self.assertEqual(susp_res.status_code, 200)
        self.assertTrue(susp_res.json()["isSuspended"])
        blocked_intent = self.client.post(
            "/v1/payments/intents",
            json={
                "merchantRef": "BLOCKED-1",
                "token": "USDC",
                "amount_ngn": "1000",
                "recipientAddress": merchant.address,
                "receiveMode": "public",
                "settlementTarget": "crypto",
            },
            headers=self._merchant_header(merchant),
        )
        self.assertEqual(blocked_intent.status_code, 403)

    async def test_site_reassignment_updates_owner_writes_trace_and_audit(self) -> None:
        owner_a = await self._create_merchant()
        owner_b = await self._create_merchant()
        _, ops_headers = await self._create_admin_with_header(role=AdminRole.OPS_ADMIN.value)
        _, support_headers = await self._create_admin_with_header(role=AdminRole.SUPPORT.value)

        async with self.session_factory() as db:
            site = Site(
                owner_id=owner_a.id,
                name="Ada Kitchen",
                slug="ada-kitchen",
                status="published",
            )
            db.add(site)
            await db.commit()
            await db.refresh(site)

        # Support role cannot reassign sites
        forbidden = self.client.post(
            f"/v1/admin/sites/{site.id}/reassign",
            json={"ownerId": str(owner_b.id), "reason": "Transfer"},
            headers=support_headers,
        )
        self.assertEqual(forbidden.status_code, 403)

        # Ops admin reassigns to existing merchant owner_b
        reassign_res = self.client.post(
            f"/v1/admin/sites/{site.id}/reassign",
            json={"ownerAddress": owner_b.address, "reason": "Merchant transfer request"},
            headers=ops_headers,
        )
        self.assertEqual(reassign_res.status_code, 200)
        body = reassign_res.json()
        self.assertEqual(body["ownerId"], str(owner_b.id))
        self.assertEqual(body["ownerAddress"], owner_b.address)
        self.assertEqual(body["previousOwnerId"], str(owner_a.id))

        # New owner sees the site on /v1/sites, previous owner does not
        b_sites = self.client.get("/v1/sites", headers=self._merchant_header(owner_b))
        self.assertEqual(b_sites.status_code, 200)
        self.assertEqual(len(b_sites.json()), 1)
        a_sites = self.client.get("/v1/sites", headers=self._merchant_header(owner_a))
        self.assertEqual(a_sites.status_code, 200)
        self.assertEqual(len(a_sites.json()), 0)

        # Reassigning to a brand-new valid Solana wallet creates User and transfers ownership
        _, fresh_wallet = _new_wallet_keypair()
        fresh_res = self.client.post(
            f"/v1/admin/sites/{site.id}/reassign",
            json={"ownerAddress": fresh_wallet, "reason": "Onboarded new store wallet"},
            headers=ops_headers,
        )
        self.assertEqual(fresh_res.status_code, 200)
        self.assertEqual(fresh_res.json()["ownerAddress"], fresh_wallet)

        # Suspended owner cannot receive a site
        self.client.post(
            f"/v1/admin/merchants/{owner_a.id}/suspend",
            json={"suspended": True, "reason": "Fraud hold"},
            headers=ops_headers,
        )
        susp_res = self.client.post(
            f"/v1/admin/sites/{site.id}/reassign",
            json={"ownerId": str(owner_a.id)},
            headers=ops_headers,
        )
        self.assertEqual(susp_res.status_code, 409)

        # Trace event & audit log recorded
        async with self.session_factory() as db:
            traces = (
                await db.execute(
                    select(PaymentTraceEvent).where(PaymentTraceEvent.site_id == site.id)
                )
            ).scalars().all()
            audits = (
                await db.execute(
                    select(AdminAuditLog).where(AdminAuditLog.action == "site_reassigned")
                )
            ).scalars().all()
        self.assertEqual(len(traces), 2)
        self.assertEqual(len(audits), 2)

    async def test_merchant_email_profile_search_and_site_reassignment_by_email(self) -> None:
        owner_a = await self._create_merchant()
        owner_b = await self._create_merchant()
        _, ops_headers = await self._create_admin_with_header(role=AdminRole.OPS_ADMIN.value)

        # Merchant sets own email via settings profile endpoint & auth/me exposes it
        set_email_res = self.client.patch(
            "/v1/settings/profile",
            json={"email": "Alice@Shop.NG"},
            headers=self._merchant_header(owner_a),
        )
        self.assertEqual(set_email_res.status_code, 200)
        self.assertEqual(set_email_res.json()["email"], "alice@shop.ng")

        me_res = self.client.get("/v1/auth/me", headers=self._merchant_header(owner_a))
        self.assertEqual(me_res.status_code, 200)
        self.assertEqual(me_res.json()["email"], "alice@shop.ng")

        # Invalid or duplicate merchant emails rejected
        invalid_res = self.client.patch(
            "/v1/settings/profile",
            json={"email": "not-an-email"},
            headers=self._merchant_header(owner_b),
        )
        self.assertEqual(invalid_res.status_code, 422)

        dup_res = self.client.patch(
            "/v1/settings/profile",
            json={"email": "alice@shop.ng"},
            headers=self._merchant_header(owner_b),
        )
        self.assertEqual(dup_res.status_code, 409)

        # Ops admin assigns email to owner_b via PATCH /v1/admin/merchants/{id}
        admin_set_res = self.client.patch(
            f"/v1/admin/merchants/{owner_b.id}",
            json={"email": "OwnerB@Market.io"},
            headers=ops_headers,
        )
        self.assertEqual(admin_set_res.status_code, 200)
        self.assertEqual(admin_set_res.json()["email"], "ownerb@market.io")

        # Duplicate email rejected in admin endpoint too
        admin_dup_res = self.client.patch(
            f"/v1/admin/merchants/{owner_b.id}",
            json={"email": "alice@shop.ng"},
            headers=ops_headers,
        )
        self.assertEqual(admin_dup_res.status_code, 409)

        # Create payment intent & site under owner_a
        intent_res = self.client.post(
            "/v1/payments/intents",
            json={
                "merchantRef": "EMAIL-FLOW-1",
                "token": "USDC",
                "amount_ngn": "1000",
                "recipientAddress": owner_a.address,
                "receiveMode": "public",
                "settlementTarget": "crypto",
            },
            headers=self._merchant_header(owner_a),
        )
        self.assertEqual(intent_res.status_code, 200)
        intent_id = intent_res.json()["id"]
        async with self.session_factory() as db:
            site = Site(
                owner_id=owner_a.id,
                name="Alice Storefront",
                slug="alice-storefront",
                status="published",
            )
            db.add(site)
            await db.commit()
            await db.refresh(site)

        # Admin searches merchants & flows by email
        merch_search = self.client.get(
            "/v1/admin/merchants?q=ownerb@market.io",
            headers=ops_headers,
        )
        self.assertEqual(merch_search.status_code, 200)
        self.assertEqual(merch_search.json()["total"], 1)
        self.assertEqual(merch_search.json()["items"][0]["id"], str(owner_b.id))
        self.assertEqual(merch_search.json()["items"][0]["email"], "ownerb@market.io")

        flow_search = self.client.get(
            "/v1/admin/flows?q=alice@shop.ng",
            headers=ops_headers,
        )
        self.assertEqual(flow_search.status_code, 200)
        self.assertEqual(flow_search.json()["total"], 1)
        self.assertEqual(flow_search.json()["items"][0]["id"], intent_id)
        self.assertEqual(flow_search.json()["items"][0]["merchantEmail"], "alice@shop.ng")

        # Reassign site to owner_b using ownerEmail
        reassign_res = self.client.post(
            f"/v1/admin/sites/{site.id}/reassign",
            json={"ownerEmail": "OwnerB@Market.io", "reason": "Transfer by email"},
            headers=ops_headers,
        )
        self.assertEqual(reassign_res.status_code, 200)
        reassign_body = reassign_res.json()
        self.assertEqual(reassign_body["ownerId"], str(owner_b.id))
        self.assertEqual(reassign_body["ownerEmail"], "ownerb@market.io")
        self.assertEqual(reassign_body["previousOwnerEmail"], "alice@shop.ng")

        # Unknown ownerEmail returns 404
        missing_res = self.client.post(
            f"/v1/admin/sites/{site.id}/reassign",
            json={"ownerEmail": "nobody@unknown.test"},
            headers=ops_headers,
        )
        self.assertEqual(missing_res.status_code, 404)

        # /v1/admin/sites includes ownerEmail and audit log records merchant_email_updated
        sites_res = self.client.get("/v1/admin/sites", headers=ops_headers)
        self.assertEqual(sites_res.status_code, 200)
        self.assertEqual(sites_res.json()["items"][0]["ownerEmail"], "ownerb@market.io")

        async with self.session_factory() as db:
            email_audits = (
                await db.execute(
                    select(AdminAuditLog).where(AdminAuditLog.action == "merchant_email_updated")
                )
            ).scalars().all()
        self.assertEqual(len(email_audits), 1)


if __name__ == "__main__":
    unittest.main()
