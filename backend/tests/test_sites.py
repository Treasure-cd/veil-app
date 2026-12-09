import os
import unittest
from uuid import uuid4

os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///:memory:")
os.environ.setdefault("JWT_SECRET", "test-jwt-secret-at-least-32-chars-long")
os.environ.setdefault("FOSSAPAY_API_KEY", "fk_test_key")
os.environ.setdefault("FOSSAPAY_SECRET", "test_secret")
os.environ.setdefault("FOSSAPAY_WEBHOOK_SECRET", "whsec_test_secret")

import jwt
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlmodel import SQLModel

import app.models  # noqa: F401
from app.models.user import User
from core.config import settings
from core.session import get_session
from main import app


class SiteRoutesTests(unittest.IsolatedAsyncioTestCase):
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
            self.owner = User(address=f"owner-{uuid4()}")
            self.other = User(address=f"other-{uuid4()}")
            db.add_all([self.owner, self.other])
            await db.commit()
            await db.refresh(self.owner)
            await db.refresh(self.other)

        self.owner_headers = {
            "Authorization": "Bearer "
            + jwt.encode(
                {"sub": str(self.owner.id)},
                settings.JWT_SECRET,
                algorithm="HS256",
            )
        }
        self.other_headers = {
            "Authorization": "Bearer "
            + jwt.encode(
                {"sub": str(self.other.id)},
                settings.JWT_SECRET,
                algorithm="HS256",
            )
        }
        self.client = TestClient(app)

    async def asyncTearDown(self) -> None:
        app.dependency_overrides.clear()
        await self.engine.dispose()

    def create_site(self, slug: str = "eclair-studio") -> dict:
        response = self.client.post(
            "/v1/sites",
            json={"name": "Éclair Studio", "slug": slug},
            headers=self.owner_headers,
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def test_create_rejects_reserved_and_duplicate_slugs(self) -> None:
        reserved = self.client.post(
            "/v1/sites",
            json={"name": "Payments", "slug": "payments"},
            headers=self.owner_headers,
        )
        self.assertEqual(reserved.status_code, 422)

        self.create_site()
        duplicate = self.client.post(
            "/v1/sites",
            json={"name": "Another Site", "slug": "eclair-studio"},
            headers=self.other_headers,
        )
        self.assertEqual(duplicate.status_code, 409)

    def test_site_lifecycle_is_owner_scoped_and_publication_only_exposes_published_data(self) -> None:
        site = self.create_site()
        site_id = site["id"]
        draft = {
            "root": {"props": {"backgroundColor": "#FFFFFF"}},
            "content": [{"type": "Hero", "props": {"title": "First draft"}}],
        }

        self.assertEqual(
            self.client.get(
                f"/v1/sites/{site_id}", headers=self.other_headers
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.get("/v1/public/sites/eclair-studio").status_code,
            404,
        )
        saved = self.client.put(
            f"/v1/sites/{site_id}/draft",
            json={"data": draft},
            headers=self.owner_headers,
        )
        self.assertEqual(saved.status_code, 200, saved.text)

        published = self.client.post(
            f"/v1/sites/{site_id}/publish",
            headers=self.owner_headers,
        )
        self.assertEqual(published.status_code, 200, published.text)
        public = self.client.get("/v1/public/sites/eclair-studio")
        self.assertEqual(public.status_code, 200, public.text)
        self.assertEqual(public.json()["data"]["content"][0]["props"]["title"], "First draft")
        self.assertNotIn("draft_data", public.json())

        draft["content"][0]["props"]["title"] = "Unpublished edit"
        saved_again = self.client.put(
            f"/v1/sites/{site_id}/draft",
            json={"data": draft},
            headers=self.owner_headers,
        )
        self.assertEqual(saved_again.status_code, 200, saved_again.text)
        public_again = self.client.get("/v1/public/sites/eclair-studio")
        self.assertEqual(
            public_again.json()["data"]["content"][0]["props"]["title"],
            "First draft",
        )

        hidden = self.client.post(
            f"/v1/sites/{site_id}/unpublish",
            headers=self.owner_headers,
        )
        self.assertEqual(hidden.status_code, 200, hidden.text)
        self.assertEqual(
            self.client.get("/v1/public/sites/eclair-studio").status_code,
            404,
        )
        changed_slug = self.client.patch(
            f"/v1/sites/{site_id}",
            json={"slug": "new-address"},
            headers=self.owner_headers,
        )
        self.assertEqual(changed_slug.status_code, 409)

    def test_draft_rejects_unregistered_components(self) -> None:
        site = self.create_site()
        invalid_pages = [
            {
                "root": {"props": {}},
                "content": [{"type": "CustomScript", "props": {"code": "alert(1)"}}],
            },
            {"root": {"props": {}}, "content": [{"type": [], "props": {}}]},
            {
                "root": {"props": {"backgroundColor": {"value": "red"}}},
                "content": [],
            },
            {
                "root": {"props": {}},
                "content": [{"type": "ButtonBlock", "props": {"url": "javascript:alert(1)"}}],
            },
        ]
        for data in invalid_pages:
            with self.subTest(data=data):
                response = self.client.put(
                    f"/v1/sites/{site['id']}/draft",
                    json={"data": data},
                    headers=self.owner_headers,
                )
                self.assertEqual(response.status_code, 422)

    def test_all_starter_templates_can_save_and_publish_with_section_anchors(self) -> None:
        templates_res = self.client.get("/v1/site-templates")
        self.assertEqual(templates_res.status_code, 200)
        templates = templates_res.json()
        self.assertGreaterEqual(len(templates), 4)

        for template in templates:
            with self.subTest(template_id=template["id"]):
                created = self.client.post(
                    "/v1/sites",
                    json={
                        "name": f"Site {template['id']}",
                        "slug": f"starter-{template['id']}",
                        "template_id": template["id"],
                    },
                    headers=self.owner_headers,
                )
                self.assertEqual(created.status_code, 201, created.text)
                body = created.json()
                self.assertIn("logo_upload_configured", body)
                self.assertIsNone(body["logo_url"])

                saved = self.client.put(
                    f"/v1/sites/{body['id']}/draft",
                    json={"data": body["draft_data"]},
                    headers=self.owner_headers,
                )
                self.assertEqual(saved.status_code, 200, saved.text)

                published = self.client.post(
                    f"/v1/sites/{body['id']}/publish",
                    headers=self.owner_headers,
                )
                self.assertEqual(published.status_code, 200, published.text)

                public = self.client.get(f"/v1/public/sites/starter-{template['id']}")
                self.assertEqual(public.status_code, 200, public.text)
                self.assertEqual(public.json()["collections"], [])

        # Reject unsafe fragment, path traversal, or javascript logoUrl
        site = self.create_site("anchor-validation-site")
        for bad_data in (
            {
                "root": {"props": {"logoUrl": "javascript:alert(1)"}},
                "content": [],
            },
            {
                "root": {"props": {"logoUrl": "/brands/../secret.svg"}},
                "content": [],
            },
            {
                "root": {"props": {}},
                "content": [{"type": "ButtonBlock", "props": {"url": "#bad anchor"}}],
            },
        ):
            res = self.client.put(
                f"/v1/sites/{site['id']}/draft",
                json={"data": bad_data},
                headers=self.owner_headers,
            )
            self.assertEqual(res.status_code, 422)

        # Verify single-template detail endpoint & UNIUYO CSC showcase payload validate cleanly
        tpl_detail = self.client.get("/v1/site-templates/faculty")
        self.assertEqual(tpl_detail.status_code, 200, tpl_detail.text)
        self.assertIn("data", tpl_detail.json())

        from scripts.seed_uniuyo_csc_showcase import build_uniuyo_csc_page_data

        uniuyo_data = build_uniuyo_csc_page_data()
        saved_uniuyo = self.client.put(
            f"/v1/sites/{site['id']}/draft",
            json={"data": uniuyo_data},
            headers=self.owner_headers,
        )
        self.assertEqual(saved_uniuyo.status_code, 200, saved_uniuyo.text)
        pub_uniuyo = self.client.post(
            f"/v1/sites/{site['id']}/publish",
            headers=self.owner_headers,
        )
        self.assertEqual(pub_uniuyo.status_code, 200, pub_uniuyo.text)

    async def test_public_site_enriches_published_collections_and_hides_drafts(self) -> None:
        from uuid import UUID
        from app.models.site import Site
        from app.models.site_collection import SiteCollection

        site = self.create_site("directory-meta-site")
        self.assertEqual(
            self.client.post(f"/v1/sites/{site['id']}/publish", headers=self.owner_headers).status_code,
            200,
        )
        async with self.session_factory() as db:
            db_site = await db.get(Site, UUID(site["id"]))
            assert db_site is not None
            db_site.fossapay_setup_status = "ready"
            db_site.fossapay_split_code = "SPL_TEST"
            db.add(db_site)
            db.add_all(
                [
                    SiteCollection(
                        site_id=db_site.id,
                        name="Quick Dues",
                        slug="quick-dues",
                        description="No form required",
                        amount_ngn=5000,
                        fee_bearer="merchant",
                        historical_teller_enabled=False,
                        form_fields=[],
                        status="published",
                    ),
                    SiteCollection(
                        site_id=db_site.id,
                        name="Department Registration",
                        slug="dept-reg",
                        description="Includes student fields",
                        amount_ngn=12000,
                        fee_bearer="customer",
                        historical_teller_enabled=True,
                        form_fields=[
                            {"id": "full_name", "label": "Full name", "type": "text", "required": True, "options": []}
                        ],
                        status="published",
                    ),
                    SiteCollection(
                        site_id=db_site.id,
                        name="Secret Draft",
                        slug="secret-draft",
                        amount_ngn=9999,
                        form_fields=[],
                        status="draft",
                    ),
                ]
            )
            await db.commit()

        public = self.client.get("/v1/public/sites/directory-meta-site")
        self.assertEqual(public.status_code, 200, public.text)
        collections = {item["slug"]: item for item in public.json()["collections"]}
        self.assertEqual(set(collections), {"quick-dues", "dept-reg"})
        self.assertFalse(collections["quick-dues"]["has_form"])
        self.assertEqual(collections["quick-dues"]["form_field_count"], 0)
        self.assertEqual(collections["quick-dues"]["fee_bearer"], "merchant")
        self.assertTrue(collections["quick-dues"]["online_checkout_ready"])
        self.assertTrue(collections["dept-reg"]["has_form"])
        self.assertEqual(collections["dept-reg"]["form_field_count"], 1)
        self.assertTrue(collections["dept-reg"]["historical_teller_enabled"])

    async def test_logo_url_in_draft_syncs_site_logo_and_prod_provisioning_is_safe(self) -> None:
        from scripts.seed_uniuyo_csc_showcase import (
            provision_uniuyo_csc_site,
            resolve_owner_user,
        )

        site = self.create_site("logo-sync-site")
        updated = self.client.put(
            f"/v1/sites/{site['id']}/draft",
            json={
                "data": {
                    "root": {"props": {"logoUrl": "/brands/uniuyo-csc-crest.svg"}},
                    "content": [],
                }
            },
            headers=self.owner_headers,
        )
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual(updated.json()["logo_url"], "/brands/uniuyo-csc-crest.svg")

        # Update logo URL to a custom HTTPS URL and verify sync
        updated_https = self.client.put(
            f"/v1/sites/{site['id']}/draft",
            json={
                "data": {
                    "root": {"props": {"logoUrl": "https://cdn.example.com/new-crest.png"}},
                    "content": [],
                }
            },
            headers=self.owner_headers,
        )
        self.assertEqual(updated_https.status_code, 200, updated_https.text)
        self.assertEqual(updated_https.json()["logo_url"], "https://cdn.example.com/new-crest.png")

        # Production-safe UNIUYO CSC provisioning assigns real owner, keeps wallet not_configured & collections draft
        async with self.session_factory() as db:
            resolved = await resolve_owner_user(db, owner_wallet=self.owner.address)
            self.assertEqual(resolved.id, self.owner.id)
            provisioned, cols, added_admins = await provision_uniuyo_csc_site(
                db,
                owner=resolved,
                slug="uniuyo-csc-prod",
                logo_url="https://cdn.example.com/uniuyo-crest.png",
                publish_site=True,
                with_draft_collections=True,
                demo_wallet=False,
                admin_identifiers=[self.other.address],
            )
            self.assertEqual(provisioned.owner_id, self.owner.id)
            self.assertEqual(provisioned.status, "published")
            self.assertEqual(provisioned.fossapay_setup_status, "not_configured")
            self.assertIsNone(provisioned.fossapay_wallet_id)
            self.assertEqual(provisioned.logo_url, "https://cdn.example.com/uniuyo-crest.png")
            self.assertEqual(len(cols), 3)
            self.assertTrue(all(col.status == "draft" for col in cols))
            self.assertEqual(len(added_admins), 1)

            # Refuses to hijack slug for a different owner
            with self.assertRaises(ValueError):
                await provision_uniuyo_csc_site(db, owner=self.other, slug="uniuyo-csc-prod")


if __name__ == "__main__":
    unittest.main()
