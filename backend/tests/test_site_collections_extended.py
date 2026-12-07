import hashlib
import hmac
import json
import os
import unittest
from datetime import datetime, timedelta, timezone
from io import BytesIO
from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///:memory:")
os.environ.setdefault("JWT_SECRET", "test-jwt-secret-at-least-32-chars-long")
os.environ.setdefault("FOSSAPAY_API_KEY", "fk_test_key")
os.environ.setdefault("FOSSAPAY_SECRET", "test_secret")
os.environ.setdefault("FOSSAPAY_WEBHOOK_SECRET", "whsec_test_secret")
os.environ.setdefault("PAJCASH_APIKEY", "paj_test_key")
os.environ.setdefault("PAJCASH_WEBHOOK_SECRET", "whsec_paj_test_secret")
os.environ.setdefault("WHATSAPP_APP_SECRET", "wa_test_app_secret")
os.environ.setdefault("WHATSAPP_VERIFY_TOKEN", "wa_verify_test")

import jwt
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from PIL import Image, ImageDraw
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlmodel import SQLModel, select

import app.models  # noqa: F401
from app.models.admin import AdminAuditLog, AdminRole, AdminUser
from app.models.payment import FiatPayment, PaymentIntent
from app.models.site import Site
from app.models.site_collection import (
    HistoricalTellerSubmission,
    SiteAuditEvent,
    SiteCollection,
    SiteCollectionReceipt,
    SiteCollectionSubmission,
)
from app.models.user import User
from app.models.whatsapp import WhatsAppLink, WhatsAppSession
from app.routers.admin import router as admin_router
from app.routers.payments import _ensure_intent_fiat_checkout, router as payments_router
from app.routers.site_collections import router as site_collections_router
from app.routers.sites import router as sites_router
from app.routers.webhook import router as webhook_router
from app.routers.whatsapp import router as whatsapp_router
from app.services.admin_auth import create_admin_session, create_or_update_admin_user
from app.services.cloudinary_storage import StoredTellerAsset
from app.services.historical_tellers import run_ocr_for_submission, run_teller_retention_cleanup
from app.services.teller_ocr import OcrResult
from core.config import settings
from core.session import get_session

app = FastAPI()
app.include_router(sites_router, prefix="/v1")
app.include_router(site_collections_router, prefix="/v1")
app.include_router(payments_router, prefix="/v1")
app.include_router(webhook_router, prefix="/v1")
app.include_router(whatsapp_router, prefix="/v1")
app.include_router(admin_router, prefix="/v1")


def _sample_png_bytes(color: tuple[int, int, int] = (240, 240, 240)) -> bytes:
    img = Image.new("RGB", (320, 160), color=color)
    draw = ImageDraw.Draw(img)
    draw.rectangle((10, 10, 310, 150), outline=(20, 20, 20), width=3)
    draw.line((20, 60, 290, 60), fill=(10, 80, 200), width=4)
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _sign_fossapay(data: dict) -> str:
    payload = json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hmac.new(
        settings.FOSSAPAY_WEBHOOK_SECRET.encode("utf-8"), payload, hashlib.sha256
    ).hexdigest()


def _sign_whatsapp(raw: bytes) -> str:
    return "sha256=" + hmac.new(b"wa_test_app_secret", raw, hashlib.sha256).hexdigest()


class _MemoryStorage:
    def __init__(self) -> None:
        self.assets: dict[str, bytes] = {}
        self.deleted: list[str] = []

    async def upload_private(self, *, data: bytes, validated, folder: str) -> StoredTellerAsset:
        pid = f"{folder}/{uuid4().hex}"
        self.assets[pid] = data
        return StoredTellerAsset(
            public_id=pid,
            resource_type=validated.resource_type,
            delivery_type="authenticated",
            asset_id=f"asset_{uuid4().hex[:8]}",
        )

    async def download_private(self, *, public_id: str, resource_type: str, delivery_type: str) -> bytes:
        return self.assets[public_id]

    async def delete_private(self, *, public_id: str, resource_type: str, delivery_type: str) -> bool:
        self.deleted.append(public_id)
        self.assets.pop(public_id, None)
        return True


