import os
import unittest
from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///:memory:")
os.environ.setdefault("JWT_SECRET", "test-jwt-secret-at-least-32-chars-long")
os.environ.setdefault("FOSSAPAY_API_KEY", "fk_test_key")
os.environ.setdefault("FOSSAPAY_SECRET", "test_secret")
os.environ.setdefault("FOSSAPAY_WEBHOOK_SECRET", "whsec_test_secret")

import jwt
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlmodel import SQLModel

import app.models  # noqa: F401
from app.models.payment import FiatPayment, PaymentIntent
from app.models.site import Site
from app.models.user import User
from app.routers.payments import _ensure_intent_fiat_checkout, router as payments_router
from app.routers.site_collections import router as site_collections_router
from app.routers.sites import router as sites_router
from app.services.payment import FossaPayError
from core.config import settings
from core.session import get_session

app = FastAPI()
app.include_router(sites_router, prefix="/v1")
app.include_router(site_collections_router, prefix="/v1")
app.include_router(payments_router, prefix="/v1")


class SiteCollectionRoutesTests(unittest.IsolatedAsyncioTestCase):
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
            self.owner = User(address="11111111111111111111111111111111")
            self.other = User(address=f"other-{uuid4()}")
            db.add_all([self.owner, self.other])
            await db.commit()
            await db.refresh(self.owner)
            await db.refresh(self.other)

        self.owner_headers = self._headers(self.owner.id)
        self.other_headers = self._headers(self.other.id)
        self.client = TestClient(app)
        site_response = self.client.post(
            "/v1/sites",
            json={"name": "Faculty", "slug": f"faculty-{uuid4().hex[:8]}"},
            headers=self.owner_headers,
        )
        self.assertEqual(site_response.status_code, 201, site_response.text)
        self.site = site_response.json()

    @staticmethod
    def _headers(user_id):
        return {
            "Authorization": "Bearer "
            + jwt.encode(
                {"sub": str(user_id)},
                settings.JWT_SECRET,
                algorithm="HS256",
            )
        }

    async def asyncTearDown(self) -> None:
        app.dependency_overrides.clear()
        await self.engine.dispose()

    def create_collection(self, slug: str = "faculty-dues") -> dict:
        response = self.client.post(
            f"/v1/sites/{self.site['id']}/collections",
            json={
                "name": "Faculty dues",
                "slug": slug,
                "description": "Annual faculty membership dues.",
                "amount_ngn": 25000,
                "form_fields": [
                    {
                        "id": "full_name",
                        "label": "Full name",
                        "type": "text",
                        "required": True,
                    },
                    {
                        "id": "year",
                        "label": "Year",
                        "type": "select",
                        "required": True,
                        "options": ["2025", "2026"],
                    },
                ],
            },
            headers=self.owner_headers,
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def setup_wallet(self) -> None:
        with patch("app.routers.site_collections.FossaPayService") as service_class:
            service = service_class.return_value
            service.create_customer = AsyncMock(return_value={"id": "customer_1"})
            service.create_fiat_wallet = AsyncMock(
                return_value={
                    "walletId": "wallet_1",
                    "accountNumber": "0123456789",
                    "bankName": "Test Bank",
                    "bankCode": "001",
                }
            )
            service.create_split = AsyncMock(return_value={"splitCode": "split_1"})
            service.add_split_subaccount = AsyncMock(return_value={})
            service.activate_split = AsyncMock(return_value={})
            result = self.client.post(
                f"/v1/sites/{self.site['id']}/fossapay-wallet",
                json={
                    "firstName": "Ada",
                    "middleName": "",
                    "lastName": "Student",
                    "emailAddress": "ada@example.com",
                    "mobileNumber": "+2348012345678",
                    "dateOfBirth": "1990-01-01",
                    "address": "1 University Road",
                    "city": "Lagos",
                    "country": "Nigeria",
                    "consent": True,
                },
                headers=self.owner_headers,
            )
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()["status"], "ready")

    async def test_wallet_setup_requires_consent_and_does_not_persist_profile(self):
        profile = {
            "firstName": "Ada",
            "middleName": "",
            "lastName": "Student",
            "emailAddress": "ada@example.com",
            "mobileNumber": "+2348012345678",
            "dateOfBirth": "1990-01-01",
            "address": "1 University Road",
            "city": "Lagos",
            "country": "Nigeria",
            "consent": False,
        }
        rejected = self.client.post(
            f"/v1/sites/{self.site['id']}/fossapay-wallet",
            json=profile,
            headers=self.owner_headers,
        )
        self.assertEqual(rejected.status_code, 422, rejected.text)

        profile["consent"] = True
        profile["firstName"] = "Ada Student"
        invalid_name = self.client.post(
            f"/v1/sites/{self.site['id']}/fossapay-wallet",
            json=profile,
            headers=self.owner_headers,
        )
        self.assertEqual(invalid_name.status_code, 422, invalid_name.text)
        profile["firstName"] = "Ada"

        with patch("app.routers.site_collections.FossaPayService") as service_class:
            service = service_class.return_value
            service.create_customer = AsyncMock(return_value={"id": "customer_1"})
            service.create_fiat_wallet = AsyncMock(
                return_value={
                    "walletId": "wallet_1",
                    "accountNumber": "0123456789",
                    "bankName": "Test Bank",
                    "bankCode": "001",
                }
            )
            service.create_split = AsyncMock(return_value={"splitCode": "split_1"})
            service.add_split_subaccount = AsyncMock(return_value={})
            service.activate_split = AsyncMock(return_value={})
            created = self.client.post(
                f"/v1/sites/{self.site['id']}/fossapay-wallet",
                json=profile,
                headers=self.owner_headers,
            )
            self.assertEqual(created.status_code, 200, created.text)
            service.create_customer.assert_awaited_once()
            provider_profile = service.create_customer.await_args.kwargs["profile"]
            self.assertNotIn("middleName", provider_profile)

            repeated = self.client.post(
                f"/v1/sites/{self.site['id']}/fossapay-wallet",
                json=profile,
                headers=self.owner_headers,
            )
            self.assertEqual(repeated.status_code, 200, repeated.text)
            service.create_customer.assert_awaited_once()

        async with self.session_factory() as db:
            site = await db.get(Site, UUID(self.site["id"]))
            self.assertEqual(site.fossapay_setup_status, "ready")
            self.assertTrue(site.fossapay_consent_at)
            self.assertFalse(hasattr(site, "email_address"))
            self.assertFalse(hasattr(site, "date_of_birth"))

    def test_ambiguous_wallet_creation_failure_requires_reconciliation(self):
        with patch("app.routers.site_collections.FossaPayService") as service_class:
            service = service_class.return_value
            service.create_customer = AsyncMock(return_value={"id": "customer_1"})
            service.create_fiat_wallet = AsyncMock(
                side_effect=FossaPayError(
                    "Wallet already found for customer",
                    status_code=400,
                )
            )
            response = self.client.post(
                f"/v1/sites/{self.site['id']}/fossapay-wallet",
                json={
                    "firstName": "Ada",
                    "lastName": "Student",
                    "emailAddress": "ada@example.com",
                    "mobileNumber": "+2348012345678",
                    "dateOfBirth": "1990-01-01",
                    "address": "1 University Road",
                    "city": "Lagos",
                    "country": "Nigeria",
                    "consent": True,
                },
                headers=self.owner_headers,
            )
            self.assertEqual(response.status_code, 400, response.text)

            status_response = self.client.get(
                f"/v1/sites/{self.site['id']}/fossapay-wallet",
                headers=self.owner_headers,
            )
            self.assertEqual(status_response.json()["status"], "needs_reconciliation")
            retry = self.client.post(
                f"/v1/sites/{self.site['id']}/fossapay-wallet",
                json={
                    "firstName": "Ada",
                    "lastName": "Student",
                    "emailAddress": "ada@example.com",
                    "mobileNumber": "+2348012345678",
                    "dateOfBirth": "1990-01-01",
                    "address": "1 University Road",
                    "city": "Lagos",
                    "country": "Nigeria",
                    "consent": True,
                },
                headers=self.owner_headers,
            )
            self.assertEqual(retry.status_code, 409, retry.text)
            service.create_fiat_wallet.assert_awaited_once()

    async def test_collection_publication_is_owner_scoped_and_submission_routes_checkout(self):
        collection = self.create_collection()
        public_path = (
            f"/v1/public/sites/{self.site['slug']}/collections/{collection['slug']}"
        )
        self.assertEqual(self.client.get(public_path).status_code, 404)
        self.assertEqual(
            self.client.get(
                f"/v1/sites/{self.site['id']}/collections",
                headers=self.other_headers,
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                f"/v1/sites/{self.site['id']}/collections/{collection['id']}/publish",
                headers=self.other_headers,
            ).status_code,
            404,
        )

        blocked = self.client.post(
            f"/v1/sites/{self.site['id']}/collections/{collection['id']}/publish",
            headers=self.owner_headers,
        )
        self.assertEqual(blocked.status_code, 409, blocked.text)
        self.setup_wallet()
        published = self.client.post(
            f"/v1/sites/{self.site['id']}/collections/{collection['id']}/publish",
            headers=self.owner_headers,
        )
        self.assertEqual(published.status_code, 200, published.text)
        public = self.client.get(public_path)
        self.assertEqual(public.status_code, 200, public.text)
        self.assertEqual(public.json()["amount_ngn"], 25000)
        self.assertNotIn("site_id", public.json())
        self.assertNotIn("owner_id", public.json())

        async def create_intent(**kwargs):
            intent = PaymentIntent(
                user_id=kwargs["user_id"],
                merchant_ref=kwargs["merchant_ref"],
                mint="USDC_MINT",
                amount_atomic="25000000",
                amount_ngn="25000",
                site_collection_id=kwargs["site_collection_id"],
                recipient_address=kwargs["recipient_address"],
                receive_mode=kwargs["receive_mode"],
                settlement_target=kwargs["settlement_target"],
                source=kwargs["source"],
                memo=kwargs["memo"],
                status="created",
            )
            kwargs["db"].add(intent)
            await kwargs["db"].flush()
            return intent

        with patch(
            "app.routers.site_collections.create_payment_intent",
            side_effect=create_intent,
        ) as create_intent_mock:
            invalid = self.client.post(
                f"{public_path}/submissions",
                json={"values": {"full_name": "A Student", "year": "2024"}},
            )
            self.assertEqual(invalid.status_code, 422, invalid.text)
            create_intent_mock.assert_not_called()

            submitted = self.client.post(
                f"{public_path}/submissions",
                json={"values": {"full_name": "A Student", "year": "2026"}},
            )
        self.assertEqual(submitted.status_code, 201, submitted.text)
        self.assertEqual(submitted.json()["checkout_url"], f"/pay/{submitted.json()['payment_intent_id']}")

        async with self.session_factory() as db:
            intent = (
                await db.get(
                    PaymentIntent,
                    UUID(submitted.json()["payment_intent_id"]),
                )
            )
            checkout = FiatPayment(
                user_id=intent.user_id,
                payment_intent_id=intent.id,
                flow="checkout",
                reference=f"test-{uuid4().hex}",
                idempotency_key=str(uuid4()),
                amount="25000",
                status="pending",
            )
            with (
                patch("app.routers.payments.FossaPayService") as service_class,
                patch(
                    "app.routers.payments.record_trace_event",
                    new_callable=AsyncMock,
                ),
            ):
                service_class.return_value.create_checkout = AsyncMock(
                    return_value=checkout
                )
                await _ensure_intent_fiat_checkout(db, intent)
                service_class.return_value.create_checkout.assert_awaited_once()
                call_kwargs = (
                    service_class.return_value.create_checkout.await_args.kwargs
                )
                self.assertEqual(call_kwargs["split_code"], "split_1")

        rows = self.client.get(
            f"/v1/sites/{self.site['id']}/collections/{collection['id']}/submissions",
            headers=self.owner_headers,
        )
        self.assertEqual(rows.status_code, 200, rows.text)
        self.assertEqual(rows.json()[0]["responses"]["full_name"], "A Student")
        self.assertEqual(rows.json()[0]["responses"]["year"], "2026")
        self.assertEqual(rows.json()[0]["payment_status"], "created")

        hidden = self.client.post(
            f"/v1/sites/{self.site['id']}/collections/{collection['id']}/unpublish",
            headers=self.owner_headers,
        )
        self.assertEqual(hidden.status_code, 200, hidden.text)
        self.assertEqual(self.client.get(public_path).status_code, 404)

    def test_collection_slug_is_unique_per_site_and_form_schema_is_validated(self):
        self.create_collection()
        duplicate = self.client.post(
            f"/v1/sites/{self.site['id']}/collections",
            json={
                "name": "Another dues",
                "slug": "faculty-dues",
                "amount_ngn": 1000,
                "form_fields": [],
            },
            headers=self.owner_headers,
        )
        self.assertEqual(duplicate.status_code, 409)

        invalid_form = self.client.post(
            f"/v1/sites/{self.site['id']}/collections",
            json={
                "name": "Invalid form",
                "slug": "invalid-form",
                "amount_ngn": 1000,
                "form_fields": [
                    {
                        "id": "year",
                        "label": "Year",
                        "type": "select",
                        "required": True,
                        "options": [],
                    }
                ],
            },
            headers=self.owner_headers,
        )
        self.assertEqual(invalid_form.status_code, 422)

    async def test_checkout_intent_includes_safe_site_collection_and_receipt_context(self):
        from uuid import UUID
        from app.models.site_collection import SiteCollectionReceipt

        self.setup_wallet()
        self.assertEqual(
            self.client.post(f"/v1/sites/{self.site['id']}/publish", headers=self.owner_headers).status_code,
            200,
        )
        collection = self.create_collection()
        self.assertEqual(
            self.client.post(
                f"/v1/sites/{self.site['id']}/collections/{collection['id']}/publish",
                headers=self.owner_headers,
            ).status_code,
            200,
        )

        async with self.session_factory() as db:
            intent = PaymentIntent(
                user_id=self.owner.id,
                merchant_ref="site-collection:test",
                mint="EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v",
                amount_atomic="25000000",
                amount_ngn="25000",
                site_collection_id=UUID(collection["id"]),
                recipient_address=self.owner.address,
                receive_mode="public",
                settlement_target="crypto",
                source="site_collection",
                memo=collection["name"],
                status="funded",
            )
            db.add(intent)
            await db.flush()
            receipt = SiteCollectionReceipt(
                site_id=UUID(self.site["id"]),
                collection_id=UUID(collection["id"]),
                payment_intent_id=intent.id,
                source_type="online_checkout",
                receipt_number="RCP-STUDIO-20261208-ABC123",
                payer_user_id=self.other.id,
                payer_name="Adaeze Okafor",
                payer_email="adaeze@example.com",
                amount_ngn=25000,
                rendered_html="<p>Receipt</p>",
            )
            db.add(receipt)
            await db.commit()
            intent_id = str(intent.id)
            receipt_id = str(receipt.id)

        # Unauthenticated viewer sees collection context and receipt number, NOT download ID or payer PII
        guest = self.client.get(f"/v1/payments/intents/{intent_id}")
        self.assertEqual(guest.status_code, 200, guest.text)
        guest_body = guest.json()
        self.assertEqual(guest_body["siteCollection"]["siteSlug"], self.site["slug"])
        self.assertEqual(guest_body["siteCollection"]["collectionSlug"], collection["slug"])
        self.assertTrue(guest_body["siteCollection"]["sitePublished"])
        self.assertEqual(guest_body["collectionReceipt"]["receiptNumber"], "RCP-STUDIO-20261208-ABC123")
        self.assertFalse(guest_body["collectionReceipt"]["canDownload"])
        self.assertIsNone(guest_body["collectionReceipt"]["id"])
        self.assertNotIn("payerName", guest_body["collectionReceipt"])

        # Authenticated payer who owns the receipt gets direct download ID
        payer = self.client.get(f"/v1/payments/intents/{intent_id}", headers=self.other_headers)
        self.assertEqual(payer.status_code, 200, payer.text)
        payer_body = payer.json()
        self.assertTrue(payer_body["collectionReceipt"]["canDownload"])
        self.assertEqual(payer_body["collectionReceipt"]["id"], receipt_id)


if __name__ == "__main__":
    unittest.main()
