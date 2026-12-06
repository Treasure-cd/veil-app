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


if __name__ == "__main__":
    unittest.main()