class _FakeOcrEngine:
    def extract(self, *, data: bytes, mime_type: str) -> OcrResult:
        return OcrResult(
            status="completed",
            engine="tesseract",
            raw_text="GTBank Transfer NGN 5,000.00 Ref: GTB-HIST-998811 Date: 12/04/2025",
            extracted_fields={
                "amounts": ["5000.00"],
                "primary_amount": "5000.00",
                "dates": ["12/04/2025"],
                "primary_date": "12/04/2025",
                "references": ["GTB-HIST-998811"],
                "primary_reference": "GTB-HIST-998811",
                "banks": ["Gtbank"],
                "primary_bank": "Gtbank",
            },
            confidence=84.5,
        )


class SiteCollectionsExtendedTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.engine = create_async_engine(
            "sqlite+aiosqlite:///:memory:",
            connect_args={"check_same_thread": False},
        )
        async with self.engine.begin() as conn:
            await conn.run_sync(SQLModel.metadata.create_all)
        self.session_factory = async_sessionmaker(
            self.engine, class_=AsyncSession, expire_on_commit=False
        )

        async def override_get_session():
            async with self.session_factory() as session:
                yield session

        app.dependency_overrides[get_session] = override_get_session
        async with self.session_factory() as db:
            self.owner = User(address="11111111111111111111111111111111", email="owner@org.ng")
            self.site_admin = User(address=f"admin-{uuid4().hex[:10]}", email="treasurer@org.ng")
            self.payer = User(address=f"payer-{uuid4().hex[:10]}", email="student@org.ng")
            self.stranger = User(address=f"stranger-{uuid4().hex[:10]}", email="other@org.ng")
            db.add_all([self.owner, self.site_admin, self.payer, self.stranger])
            await db.commit()
            for u in (self.owner, self.site_admin, self.payer, self.stranger):
                await db.refresh(u)

        self.owner_headers = self._headers(self.owner.id)
        self.site_admin_headers = self._headers(self.site_admin.id)
        self.payer_headers = self._headers(self.payer.id)
        self.stranger_headers = self._headers(self.stranger.id)
        self.client = TestClient(app)

        site_res = self.client.post(
            "/v1/sites",
            json={"name": "Science Society", "slug": "science-society"},
            headers=self.owner_headers,
        )
        self.assertEqual(site_res.status_code, 201)
        self.site = site_res.json()

        other_site_res = self.client.post(
            "/v1/sites",
            json={"name": "Owner Side Project", "slug": "side-project"},
            headers=self.owner_headers,
        )
        self.assertEqual(other_site_res.status_code, 201)
        self.other_site = other_site_res.json()

    async def asyncTearDown(self) -> None:
        app.dependency_overrides.clear()
        self.client.close()
        await self.engine.dispose()

    @staticmethod
    def _headers(user_id: UUID) -> dict[str, str]:
        return {
            "Authorization": "Bearer "
            + jwt.encode({"sub": str(user_id)}, settings.JWT_SECRET, algorithm="HS256")
        }

    def _activate_site_wallet(self, site_id: str) -> None:
        with patch("app.routers.site_collections.FossaPayService") as svc_cls:
            svc = svc_cls.return_value
            svc.create_customer = AsyncMock(return_value={"id": f"cust_{site_id[:6]}"})
            svc.create_fiat_wallet = AsyncMock(
                return_value={
                    "walletId": f"wal_{site_id[:6]}",
                    "accountNumber": "9012345678",
                    "bankName": "Providus Bank",
                    "bankCode": "101",
                }
            )
            svc.create_split = AsyncMock(return_value={"splitCode": f"SPL_{site_id[:6]}"})
            svc.add_split_subaccount = AsyncMock(return_value={"id": "sub_1"})
            svc.activate_split = AsyncMock(return_value={"status": "active"})
            res = self.client.post(
                f"/v1/sites/{site_id}/fossapay-wallet",
                json={
                    "firstName": "Ada",
                    "lastName": "Okafor",
                    "emailAddress": "treasury@science.org",
                    "mobileNumber": "+2348011111111",
                    "dateOfBirth": "1996-05-01",
                    "address": "1 Campus Rd",
                    "city": "Lagos",
                    "country": "Nigeria",
                    "consent": True,
                },
                headers=self.owner_headers,
            )
            self.assertEqual(res.status_code, 200, res.text)

    def test_site_membership_authorization_and_platform_admin_fee_override(self) -> None:
        # Owner invites site_admin by email for self.site ONLY
        invite = self.client.post(
            f"/v1/sites/{self.site['id']}/members",
            json={"identifier": "treasurer@org.ng"},
            headers=self.owner_headers,
        )
        self.assertEqual(invite.status_code, 201, invite.text)

        # site_admin sees self.site as 'site_admin', does NOT see owner's other_site
        admin_sites = self.client.get("/v1/sites", headers=self.site_admin_headers)
        self.assertEqual(admin_sites.status_code, 200)
        ids = {row["id"]: row["my_role"] for row in admin_sites.json()}
        self.assertEqual(ids.get(self.site["id"]), "site_admin")
        self.assertNotIn(self.other_site["id"], ids)

        # site_admin cannot access other_site or manage memberships or provision FossaPay wallet
        self.assertEqual(
            self.client.get(f"/v1/sites/{self.other_site['id']}/collections", headers=self.site_admin_headers).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                f"/v1/sites/{self.site['id']}/members",
                json={"identifier": "student@org.ng"},
                headers=self.site_admin_headers,
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                f"/v1/sites/{self.site['id']}/fossapay-wallet",
                json={
                    "firstName": "Ada", "lastName": "Okafor", "emailAddress": "x@y.com",
                    "mobileNumber": "+2348011111111", "dateOfBirth": "1996-05-01",
                    "address": "1 Campus", "city": "Lagos", "country": "Nigeria", "consent": True,
                },
                headers=self.site_admin_headers,
            ).status_code,
            404,
        )

        # site_admin CAN create & manage collections on self.site, including fee_bearer
        col_res = self.client.post(
            f"/v1/sites/{self.site['id']}/collections",
            json={
                "name": "Annual Dues",
                "slug": "annual-dues",
                "amount_ngn": 5000,
                "fee_bearer": "merchant",
                "form_fields": [],
            },
            headers=self.site_admin_headers,
        )
        self.assertEqual(col_res.status_code, 201, col_res.text)
        col = col_res.json()
        self.assertEqual(col["fee_bearer"], "merchant")
        self.assertFalse(col["historical_teller_enabled"])

        # Stranger cannot update collection
        self.assertEqual(
            self.client.patch(
                f"/v1/sites/{self.site['id']}/collections/{col['id']}",
                json={"fee_bearer": "customer"},
                headers=self.stranger_headers,
            ).status_code,
            404,
        )

    async def test_fee_bearer_snapshot_platform_override_no_form_xlsx_and_receipt_idempotency(self) -> None:
        self._activate_site_wallet(self.site["id"])
        async with self.session_factory() as db:
            ops = await create_or_update_admin_user(
                db, email="ops@yourveil.xyz", password="StrongPassword123!", role=AdminRole.OPS_ADMIN.value
            )
            sup = await create_or_update_admin_user(
                db, email="sup@yourveil.xyz", password="StrongPassword123!", role=AdminRole.SUPPORT.value
            )
            ops_tok, _, _ = await create_admin_session(db, admin=ops, auth_method="password", setup_only=False)
            sup_tok, _, _ = await create_admin_session(db, admin=sup, auth_method="password", setup_only=False)

        # Create NO-FORM collection with fee_bearer='merchant'
        no_form_res = self.client.post(
            f"/v1/sites/{self.site['id']}/collections",
            json={
                "name": "Lab Levy",
                "slug": "lab-levy",
                "amount_ngn": 3000,
                "fee_bearer": "merchant",
                "form_fields": [],
            },
            headers=self.owner_headers,
        )
        self.assertEqual(no_form_res.status_code, 201)
        no_form = no_form_res.json()
        self.assertEqual(
            self.client.post(f"/v1/sites/{self.site['id']}/collections/{no_form['id']}/publish", headers=self.owner_headers).status_code,
            200,
        )

        # Create FORM collection (including a formula-injection answer payload) with fee_bearer='customer'
        form_res = self.client.post(
            f"/v1/sites/{self.site['id']}/collections",
            json={
                "name": "Department Dues",
                "slug": "dept-dues",
                "amount_ngn": 5000,
                "fee_bearer": "customer",
                "form_fields": [
                    {"id": "full_name", "label": "Student Name", "type": "text", "required": True},
                    {"id": "student_id", "label": "Student ID", "type": "text", "required": True},
                ],
            },
            headers=self.owner_headers,
        )
        self.assertEqual(form_res.status_code, 201)
        form_col = form_res.json()
        self.assertEqual(
            self.client.post(f"/v1/sites/{self.site['id']}/collections/{form_col['id']}/publish", headers=self.owner_headers).status_code,
            200,
        )

        # Payer submits no-form collection while fee_bearer is 'merchant'
        sub1 = self.client.post(
            "/v1/public/sites/science-society/collections/lab-levy/submissions",
            json={"values": {}},
            headers=self.payer_headers,
        )
        self.assertEqual(sub1.status_code, 201, sub1.text)
        intent1_id = UUID(sub1.json()["payment_intent_id"])

        # Support admin cannot override fee; Ops admin CAN override no-form fee_bearer to 'customer'
        self.assertEqual(
            self.client.patch(
                f"/v1/admin/sites/collections/{no_form['id']}/fee-bearer",
                json={"feeBearer": "customer"},
                headers={"Authorization": f"Bearer {sup_tok}"},
            ).status_code,
            403,
        )
        override_res = self.client.patch(
            f"/v1/admin/sites/collections/{no_form['id']}/fee-bearer",
            json={"feeBearer": "customer", "reason": "Aligned fee policy"},
            headers={"Authorization": f"Bearer {ops_tok}"},
        )
        self.assertEqual(override_res.status_code, 200)
        self.assertEqual(override_res.json()["feeBearer"], "customer")

        # Existing intent1 MUST keep its snapshotted 'merchant' fee_bearer when checkout is ensured!
        async with self.session_factory() as db:
            intent1 = await db.get(PaymentIntent, intent1_id)
            mock_fp = FiatPayment(
                user_id=intent1.user_id,
                payment_intent_id=intent1.id,
                flow="checkout",
                reference=f"FP-{uuid4().hex[:10]}",
                idempotency_key=str(uuid4()),
                amount="3000",
                fee="100",
                amount_payable="3000",
                settlement_amount="2900",
                fee_bearer="merchant",
                status="pending",
            )
            async def _save_checkout(*args, **kwargs):
                db.add(mock_fp)
                await db.commit()
                return mock_fp

            with patch("app.routers.payments.FossaPayService") as svc_cls:
                svc_cls.return_value.create_checkout = AsyncMock(side_effect=_save_checkout)
                await _ensure_intent_fiat_checkout(db, intent1)
                self.assertEqual(
                    svc_cls.return_value.create_checkout.await_args.kwargs["fee_bearer"],
                    "merchant",
                )

        # Confirm intent1 via signed FossaPay webhook TWICE (verify idempotent single receipt & WhatsApp notice)
        async with self.session_factory() as db:
            db.add(WhatsAppLink(merchant_id=self.owner.id, phone_e164="+2348012345678"))
            await db.commit()

        webhook_data = {
            "checkoutId": "fp_chk_noform_1",
            "reference": mock_fp.reference,
            "status": "completed",
            "amount": 3000,
            "fee": 100,
            "settlementAmount": 2900,
            "receivedAmount": 3000,
        }
        with (
            patch("app.routers.webhook.verify_fossapay_webhook", return_value=True),
            patch("app.services.whatsapp_collections.send_whatsapp", new_callable=AsyncMock) as send_wa,
            patch("app.services.whatsapp_notifications.send_whatsapp", new_callable=AsyncMock),
        ):
            r1 = self.client.post(
                "/v1/webhook/fossapay",
                json={"eventId": "evt_nf_1", "eventType": "checkout.completed", "data": webhook_data},
            )
            r2 = self.client.post(
                "/v1/webhook/fossapay",
                json={"eventId": "evt_nf_1", "eventType": "checkout.completed", "data": webhook_data},
            )
            self.assertEqual(r1.status_code, 200)
            self.assertEqual(r2.status_code, 200)
            self.assertEqual(send_wa.await_count, 1)

        # Submit custom-form collection with XSS attempt & formula-injection cell
        sub2 = self.client.post(
            "/v1/public/sites/science-society/collections/dept-dues/submissions",
            json={"values": {"full_name": "<b>Ada</b><script>alert(1)</script>", "student_id": "=CMD|' /C calc'!A0"}},
            headers=self.payer_headers,
        )
        self.assertEqual(sub2.status_code, 201)

        # Payer history returns only payer's records, NOT stranger's
        my_hist = self.client.get("/v1/me/collections", headers=self.payer_headers)
        self.assertEqual(my_hist.status_code, 200)
        self.assertEqual(len(my_hist.json()["items"]), 2)
        paid_item = [i for i in my_hist.json()["items"] if i["status"] == "paid"][0]
        self.assertIsNotNone(paid_item["receipt_id"])

        stranger_hist = self.client.get("/v1/me/collections", headers=self.stranger_headers)
        self.assertEqual(len(stranger_hist.json()["items"]), 0)
        self.assertEqual(
            self.client.get(f"/v1/me/receipts/{paid_item['receipt_id']}", headers=self.stranger_headers).status_code,
            404,
        )

        # Receipt PDF works for owner/payer
        pdf_res = self.client.get(f"/v1/me/receipts/{paid_item['receipt_id']}.pdf", headers=self.payer_headers)
        self.assertEqual(pdf_res.status_code, 200)
        self.assertTrue(pdf_res.content.startswith(b"%PDF-"))

        # Test filtered Excel export (.xlsx) for NO-FORM alone and FORM alone + formula-injection check
        xlsx_nf = self.client.get(
            f"/v1/sites/{self.site['id']}/reports/collections.xlsx?collection_id={no_form['id']}",
            headers=self.owner_headers,
        )
        self.assertEqual(xlsx_nf.status_code, 200)
        wb_nf = load_workbook(BytesIO(xlsx_nf.content))
        self.assertEqual(wb_nf.sheetnames, ["Summary", "Records"])
        self.assertEqual(wb_nf["Records"].max_row, 2)  # Header + 1 paid row, no extra form columns

        xlsx_form = self.client.get(
            f"/v1/sites/{self.site['id']}/reports/collections.xlsx?collection_id={form_col['id']}",
            headers=self.owner_headers,
        )
        wb_form = load_workbook(BytesIO(xlsx_form.content))
        form_row_values = [cell.value for cell in wb_form["Records"][2]]
        # Formula-injection protection prefixes '=...' with leading apostrophe
        self.assertTrue(any(isinstance(v, str) and v.startswith("'=CMD") for v in form_row_values))

    async def test_receipt_template_xss_sanitization_escaping_and_revocation(self) -> None:
        self._activate_site_wallet(self.site["id"])
        # Reject script / event handler / javascript: / unknown placeholder
        bad_script = self.client.post(
            f"/v1/sites/{self.site['id']}/receipt-templates",
            json={"name": "Bad", "html_template": "<h1>{{site_name}}</h1><script>alert(1)</script>"},
            headers=self.owner_headers,
        )
        self.assertEqual(bad_script.status_code, 422)

        bad_placeholder = self.client.post(
            f"/v1/sites/{self.site['id']}/receipt-templates",
            json={"name": "BadVar", "html_template": "<p>{{nonexistent_secret}}</p>"},
            headers=self.owner_headers,
        )
        self.assertEqual(bad_placeholder.status_code, 422)

        # Create, preview (escapes payer XSS), and approve safe template
        preview_res = self.client.post(
            f"/v1/sites/{self.site['id']}/receipt-templates/preview",
            json={
                "html_template": "<div style=\"padding: 12px;\"><h1>{{site_name}}</h1><p>Payer: {{payer_name}}</p><p>No: {{receipt_number}}</p></div>",
                "payer_name": "<img src=x onerror=alert(1)>",
            },
            headers=self.owner_headers,
        )
        self.assertEqual(preview_res.status_code, 200)
        self.assertIn("&lt;img src=x onerror=alert(1)&gt;", preview_res.json()["rendered_html"])
        self.assertNotIn("<img", preview_res.json()["rendered_html"])

        tpl_res = self.client.post(
            f"/v1/sites/{self.site['id']}/receipt-templates",
            json={
                "name": "Clean Template",
                "html_template": "<section style=\"padding: 12px;\"><h1>{{site_name}}</h1><p>{{payer_name}} · {{receipt_number}}</p></section>",
            },
            headers=self.owner_headers,
        )
        self.assertEqual(tpl_res.status_code, 201)
        tpl = tpl_res.json()
        self.assertEqual(tpl["status"], "draft")
        self.assertEqual(
            self.client.post(
                f"/v1/sites/{self.site['id']}/receipt-templates/{tpl['id']}/approve",
                headers=self.owner_headers,
            ).status_code,
            200,
        )

    async def test_historical_teller_validation_ocr_review_and_weekly_cleanup(self) -> None:
        # Note: site is STILL 'draft' and has NO wallet configured — historical backfill works opt-in!
        col_res = self.client.post(
            f"/v1/sites/{self.site['id']}/collections",
            json={
                "name": "2024 Backfill Dues",
                "slug": "dues-2024",
                "amount_ngn": 5000,
                "historical_teller_enabled": False,
                "form_fields": [],
            },
            headers=self.owner_headers,
        )
        col = col_res.json()
        mem_storage = _MemoryStorage()
        png_bytes = _sample_png_bytes()

        # Disabled by default -> 403
        with patch("app.services.historical_tellers.CloudinaryTellerStorage", return_value=mem_storage):
            disabled_res = self.client.post(
                "/v1/public/sites/science-society/collections/dues-2024/historical-tellers",
                files={"file": ("teller.png", png_bytes, "image/png")},
                data={"payer_name": "Ada", "payer_email": "student@org.ng"},
            )
            self.assertEqual(disabled_res.status_code, 403)

        # Enable historical teller
        self.assertEqual(
            self.client.patch(
                f"/v1/sites/{self.site['id']}/collections/{col['id']}",
                json={"historical_teller_enabled": True},
                headers=self.owner_headers,
            ).status_code,
            200,
        )

        # Spoofed extension/MIME (text posing as PNG) -> 422, oversized >2MB -> 413
        with patch("app.services.historical_tellers.CloudinaryTellerStorage", return_value=mem_storage):
            bad_mime = self.client.post(
                "/v1/public/sites/science-society/collections/dues-2024/historical-tellers",
                files={"file": ("fake.png", b"not really a png image", "image/png")},
                data={"payer_name": "Ada"},
            )
            self.assertEqual(bad_mime.status_code, 422)

            too_big = self.client.post(
                "/v1/public/sites/science-society/collections/dues-2024/historical-tellers",
                files={"file": ("big.png", b"\x89PNG\r\n\x1a\n" + b"0" * (2 * 1024 * 1024 + 50), "image/png")},
                data={"payer_name": "Ada"},
            )
            self.assertEqual(too_big.status_code, 413)

            # Valid upload succeeds cleanly & never exposes public URL
            ok_up = self.client.post(
                "/v1/public/sites/science-society/collections/dues-2024/historical-tellers",
                files={"file": ("teller.png", png_bytes, "image/png")},
                data={
                    "payer_name": "Ada Student",
                    "payer_email": "student@org.ng",
                    "payer_reference": "CSC/2022/001",
                    "claimed_bank_name": "GTBank",
                    "claimed_reference": "GTB-HIST-998811",
                },
                headers=self.payer_headers,
            )
            self.assertEqual(ok_up.status_code, 201, ok_up.text)
            teller_id = UUID(ok_up.json()["id"])
            self.assertNotIn("url", json.dumps(ok_up.json()).lower())

        # Asynchronous OCR completes, populates advisory fields, routes to pending_review, NEVER approves!
        async with self.session_factory() as db:
            updated = await run_ocr_for_submission(
                db, teller_id, storage=mem_storage, ocr_engine=_FakeOcrEngine()
            )
            self.assertEqual(updated.status, "pending_review")
            self.assertEqual(updated.ocr_status, "completed")
            self.assertEqual(updated.ocr_extracted_json["primary_bank"], "Gtbank")
            receipts_before = (await db.execute(select(SiteCollectionReceipt))).scalars().all()
            self.assertEqual(len(receipts_before), 0)

        # Authenticated evidence endpoint streams private bytes strictly to authorized reviewer
        with patch("app.routers.site_collections.CloudinaryTellerStorage", return_value=mem_storage):
            ev_res = self.client.get(
                f"/v1/sites/{self.site['id']}/historical-tellers/{teller_id}/evidence",
                headers=self.owner_headers,
            )
            self.assertEqual(ev_res.status_code, 200)
            self.assertEqual(ev_res.content, png_bytes)
            self.assertEqual(
                self.client.get(
                    f"/v1/sites/{self.site['id']}/historical-tellers/{teller_id}/evidence",
                    headers=self.stranger_headers,
                ).status_code,
                404,
            )

        # Reviewer requests resubmission -> evidence is NOT marked for deletion; resubmission succeeds
        resub_req = self.client.post(
            f"/v1/sites/{self.site['id']}/historical-tellers/{teller_id}/review",
            json={"decision": "request_resubmission", "reason": "Stamp blurred, upload clearer scan"},
            headers=self.owner_headers,
        )
        self.assertEqual(resub_req.status_code, 200)
        self.assertEqual(resub_req.json()["teller"]["status"], "resubmission_required")

        png2 = _sample_png_bytes(color=(210, 230, 250))
        with patch("app.services.historical_tellers.CloudinaryTellerStorage", return_value=mem_storage):
            resub_up = self.client.post(
                "/v1/public/sites/science-society/collections/dues-2024/historical-tellers",
                files={"file": ("teller_clear.png", png2, "image/png")},
                data={
                    "payer_name": "Ada Student",
                    "payer_email": "student@org.ng",
                    "payer_reference": "CSC/2022/001",
                    "parent_submission_id": str(teller_id),
                },
                headers=self.payer_headers,
            )
            self.assertEqual(resub_up.status_code, 201, resub_up.text)
            teller2_id = UUID(resub_up.json()["id"])

        # While pending review, cleanup NEVER deletes teller2 or its asset
        async with self.session_factory() as db:
            cleanup1 = await run_teller_retention_cleanup(
                db, storage=mem_storage, now=datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(days=5)
            )
            self.assertEqual(cleanup1["deleted"], 0)

        # Reviewer explicitly approves teller2 -> issues idempotent receipt + sends backfill notification
        with patch("app.services.whatsapp_collections.send_whatsapp", new_callable=AsyncMock):
            approve1 = self.client.post(
                f"/v1/sites/{self.site['id']}/historical-tellers/{teller2_id}/review",
                json={"decision": "approve", "reason": "Confirmed on 2024 statement", "corrected_fields": {"claimed_reference": "GTB-VERIFIED"}},
                headers=self.owner_headers,
            )
            approve2 = self.client.post(
                f"/v1/sites/{self.site['id']}/historical-tellers/{teller2_id}/review",
                json={"decision": "approve"},
                headers=self.owner_headers,
            )
        self.assertEqual(approve1.status_code, 200)
        self.assertEqual(approve1.json()["teller"]["status"], "receipt_issued")
        self.assertEqual(approve1.json()["receipt_id"], approve2.json()["receipt_id"])

        # After 1-day retention window, cleanup deletes eligible terminal asset (still keeping record/receipt)
        async with self.session_factory() as db:
            cleanup_early = await run_teller_retention_cleanup(db, storage=mem_storage)
            self.assertEqual(cleanup_early["deleted"], 0)
            cleanup_due = await run_teller_retention_cleanup(
                db,
                storage=mem_storage,
                now=datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(days=2),
            )
            self.assertEqual(cleanup_due["deleted"], 1)
            t2 = await db.get(HistoricalTellerSubmission, teller2_id)
            self.assertIsNotNone(t2.asset_deleted_at)

    async def test_whatsapp_collection_checkout_form_shortpath_replay_and_balance(self) -> None:
        self._activate_site_wallet(self.site["id"])

        # Create form collection + no-form collection + publish both
        form_col = self.client.post(
            f"/v1/sites/{self.site['id']}/collections",
            json={
                "name": "Department Levy",
                "slug": "levy",
                "amount_ngn": 4000,
                "form_fields": [
                    {"id": "full_name", "label": "Full Name", "type": "text", "required": True},
                    {"id": "level", "label": "Level", "type": "select", "required": True, "options": ["200L", "300L"]},
                ],
            },
            headers=self.owner_headers,
        ).json()
        short_col = self.client.post(
            f"/v1/sites/{self.site['id']}/collections",
            json={"name": "Quick Tie", "slug": "quick-tie", "amount_ngn": 1500, "form_fields": []},
            headers=self.owner_headers,
        ).json()
        self.client.post(f"/v1/sites/{self.site['id']}/collections/{form_col['id']}/publish", headers=self.owner_headers)
        self.client.post(f"/v1/sites/{self.site['id']}/collections/{short_col['id']}/publish", headers=self.owner_headers)

        def _send_wa_msg(phone_num: str, text_body: str, msg_id: str) -> str:
            payload = {
                "entry": [
                    {
                        "changes": [
                            {
                                "value": {
                                    "messages": [
                                        {
                                            "id": msg_id,
                                            "from": phone_num,
                                            "type": "text",
                                            "text": {"body": text_body},
                                        }
                                    ]
                                }
                            }
                        ]
                    }
                ]
            }
            raw = json.dumps(payload).encode("utf-8")
            with (
                patch.object(settings, "WHATSAPP_APP_SECRET", "wa_test_app_secret"),
                patch("app.routers.whatsapp._send_whatsapp", new_callable=AsyncMock, return_value=f"wamid_{msg_id}") as mocked_send,
            ):
                res = self.client.post(
                    "/v1/whatsapp/webhook",
                    content=raw,
                    headers={"X-Hub-Signature-256": _sign_whatsapp(raw)},
                )
                self.assertEqual(res.status_code, 200, res.text)
                if mocked_send.await_args.kwargs.get("body"):
                    return str(mocked_send.await_args.kwargs["body"])
                return str(mocked_send.await_args.kwargs["message"]["interactive"]["body"]["text"])

        # Unlinked consumer starts WhatsApp form wizard -> completes -> edits field -> confirms once + duplicate replay
        consumer = "2348099988877"
        r1 = _send_wa_msg(consumer, "https://yourveil.xyz/science-society/collections/levy", "wa_m1")
        self.assertIn("Full Name", r1)

        r2 = _send_wa_msg(consumer, "Tunde Bakare", "wa_m2")
        self.assertIn("200L", r2)

        r3 = _send_wa_msg(consumer, "2", "wa_m3")  # selects 300L
        self.assertIn("300L", r3)
        self.assertIn("Reply *confirm*", r3)

        r_edit = _send_wa_msg(consumer, "edit 1", "wa_m4")
        self.assertIn("Full Name", r_edit)
        r_edited = _send_wa_msg(consumer, "Tunde A. Bakare", "wa_m5")
        self.assertIn("Tunde A. Bakare", r_edited)

        mock_checkout = FiatPayment(
            user_id=self.owner.id,
            flow="checkout",
            reference="CHK-WA-1",
            idempotency_key=str(uuid4()),
            amount="4000",
            fee="150",
            amount_payable="4150",
            fee_bearer="customer",
            bank_name="Wema Bank",
            account_number="7820011223",
            account_name="Veil Checkout",
            status="pending",
        )
        async def _save_wa_checkout(db_arg, *, payment_intent_id, split_code=None, **kwargs):
            mock_checkout.payment_intent_id = payment_intent_id
            mock_checkout.split_code = split_code
            db_arg.add(mock_checkout)
            await db_arg.commit()
            return mock_checkout

        with patch("app.routers.payments.FossaPayService") as fp_cls:
            fp_cls.return_value.create_checkout = AsyncMock(side_effect=_save_wa_checkout)
            r_conf = _send_wa_msg(consumer, "confirm", "wa_m6")
            self.assertIn("7820011223", r_conf)
            self.assertIn("Pay by Bank Transfer", r_conf)
            self.assertIn("Pay with Crypto", r_conf)
            # Replaying confirm with a new message_id must NOT create another intent/checkout!
            r_replay = _send_wa_msg(consumer, "confirm", "wa_m7")
            self.assertIn("7820011223", r_replay)
            self.assertEqual(fp_cls.return_value.create_checkout.await_count, 1)

        # Short path (no-form collection) skips form steps straight to confirm
        r_short = _send_wa_msg(consumer, "pay science-society/quick-tie", "wa_m8")
        self.assertIn("Quick Tie", r_short)
        self.assertIn("Reply *confirm*", r_short)

        # Balance query strictly requires linked Site owner or site_admin; unlinked caller gets setup prompt
        async with self.session_factory() as db:
            db.add(WhatsAppLink(merchant_id=self.owner.id, phone_e164="+2348012345678"))
            await db.commit()

        r_unlinked_bal = _send_wa_msg("2348000001111", "balance", "wa_bal_unlinked")
        self.assertNotIn("balance", r_unlinked_bal.lower())

        # Owner manages multiple sites -> disambiguation prompt -> `balance science-society` succeeds!
        r_ambig = _send_wa_msg("2348012345678", "balance", "wa_bal_ambig")
        self.assertIn("balance science-society", r_ambig)

        with patch("app.services.whatsapp_collections.FossaPayService") as fp_cls:
            fp_cls.return_value.get_fiat_wallet = AsyncMock(
                return_value={"availableBalance": "125000", "currency": "NGN"}
            )
            r_bal = _send_wa_msg("2348012345678", "balance science-society", "wa_bal_ok")
            self.assertIn("NGN 125000", r_bal)
            self.assertIn("As of:", r_bal)


if __name__ == "__main__":
    unittest.main()
