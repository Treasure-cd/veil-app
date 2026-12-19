import os
import unittest
from datetime import datetime, timedelta, timezone
from io import BytesIO
from unittest.mock import AsyncMock, patch
from uuid import uuid4

os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///:memory:")
os.environ.setdefault("JWT_SECRET", "test-jwt-secret-at-least-32-chars-long")
os.environ.setdefault("FOSSAPAY_API_KEY", "fk_test_key")
os.environ.setdefault("FOSSAPAY_SECRET", "test_secret")
os.environ.setdefault("FOSSAPAY_WEBHOOK_SECRET", "whsec_test_secret")

import jwt
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlmodel import SQLModel, select

import app.models  # noqa: F401
from app.models.admin import AdminRole, Refund, RefundStatus
from app.models.payment import FiatPayment, FiatPaymentFlow, FiatPaymentStatus, PaymentIntent
from app.models.site import Site
from app.models.site_collection import (
    SiteAuditEvent,
    SiteCollection,
    SiteCollectionReceipt,
    SiteCollectionSubmission,
)
from app.models.user import User
from app.routers.admin import router as admin_router
from app.routers.site_collections import router as site_collections_router
from app.services.admin_auth import create_admin_session, create_or_update_admin_user
from core.config import settings
from core.session import get_session

app = FastAPI()
app.include_router(site_collections_router, prefix="/v1")
app.include_router(admin_router, prefix="/v1")


def _auth_header(user_id) -> dict[str, str]:
    token = jwt.encode(
        {"sub": str(user_id), "exp": datetime.now(timezone.utc) + timedelta(hours=1)},
        settings.JWT_SECRET,
        algorithm="HS256",
    )
    return {"Authorization": f"Bearer {token}"}


class SiteCollectionRefundsTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with self.engine.begin() as conn:
            await conn.run_sync(SQLModel.metadata.create_all)
        self.session_factory = async_sessionmaker(
            self.engine, class_=AsyncSession, expire_on_commit=False
        )

        async def _override_session():
            async with self.session_factory() as session:
                yield session

        app.dependency_overrides[get_session] = _override_session
        self.client = TestClient(app)

        async with self.session_factory() as db:
            self.owner = User(address="OwnerWallet1111111111111111111111111111111", email="owner@uniuyo.edu")
            self.payer = User(address="PayerWallet1111111111111111111111111111111", email="student@uniuyo.edu")
            self.outsider = User(address="OutsiderWallet1111111111111111111111111111", email="outsider@uniuyo.edu")
            db.add_all([self.owner, self.payer, self.outsider])
            await db.flush()

            self.site = Site(
                owner_id=self.owner.id,
                name="UNIUYO Computer Science",
                slug="uniuyo-csc",
                status="published",
                fossapay_setup_status="ready",
                fossapay_wallet_id="fp_wallet_site_1",
                fossapay_split_code="SPL_SITE_1",
                fossapay_bank_name="SafeHaven MFB",
                fossapay_account_number="9900112233",
            )
            db.add(self.site)
            await db.flush()

            self.collection = SiteCollection(
                site_id=self.site.id,
                name="Departmental Dues 2026",
                slug="dept-dues-2026",
                amount_ngn=5000,
                status="published",
                form_fields=[{"id": "matric", "label": "Matric No", "type": "text", "required": True, "options": []}],
            )
            db.add(self.collection)
            await db.flush()

            # Submission 1: Paid via FossaPay (with issued receipt) — will be refunded manually
            self.intent1 = PaymentIntent(
                user_id=self.owner.id,
                site_collection_id=self.collection.id,
                merchant_ref="uniuyo-csc",
                mint=settings.USDC_MINT,
                amount_atomic="3000000",
                amount_ngn="5000",
                recipient_address=self.owner.address,
                status="funded",
                paid_via="fossapay",
            )
            # Submission 2: Paid via FossaPay — will remain paid (and also tested for FossaPay payout request)
            self.intent2 = PaymentIntent(
                user_id=self.owner.id,
                site_collection_id=self.collection.id,
                merchant_ref="uniuyo-csc",
                mint=settings.USDC_MINT,
                amount_atomic="3000000",
                amount_ngn="5000",
                recipient_address=self.owner.address,
                status="funded",
                paid_via="fossapay",
            )
            # Submission 3: Unpaid pending
            self.intent3 = PaymentIntent(
                user_id=self.owner.id,
                site_collection_id=self.collection.id,
                merchant_ref="uniuyo-csc",
                mint=settings.USDC_MINT,
                amount_atomic="3000000",
                amount_ngn="5000",
                recipient_address=self.owner.address,
                status="created",
            )
            db.add_all([self.intent1, self.intent2, self.intent3])
            await db.flush()

            self.fiat1 = FiatPayment(
                user_id=self.owner.id,
                payment_intent_id=self.intent1.id,
                reference=f"FP-CHK-{uuid4().hex[:8]}",
                idempotency_key=f"chk:{uuid4().hex}",
                flow=FiatPaymentFlow.CHECKOUT.value,
                status=FiatPaymentStatus.COMPLETED.value,
                amount="5000",
                received_amount="5000",
                split_code="SPL_SITE_1",
                currency="NGN",
            )
            self.fiat2 = FiatPayment(
                user_id=self.owner.id,
                payment_intent_id=self.intent2.id,
                reference=f"FP-CHK-{uuid4().hex[:8]}",
                idempotency_key=f"chk:{uuid4().hex}",
                flow=FiatPaymentFlow.CHECKOUT.value,
                status=FiatPaymentStatus.COMPLETED.value,
                amount="5000",
                received_amount="5000",
                split_code="SPL_SITE_1",
                currency="NGN",
            )
            db.add_all([self.fiat1, self.fiat2])
            await db.flush()

            self.sub1 = SiteCollectionSubmission(
                collection_id=self.collection.id,
                payment_intent_id=self.intent1.id,
                user_id=self.payer.id,
                payer_name="Adaeze Okafor",
                payer_email="student@uniuyo.edu",
                response_data={"matric": "CSC/2023/001"},
            )
            self.sub2 = SiteCollectionSubmission(
                collection_id=self.collection.id,
                payment_intent_id=self.intent2.id,
                user_id=self.payer.id,
                payer_name="Chidi Nwosu",
                payer_email="chidi@uniuyo.edu",
                response_data={"matric": "CSC/2023/002"},
            )
            self.sub3 = SiteCollectionSubmission(
                collection_id=self.collection.id,
                payment_intent_id=self.intent3.id,
                payer_name="Unpaid Student",
                response_data={"matric": "CSC/2023/003"},
            )
            db.add_all([self.sub1, self.sub2, self.sub3])
            await db.flush()

            self.receipt1 = SiteCollectionReceipt(
                site_id=self.site.id,
                collection_id=self.collection.id,
                payment_intent_id=self.intent1.id,
                receipt_number="RCP-UNIUYO-0001",
                source_type="online_checkout",
                status="issued",
                payer_name="Adaeze Okafor",
                amount_ngn=5000,
                rendered_html="<div>Receipt</div>",
                paid_at=datetime.now(timezone.utc).replace(tzinfo=None),
            )
            db.add(self.receipt1)

            ops_admin = await create_or_update_admin_user(
                db,
                email="ops@veil.xyz",
                password="StrongTestPass123!",
                role=AdminRole.OPS_ADMIN.value,
                full_name="Ops Admin",
            )
            self.ops_access_token, _, _ = await create_admin_session(
                db,
                admin=ops_admin,
                auth_method="password",
                setup_only=False,
            )
            await db.commit()

    async def asyncTearDown(self):
        app.dependency_overrides.clear()
        await self.engine.dispose()

    async def test_owner_direct_refund_revokes_receipt_and_export_toggle_controls_sheet(self):
        # Outsider / normal user cannot trigger a refund
        denied = self.client.post(
            f"/v1/sites/{self.site.id}/collections/{self.collection.id}/submissions/{self.sub1.id}/refund",
            headers=_auth_header(self.outsider.id),
            json={
                "rail": "external_manual",
                "reason_code": "duplicate_rail_payment",
                "reason_note": "Trying unauthorized refund",
            },
        )
        self.assertIn(denied.status_code, (403, 404))

        # Cannot refund an unpaid submission
        unpaid_res = self.client.post(
            f"/v1/sites/{self.site.id}/collections/{self.collection.id}/submissions/{self.sub3.id}/refund",
            headers=_auth_header(self.owner.id),
            json={
                "rail": "external_manual",
                "reason_code": "duplicate_rail_payment",
                "reason_note": "Not paid yet",
            },
        )
        self.assertEqual(unpaid_res.status_code, 409)

        # Site owner records direct manual refund for duplicate payment
        res = self.client.post(
            f"/v1/sites/{self.site.id}/collections/{self.collection.id}/submissions/{self.sub1.id}/refund",
            headers=_auth_header(self.owner.id),
            json={
                "rail": "external_manual",
                "reason_code": "duplicate_rail_payment",
                "reason_note": "Student paid departmental dues twice",
                "amount_ngn": 5000,
                "external_reference": "NIP-REFUND-001",
            },
        )
        self.assertEqual(res.status_code, 201, res.text)
        body = res.json()
        self.assertEqual(body["submission_status"], "refunded")
        self.assertEqual(body["refund"]["status"], RefundStatus.COMPLETED.value)
        self.assertEqual(body["refund"]["requestedByUserId"], str(self.owner.id))
        self.assertIsNone(body["refund"]["requestedByAdminId"])

        # Double-refunding the same submission is blocked
        dup = self.client.post(
            f"/v1/sites/{self.site.id}/collections/{self.collection.id}/submissions/{self.sub1.id}/refund",
            headers=_auth_header(self.owner.id),
            json={
                "rail": "external_manual",
                "reason_code": "duplicate_rail_payment",
                "reason_note": "Second refund attempt",
                "amount_ngn": 5000,
            },
        )
        self.assertEqual(dup.status_code, 409)

        # Receipt was automatically revoked and audit event recorded
        async with self.session_factory() as db:
            refreshed_receipt = await db.get(SiteCollectionReceipt, self.receipt1.id)
            self.assertEqual(refreshed_receipt.status, "revoked")
            self.assertIn("Student paid departmental dues twice", refreshed_receipt.revoked_reason)
            audits = (
                await db.execute(
                    select(SiteAuditEvent).where(
                        SiteAuditEvent.site_id == self.site.id,
                        SiteAuditEvent.action == "collection_submission_refunded",
                    )
                )
            ).scalars().all()
            self.assertEqual(len(audits), 1)

        # Submissions endpoint honors include_refunded toggle
        all_subs = self.client.get(
            f"/v1/sites/{self.site.id}/collections/{self.collection.id}/submissions?include_refunded=true",
            headers=_auth_header(self.owner.id),
        ).json()
        self.assertEqual(len(all_subs), 3)
        sub1_row = next(r for r in all_subs if r["id"] == str(self.sub1.id))
        self.assertEqual(sub1_row["payment_status"], "refunded")
        self.assertEqual(sub1_row["refund_reference"], "NIP-REFUND-001")

        no_ref_subs = self.client.get(
            f"/v1/sites/{self.site.id}/collections/{self.collection.id}/submissions?include_refunded=false",
            headers=_auth_header(self.owner.id),
        ).json()
        self.assertEqual(len(no_ref_subs), 2)
        self.assertFalse(any(r["id"] == str(self.sub1.id) for r in no_ref_subs))

        # Excel export WITH refunded rows includes refund columns & refunded row
        xlsx_with = self.client.get(
            f"/v1/sites/{self.site.id}/reports/collections.xlsx?include_refunded=true",
            headers=_auth_header(self.owner.id),
        )
        self.assertEqual(xlsx_with.status_code, 200)
        wb_with = load_workbook(BytesIO(xlsx_with.content))
        records_with = list(wb_with["Records"].iter_rows(values_only=True))
        headers = list(records_with[0])
        self.assertIn("Refund Status", headers)
        self.assertIn("Refunded Amount (NGN)", headers)
        self.assertIn("Refund Reason", headers)
        self.assertIn("Refund Reference", headers)
        self.assertEqual(len(records_with) - 1, 3)
        refund_idx = headers.index("Refund Reference")
        self.assertTrue(any(row[refund_idx] == "NIP-REFUND-001" for row in records_with[1:]))

        # Excel export WITHOUT refunded rows excludes the refunded record cleanly
        xlsx_without = self.client.get(
            f"/v1/sites/{self.site.id}/reports/collections.xlsx?include_refunded=false",
            headers=_auth_header(self.owner.id),
        )
        self.assertEqual(xlsx_without.status_code, 200)
        wb_without = load_workbook(BytesIO(xlsx_without.content))
        records_without = list(wb_without["Records"].iter_rows(values_only=True))
        self.assertEqual(len(records_without) - 1, 2)
        status_idx = list(records_without[0]).index("Status")
        self.assertFalse(any(row[status_idx] == "refunded" for row in records_without[1:]))

        # Payer history (/v1/me/collections) reflects refunded status
        payer_history = self.client.get(
            "/v1/me/collections",
            headers=_auth_header(self.payer.id),
        ).json()["items"]
        sub1_history = next(i for i in payer_history if i["id"] == str(self.sub1.id))
        self.assertEqual(sub1_history["status"], "refunded")

    async def test_owner_fossapay_payout_refund_queues_into_admin_ops(self):
        # Missing bank details rejected with 400
        bad = self.client.post(
            f"/v1/sites/{self.site.id}/collections/{self.collection.id}/submissions/{self.sub2.id}/refund",
            headers=_auth_header(self.owner.id),
            json={
                "rail": "fossapay_payout",
                "reason_code": "duplicate_rail_payment",
                "reason_note": "Paid twice via bank transfer",
            },
        )
        self.assertEqual(bad.status_code, 400)

        # Valid FossaPay refund request creates REQUESTED refund visible in Admin Ops Refunds queue
        ok = self.client.post(
            f"/v1/sites/{self.site.id}/collections/{self.collection.id}/submissions/{self.sub2.id}/refund",
            headers=_auth_header(self.owner.id),
            json={
                "rail": "fossapay_payout",
                "reason_code": "duplicate_rail_payment",
                "reason_note": "Student paid twice via bank transfer",
                "amount_ngn": 5000,
                "destination_bank_code": "058",
                "destination_bank_name": "GTBank",
                "destination_account_number": "0123456789",
                "destination_account_name": "Chidi Nwosu",
            },
        )
        self.assertEqual(ok.status_code, 201, ok.text)
        data = ok.json()
        self.assertEqual(data["submission_status"], "refund_requested")
        self.assertEqual(data["refund"]["status"], RefundStatus.REQUESTED.value)

        # Appears in Veil Admin Portal /v1/admin/refunds queue for Ops Admin review
        with patch(
            "app.services.settlement_accounting.FossaPayService.get_fiat_wallet",
            new=AsyncMock(return_value={"availableBalance": "10000", "currency": "NGN"}),
        ):
            admin_queue = self.client.get(
                "/v1/admin/refunds?status=requested",
                headers={"Authorization": f"Bearer {self.ops_access_token}"},
            )
        self.assertEqual(admin_queue.status_code, 200, admin_queue.text)
        items = admin_queue.json()["items"]
        queued = next(item for item in items if item["id"] == data["refund"]["id"])
        self.assertEqual(queued["siteName"], "UNIUYO Computer Science")
        self.assertEqual(queued["siteSlug"], "uniuyo-csc")
        self.assertEqual(queued["collectionName"], "Departmental Dues 2026")
        self.assertEqual(queued["siteAccounting"]["affordabilityStatus"], "sufficient")
        self.assertTrue(queued["siteAccounting"]["canAffordRefund"])
        self.assertEqual(queued["siteAccounting"]["liveAvailableBalanceNgn"], "10000")

    async def test_admin_site_accounting_affordability_and_site_wallet_execution(self):
        # Record a prior non-refund payout of ₦3,000 from the site's FossaPay wallet
        async with self.session_factory() as db:
            site_payout = FiatPayment(
                user_id=self.owner.id,
                flow=FiatPaymentFlow.PAYOUT.value,
                reference=f"SITE-WD-{uuid4().hex[:8]}",
                idempotency_key=f"site-wd:{uuid4().hex}",
                amount="3000",
                source_wallet_id=self.site.fossapay_wallet_id,
                bank_code="058",
                bank_name="GTBank",
                account_number="0111222333",
                account_name="CSC Treasury",
                status=FiatPaymentStatus.COMPLETED.value,
            )
            db.add(site_payout)
            await db.commit()

        # Queue two FossaPay refund requests (₦5,000 each => ₦10,000 total pending)
        for sub, acct_name in [(self.sub1, "Ada Okafor"), (self.sub2, "Chidi Nwosu")]:
            res = self.client.post(
                f"/v1/sites/{self.site.id}/collections/{self.collection.id}/submissions/{sub.id}/refund",
                headers=_auth_header(self.owner.id),
                json={
                    "rail": "fossapay_payout",
                    "reason_code": "duplicate_rail_payment",
                    "reason_note": "Double transfer refund",
                    "amount_ngn": 5000,
                    "destination_bank_code": "058",
                    "destination_bank_name": "GTBank",
                    "destination_account_number": "0123456789",
                    "destination_account_name": acct_name,
                },
            )
            self.assertEqual(res.status_code, 201, res.text)
        refund1_id = self.client.get(
            "/v1/admin/refunds?status=requested",
            headers={"Authorization": f"Bearer {self.ops_access_token}"},
        ).json()["items"][0]["id"]

        # 1) Direct site accounting endpoint with live balance ₦6,500
        #    Collected net = ₦10,000, prior payout = ₦3,000 => ledger = ₦7,000, pending = ₦10,000
        with patch(
            "app.services.settlement_accounting.FossaPayService.get_fiat_wallet",
            new=AsyncMock(return_value={"availableBalance": "6500", "currency": "NGN"}),
        ):
            acct_res = self.client.get(
                f"/v1/admin/sites/{self.site.id}/accounting",
                headers={"Authorization": f"Bearer {self.ops_access_token}"},
            )
            self.assertEqual(acct_res.status_code, 200, acct_res.text)
            acct = acct_res.json()
            self.assertEqual(acct["wallet"]["liveAvailableBalanceNgn"], "6500")
            self.assertEqual(acct["summary"]["collectedGrossNgn"], "10000")
            self.assertEqual(acct["summary"]["netCollectedNgn"], "10000")
            self.assertEqual(acct["summary"]["payoutsCompletedNgn"], "3000")
            self.assertEqual(acct["summary"]["refundsPendingNgn"], "10000")
            self.assertEqual(acct["summary"]["ledgerAvailableNgn"], "7000")
            self.assertEqual(acct["summary"]["effectiveAvailableNgn"], "6500")
            self.assertEqual(acct["summary"]["effectiveAfterPendingRefundsNgn"], "-3500")
            self.assertEqual(len(acct["collections"]), 1)
            self.assertEqual(acct["collections"][0]["refundsPendingNgn"], "10000")

            # Refund queue flags tight_with_pending (₦6,500 covers one ₦5,000 refund, not both ₦10,000)
            q_tight = self.client.get(
                "/v1/admin/refunds?status=requested",
                headers={"Authorization": f"Bearer {self.ops_access_token}"},
            ).json()["items"]
            self.assertEqual(q_tight[0]["siteAccounting"]["affordabilityStatus"], "tight_with_pending")
            self.assertTrue(q_tight[0]["siteAccounting"]["canAffordRefund"])
            self.assertFalse(q_tight[0]["siteAccounting"]["canAffordAllPending"])
            self.assertEqual(q_tight[0]["siteAccounting"]["otherPendingRefundsNgn"], "5000")

        # 2) When live site wallet drops to ₦2,000, affordability is "insufficient" and execute is blocked (409)
        with (
            patch(
                "app.services.settlement_accounting.FossaPayService.get_fiat_wallet",
                new=AsyncMock(return_value={"availableBalance": "2000", "currency": "NGN"}),
            ),
            patch(
                "app.services.refunds.FossaPayService.get_fiat_wallet",
                new=AsyncMock(return_value={"availableBalance": "2000", "currency": "NGN"}),
            ),
        ):
            detail = self.client.get(
                f"/v1/admin/refunds/{refund1_id}",
                headers={"Authorization": f"Bearer {self.ops_access_token}"},
            ).json()
            self.assertEqual(detail["refund"]["siteAccounting"]["affordabilityStatus"], "insufficient")
            self.assertFalse(detail["refund"]["siteAccounting"]["canAffordRefund"])
            self.assertEqual(detail["refund"]["siteAccounting"]["shortfallNgn"], "3000")
            self.assertEqual(detail["siteAccounting"]["summary"]["effectiveAvailableNgn"], "2000")

            blocked_exec = self.client.post(
                f"/v1/admin/refunds/{refund1_id}/execute",
                json={"note": "Attempt execute with insufficient site balance"},
                headers={"Authorization": f"Bearer {self.ops_access_token}"},
            )
            self.assertEqual(blocked_exec.status_code, 409)
            self.assertIn("Insufficient site", blocked_exec.json()["detail"])

        # 3) When live site wallet has ₦6,500, execute debits the site's source_wallet_id (not master wallet)
        captured_kwargs: dict = {}

        async def fake_site_payout(_service, db_s, **kw):
            captured_kwargs.update(kw)
            row = FiatPayment(
                user_id=kw["user_id"],
                payment_intent_id=kw["payment_intent_id"],
                flow=FiatPaymentFlow.PAYOUT.value,
                reference=kw["reference"],
                idempotency_key=kw["idempotency_key"],
                source_wallet_id=kw.get("source_wallet_id"),
                amount=str(kw["amount_ngn"]),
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

        with (
            patch(
                "app.services.refunds.FossaPayService.get_fiat_wallet",
                new=AsyncMock(return_value={"availableBalance": "6500", "currency": "NGN"}),
            ),
            patch(
                "app.services.refunds.FossaPayService.create_payout",
                new=fake_site_payout,
            ),
        ):
            exec_res = self.client.post(
                f"/v1/admin/refunds/{refund1_id}/execute",
                json={"note": "Verified site wallet covers ₦5,000 refund"},
                headers={"Authorization": f"Bearer {self.ops_access_token}"},
            )
            self.assertEqual(exec_res.status_code, 200, exec_res.text)
            self.assertEqual(exec_res.json()["status"], RefundStatus.COMPLETED.value)
            self.assertEqual(captured_kwargs.get("source_wallet_id"), self.site.fossapay_wallet_id)

        with patch(
            "app.services.settlement_accounting.FossaPayService.get_fiat_wallet",
            new=AsyncMock(return_value={"availableBalance": "1500", "currency": "NGN"}),
        ):
            # Verify accounting does NOT double-count the completed refund payout
            after_acct = self.client.get(
                f"/v1/admin/sites/{self.site.id}/accounting",
                headers={"Authorization": f"Bearer {self.ops_access_token}"},
            ).json()
            self.assertEqual(after_acct["summary"]["payoutsCompletedNgn"], "3000")
            self.assertEqual(after_acct["summary"]["fossapayRefundsCompletedNgn"], "5000")
            self.assertEqual(after_acct["summary"]["ledgerAvailableNgn"], "2000")
            self.assertEqual(after_acct["summary"]["refundsPendingNgn"], "5000")
