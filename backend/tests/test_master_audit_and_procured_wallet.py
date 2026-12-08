import hashlib
import hmac
import json
import os
import unittest
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, patch
from uuid import uuid4

os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///:memory:")
os.environ.setdefault("JWT_SECRET", "test-jwt-secret-at-least-32-chars-long")
os.environ.setdefault("FOSSAPAY_API_KEY", "fk_test_key")
os.environ.setdefault("FOSSAPAY_SECRET", "test_secret")
os.environ.setdefault("FOSSAPAY_WEBHOOK_SECRET", "whsec_test_secret")
os.environ.setdefault("PAJCASH_APIKEY", "paj_test_key")
os.environ.setdefault("PAJCASH_WEBHOOK_SECRET", "whsec_paj_test_secret")

import jwt
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlmodel import SQLModel, select

import app.models  # noqa: F401
from app.models.admin import AdminAuditLog, AdminRole
from app.models.payment import (
    FiatPayment,
    FiatPaymentFlow,
    FiatPaymentStatus,
    MerchantBankAccount,
    PaymentIntent,
)
from app.models.user import User
from app.routers.admin import router as admin_router
from app.routers.dashboard import router as dashboard_router
from app.routers.payments import router as payments_router
from app.routers.settings import router as settings_router
from app.routers.webhook import router as webhook_router
from app.services.admin_auth import create_admin_session, create_or_update_admin_user
from app.services.settlement_accounting import run_scheduled_payout_sweep
from core.config import settings
from core.session import get_session

app = FastAPI()
app.include_router(settings_router, prefix="/v1")
app.include_router(payments_router, prefix="/v1")
app.include_router(dashboard_router, prefix="/v1")
app.include_router(webhook_router, prefix="/v1")
app.include_router(admin_router, prefix="/v1")


def _sign_fossapay(data: dict) -> str:
    payload = json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hmac.new(
        settings.FOSSAPAY_WEBHOOK_SECRET.encode("utf-8"), payload, hashlib.sha256
    ).hexdigest()


def _user_headers(user: User) -> dict[str, str]:
    now = datetime.now(timezone.utc)
    token = jwt.encode(
        {
            "sub": str(user.id),
            "address": user.address,
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(hours=1)).timestamp()),
        },
        settings.JWT_SECRET,
        algorithm="HS256",
    )
    return {"Authorization": f"Bearer {token}"}


class MasterAuditAndProcuredWalletTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.engine = create_async_engine(
            "sqlite+aiosqlite:///:memory:",
            connect_args={"check_same_thread": False},
        )
        self.session_factory = async_sessionmaker(
            self.engine, class_=AsyncSession, expire_on_commit=False
        )
        async with self.engine.begin() as conn:
            await conn.run_sync(SQLModel.metadata.create_all)

        async def override_get_session():
            async with self.session_factory() as session:
                yield session

        app.dependency_overrides[get_session] = override_get_session
        self.client = TestClient(app)

    async def asyncTearDown(self) -> None:
        app.dependency_overrides.clear()
        await self.engine.dispose()

    async def _seed_user_with_bank(self, email: str, address: str) -> tuple[User, MerchantBankAccount]:
        async with self.session_factory() as db:
            user = User(address=address, email=email)
            db.add(user)
            await db.commit()
            await db.refresh(user)
            bank = MerchantBankAccount(
                user_id=user.id,
                paj_account_id=f"paj_acc_{uuid4().hex[:8]}",
                bank_code="058",
                bank_name="GTBank",
                account_number="0123456789",
                account_name="Test Merchant",
                solana_address=address,
                is_default=True,
            )
            db.add(bank)
            await db.commit()
            await db.refresh(bank)
            return user, bank

    async def _seed_admin_headers(self) -> dict[str, str]:
        async with self.session_factory() as db:
            admin = await create_or_update_admin_user(
                db,
                email="audit@yourveil.xyz",
                password="Password123!",
                full_name="Audit Ops",
                role=AdminRole.OPS_ADMIN.value,
            )
            tok, _, _ = await create_admin_session(
                db, admin=admin, auth_method="password", setup_only=False
            )
            return {"Authorization": f"Bearer {tok}"}

    @patch("app.routers.payments.notify_merchant_payment_received", new_callable=AsyncMock)
    @patch("app.services.payment_intents.get_rates", new_callable=AsyncMock)
    @patch("app.services.payment.FossaPayService._request", new_callable=AsyncMock)
    async def test_master_wallet_audit_scheduled_sweep_and_collection_vs_settled(
        self,
        mock_fp: AsyncMock,
        mock_rates: AsyncMock,
        _mock_wa: AsyncMock,
    ) -> None:
        mock_rates.return_value = {"usdc": Decimal("1500"), "sol": Decimal("200000"), "asOf": "2026-12-07T00:00:00Z"}
        merchant, bank = await self._seed_user_with_bank(
            "sched@shop.ng", "11111111111111111111111111111111"
        )
        admin_headers = await self._seed_admin_headers()
        headers = _user_headers(merchant)

        # Configure scheduled daily payouts with min NGN threshold 6000
        pref_res = self.client.patch(
            "/v1/settings/payout-preferences",
            json={"payout_mode": "scheduled", "payout_schedule": "daily", "payout_min_ngn": 6000},
            headers=headers,
        )
        self.assertEqual(pref_res.status_code, 200)
        self.assertEqual(pref_res.json()["payout_mode"], "scheduled")
        self.assertEqual(pref_res.json()["payout_schedule"], "daily")

        fp_calls: list[tuple[str, str, dict | None]] = []

        async def fp_side_effect(method, path, **kwargs):
            body = kwargs.get("json_body") or {}
            fp_calls.append((method, path, body))
            if path == "/api/v1/checkouts":
                amt = int(body["amount"])
                return {
                    "data": {
                        "checkoutId": f"chk_{uuid4().hex[:8]}",
                        "reference": body["reference"],
                        "status": "pending",
                        "amount": amt,
                        "fee": 100,
                        "amountPayable": amt,
                        "settlementAmount": amt - 100,
                        "feeBearer": "merchant",
                        "account": {
                            "type": "order_wallet",
                            "bankName": "Wema Bank",
                            "accountName": "Veil Checkout",
                            "accountNumber": "7812345678",
                        },
                    }
                }
            if path == "/api/v1/wallets/fiat/master":
                return {"data": {"availableBalance": "7800", "currency": "NGN"}}
            if path == "/api/v1/payouts":
                return {
                    "data": {
                        "payoutId": f"pay_{uuid4().hex[:8]}",
                        "reference": body["reference"],
                        "status": "completed",
                        "amount": body["amount"],
                        "totalDebited": body["amount"],
                    }
                }
            return {"data": {}}

        mock_fp.side_effect = fp_side_effect

        # 2 fiat intents paid on Master Wallet (4000 each gross -> 3900 each net, total 7800 net)
        intent_ids: list[str] = []
        for idx in (1, 2):
            intent_res = self.client.post(
                "/v1/payments/intents",
                json={
                    "merchantRef": f"SCHED-{idx}",
                    "token": "USDC",
                    "amount_ngn": "4000",
                    "recipientAddress": merchant.address,
                    "settlementTarget": "fiat",
                    "bankAccountId": str(bank.id),
                    "includeFiatCheckout": True,
                    "feeBearer": "merchant",
                },
                headers=headers,
            )
            self.assertEqual(intent_res.status_code, 200)
            intent_json = intent_res.json()
            intent_ids.append(intent_json["id"])
            chk_ref = intent_json["fiatCheckout"]["reference"]
            # Must NOT attach splitCode because ordinary user hasn't procured wallet
            self.assertIsNone(intent_json["fiatCheckout"]["splitCode"])

            wh_data = {
                "checkoutId": intent_json["fiatCheckout"]["fossapayId"],
                "reference": chk_ref,
                "status": "completed",
                "amount": 4000,
                "fee": 100,
                "settlementAmount": 3900,
                "receivedAmount": 4000,
                "feeBearer": "merchant",
            }
            wh_res = self.client.post(
                "/v1/webhook/fossapay",
                json={"eventId": f"evt_{idx}_{uuid4().hex[:6]}", "eventType": "checkout.completed", "data": wh_data},
                headers={"x-fossapay-signature": _sign_fossapay(wh_data)},
            )
            self.assertEqual(wh_res.status_code, 200)

        # Scheduled mode must hold funds in Master Wallet instead of paying immediately
        payout_calls_before = [c for c in fp_calls if c[1] == "/api/v1/payouts"]
        self.assertEqual(len(payout_calls_before), 0)

        # User collection vs settlement summary reflects exact collected (8000), fees (200), settled (0), pending (7800)
        sum_res = self.client.get("/v1/payments/fiat/summary", headers=headers)
        self.assertEqual(sum_res.status_code, 200)
        summary = sum_res.json()
        self.assertEqual(summary["grossCollectedNgn"], "8000")
        self.assertEqual(summary["checkoutFeesNgn"], "200")
        self.assertEqual(summary["totalSettledNgn"], "0")
        self.assertEqual(summary["masterWallet"]["pendingBalanceNgn"], "7800")
        self.assertEqual(summary["masterWallet"]["pendingIntentCount"], 2)

        # Intent list exposes collected/settled/custodyMode cleanly
        intents_res = self.client.get("/v1/payments/intents", headers=headers)
        self.assertEqual(intents_res.status_code, 200)
        first_it = intents_res.json()[0]
        self.assertEqual(first_it["custodyMode"], "master_wallet")
        self.assertEqual(first_it["collectionAmountNgn"], "4000")
        self.assertEqual(first_it["checkoutFeeNgn"], "100")
        self.assertEqual(first_it["settledAmountNgn"], "0")
        self.assertEqual(first_it["pendingSettlementNgn"], "3900")

        # Admin master-wallet audit sees exact live balance (7800) == liability (7800) -> variance 0
        audit_res = self.client.get("/v1/admin/fiat/master-audit", headers=admin_headers)
        self.assertEqual(audit_res.status_code, 200)
        audit = audit_res.json()
        self.assertEqual(audit["masterWallet"]["liveAvailableBalance"], "7800")
        self.assertEqual(audit["masterWallet"]["collectedGrossNgn"], "8000")
        self.assertEqual(audit["masterWallet"]["checkoutFeesNgn"], "200")
        self.assertEqual(audit["masterWallet"]["expectedLiabilityNgn"], "7800")
        self.assertEqual(audit["masterWallet"]["liveMinusLiabilityNgn"], "0")
        self.assertEqual(audit["merchants"][0]["masterPendingLiabilityNgn"], "7800")

        # Worker scheduled sweep consolidates both intents into 1 single batch payout of 7800
        async with self.session_factory() as db:
            sweep = await run_scheduled_payout_sweep(db)
        self.assertEqual(sweep, {"usersSettled": 1, "intentsSettled": 2})

        payout_calls_after = [c for c in fp_calls if c[1] == "/api/v1/payouts"]
        self.assertEqual(len(payout_calls_after), 1)
        self.assertEqual(payout_calls_after[0][2]["amount"], 7800)
        self.assertNotIn("sourceWalletId", payout_calls_after[0][2])

        # Verify summary & admin audit now show 7800 settled and 0 pending liability
        sum_after = self.client.get("/v1/payments/fiat/summary", headers=headers).json()
        self.assertEqual(sum_after["totalSettledNgn"], "7800")
        self.assertEqual(sum_after["masterWallet"]["pendingBalanceNgn"], "0")
        self.assertEqual(sum_after["masterWallet"]["pendingIntentCount"], 0)

        # Second sweep within 24h must NOT double-pay anything
        async with self.session_factory() as db:
            sweep_again = await run_scheduled_payout_sweep(db)
        self.assertEqual(sweep_again, {"usersSettled": 0, "intentsSettled": 0})

    @patch("app.routers.payments.notify_merchant_payment_received", new_callable=AsyncMock)
    @patch("app.services.payment_intents.get_rates", new_callable=AsyncMock)
    @patch("app.services.payment.FossaPayService._request", new_callable=AsyncMock)
    async def test_non_site_admin_opt_in_procure_wallet_split_routing_and_withdrawal(
        self,
        mock_fp: AsyncMock,
        mock_rates: AsyncMock,
        _mock_wa: AsyncMock,
    ) -> None:
        mock_rates.return_value = {"usdc": Decimal("1500"), "sol": Decimal("200000"), "asOf": "2026-12-07T00:00:00Z"}
        ordinary_user, bank = await self._seed_user_with_bank(
            "solo@creator.ng", "22222222222222222222222222222222"
        )
        admin_headers = await self._seed_admin_headers()
        headers = _user_headers(ordinary_user)

        payout_payloads: list[dict] = []
        checkout_payloads: list[dict] = []

        async def fp_side_effect(method, path, **kwargs):
            body = kwargs.get("json_body") or {}
            if path == "/api/v1/customers":
                return {"data": {"id": "fp_cust_solo_1"}}
            if path == "/api/v1/wallets/fiat/create":
                return {
                    "data": {
                        "walletId": "fp_wal_solo_1",
                        "accountNumber": "9988776655",
                        "bankName": "Providus Bank",
                        "bankCode": "101",
                    }
                }
            if path == "/api/v1/splits":
                return {"data": {"splitCode": "SPL_SOLO_1"}}
            if path.startswith("/api/v1/splits/"):
                return {"data": {"status": "active"}}
            if path == "/api/v1/wallets/fiat/fp_wal_solo_1":
                return {"data": {"availableBalance": "5000", "currency": "NGN"}}
            if path == "/api/v1/checkouts":
                checkout_payloads.append(body)
                return {
                    "data": {
                        "checkoutId": "chk_solo_1",
                        "reference": body["reference"],
                        "status": "pending",
                        "amount": int(body["amount"]),
                        "fee": 50,
                        "amountPayable": int(body["amount"]) + 50,
                        "settlementAmount": int(body["amount"]),
                        "feeBearer": "customer",
                        "split": {"code": body.get("splitCode")},
                        "account": {
                            "type": "order_wallet",
                            "bankName": "Wema Bank",
                            "accountName": "Solo Checkout",
                            "accountNumber": "7812340001",
                        },
                    }
                }
            if path == "/api/v1/payouts":
                payout_payloads.append(body)
                return {
                    "data": {
                        "payoutId": "pay_solo_1",
                        "reference": body["reference"],
                        "status": "completed",
                        "amount": body["amount"],
                        "totalDebited": body["amount"],
                    }
                }
            if path == "/api/v1/wallets/fiat/master":
                return {"data": {"availableBalance": "0", "currency": "NGN"}}
            return {"data": {}}

        mock_fp.side_effect = fp_side_effect

        # Ordinary user (not site owner/admin) opts in to procure their own FossaPay wallet
        proc_res = self.client.post(
            "/v1/settings/fossapay-wallet",
            json={
                "firstName": "Solo",
                "lastName": "Creator",
                "emailAddress": "solo@creator.ng",
                "mobileNumber": "+2348099990000",
                "dateOfBirth": "1994-06-15",
                "address": "12 Broad St",
                "city": "Lagos",
                "country": "Nigeria",
                "consent": True,
            },
            headers=headers,
        )
        self.assertEqual(proc_res.status_code, 200)
        self.assertEqual(proc_res.json()["status"], "ready")
        self.assertEqual(proc_res.json()["split_code"], "SPL_SOLO_1")
        self.assertEqual(proc_res.json()["wallet_id"], "fp_wal_solo_1")

        # User sets scheduled mode so procured funds accumulate inside their FossaPay wallet until manual/scheduled sweep
        self.client.patch(
            "/v1/settings/payout-preferences",
            json={"payout_mode": "scheduled", "payout_schedule": "weekly"},
            headers=headers,
        )

        # User creates checkout -> automatically binds user's personal splitCode SPL_SOLO_1!
        intent_res = self.client.post(
            "/v1/payments/intents",
            json={
                "merchantRef": "SOLO-1",
                "token": "USDC",
                "amount_ngn": "5000",
                "recipientAddress": ordinary_user.address,
                "settlementTarget": "fiat",
                "bankAccountId": str(bank.id),
                "includeFiatCheckout": True,
            },
            headers=headers,
        )
        self.assertEqual(intent_res.status_code, 200)
        intent_json = intent_res.json()
        self.assertEqual(checkout_payloads[0]["splitCode"], "SPL_SOLO_1")

        wh_data = {
            "checkoutId": "chk_solo_1",
            "reference": intent_json["fiatCheckout"]["reference"],
            "status": "completed",
            "amount": 5000,
            "fee": 50,
            "settlementAmount": 5000,
            "receivedAmount": 5000,
        }
        wh_res = self.client.post(
            "/v1/webhook/fossapay",
            json={"eventId": "evt_solo_1", "eventType": "checkout.completed", "data": wh_data},
            headers={"x-fossapay-signature": _sign_fossapay(wh_data)},
        )
        self.assertEqual(wh_res.status_code, 200)

        # Master wallet liability MUST be 0 because funds went directly to SPL_SOLO_1
        audit = self.client.get("/v1/admin/fiat/master-audit", headers=admin_headers).json()
        self.assertEqual(audit["masterWallet"]["expectedLiabilityNgn"], "0")
        self.assertEqual(audit["procuredWallets"]["collectedGrossNgn"], "5000")

        # Balance check endpoint returns live procured wallet balance
        bal = self.client.get("/v1/settings/fossapay-wallet/balance", headers=headers)
        self.assertEqual(bal.status_code, 200)
        self.assertEqual(bal.json()["balance"], "5000")

        # Manual withdraw/settle passes sourceWalletId = fp_wal_solo_1
        withdraw = self.client.post(
            "/v1/payments/fiat/settle-pending",
            json={"includeProcuredWallet": True},
            headers=headers,
        )
        self.assertEqual(withdraw.status_code, 200)
        self.assertEqual(withdraw.json()["totalSettledNgn"], "5000")
        self.assertEqual(payout_payloads[0]["sourceWalletId"], "fp_wal_solo_1")


if __name__ == "__main__":
    unittest.main()
