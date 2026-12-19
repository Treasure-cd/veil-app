import os
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch
from uuid import UUID

os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///:memory:")
os.environ.setdefault("JWT_SECRET", "test-jwt-secret-at-least-32-chars-long")
os.environ.setdefault("FOSSAPAY_API_KEY", "fk_test_key")
os.environ.setdefault("FOSSAPAY_SECRET", "test_secret")
os.environ.setdefault("FOSSAPAY_WEBHOOK_SECRET", "whsec_test_secret")

import jwt
from fastapi import FastAPI
from fastapi.testclient import TestClient
from solders.pubkey import Pubkey
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlmodel import SQLModel, select

import app.models  # noqa: F401
from app.models.payment import PaymentIntent
from app.models.site import Site
from app.models.site_collection import (
    SiteCollectionInvite,
    SiteMembership,
)
from app.models.user import User
from app.models.whatsapp import WhatsAppLink
from app.routers.site_collections import router as collections_router
from app.routers.sites import router as sites_router
from app.services.notifications import notify_payer_collection_receipt
from app.services.whatsapp_collections import handle_whatsapp_collection_message
from core.config import settings
from core.session import get_session

test_app = FastAPI()
test_app.include_router(sites_router, prefix="/v1")
test_app.include_router(collections_router, prefix="/v1")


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


class CollectionCategoriesAndPrivateInvitesTests(unittest.IsolatedAsyncioTestCase):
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

        test_app.dependency_overrides[get_session] = override_get_session
        self.client = TestClient(test_app)

    async def asyncTearDown(self) -> None:
        test_app.dependency_overrides.clear()
        await self.engine.dispose()

    async def _seed_school_site(self) -> tuple[User, User, Site]:
        async with self.session_factory() as db:
            owner = User(
                address=str(Pubkey.new_unique()),
                email="hod@uniuyo.edu",
                notification_channel="both",
            )
            site_admin = User(
                address=str(Pubkey.new_unique()),
                email="finsec@uniuyo.edu",
                notification_channel="whatsapp",
            )
            db.add(owner)
            db.add(site_admin)
            await db.commit()
            await db.refresh(owner)
            await db.refresh(site_admin)

            site = Site(
                owner_id=owner.id,
                name="UNIUYO Computer Science",
                slug="uniuyo-csc",
                status="published",
                draft_data={"root": {"props": {}}, "content": []},
                published_data={"root": {"props": {}}, "content": []},
                fossapay_setup_status="ready",
                fossapay_wallet_id="wal_csc_1",
                fossapay_split_code="spl_csc_1",
                fossapay_bank_name="Wema Bank",
                fossapay_bank_code="035",
                fossapay_account_number="0123456789",
            )
            db.add(site)
            await db.flush()
            db.add(
                SiteMembership(
                    site_id=site.id,
                    user_id=site_admin.id,
                    role="site_admin",
                    invited_by_user_id=owner.id,
                )
            )
            await db.commit()
            await db.refresh(site)
            return owner, site_admin, site

    async def test_manual_categories_crud_and_site_admin_rbac(self) -> None:
        owner, site_admin, site = await self._seed_school_site()
        async with self.session_factory() as db:
            outsider = User(address=str(Pubkey.new_unique()), email="outsider@example.com")
            db.add(outsider)
            await db.commit()
            await db.refresh(outsider)

        # Delegated site_admin can create categories (100L, 200L)
        r1 = self.client.post(
            f"/v1/sites/{site.id}/categories",
            headers=_user_headers(site_admin),
            json={"name": "200L", "description": "200 Level dues & materials"},
        )
        self.assertEqual(r1.status_code, 201, r1.text)
        cat_200 = r1.json()
        self.assertEqual(cat_200["name"], "200L")
        self.assertEqual(cat_200["slug"], "200l")

        # Duplicate category returns 409
        dup = self.client.post(
            f"/v1/sites/{site.id}/categories",
            headers=_user_headers(owner),
            json={"name": "200L"},
        )
        self.assertEqual(dup.status_code, 409)

        # Outsider cannot create or list categories
        forbidden = self.client.post(
            f"/v1/sites/{site.id}/categories",
            headers=_user_headers(outsider),
            json={"name": "300L"},
        )
        self.assertEqual(forbidden.status_code, 404)

        # Rename category
        upd = self.client.patch(
            f"/v1/sites/{site.id}/categories/{cat_200['id']}",
            headers=_user_headers(site_admin),
            json={"name": "200 Level", "description": "Updated"},
        )
        self.assertEqual(upd.status_code, 200)
        self.assertEqual(upd.json()["name"], "200 Level")

        # Assign collection to category, then delete category -> collection stays intact with category_id=None
        col_res = self.client.post(
            f"/v1/sites/{site.id}/collections",
            headers=_user_headers(site_admin),
            json={
                "name": "200L Lab Manual",
                "slug": "200l-lab-manual",
                "amount_ngn": 3500,
                "category_id": cat_200["id"],
                "form_fields": [],
            },
        )
        self.assertEqual(col_res.status_code, 201, col_res.text)
        self.assertEqual(col_res.json()["category_id"], cat_200["id"])

        del_res = self.client.delete(
            f"/v1/sites/{site.id}/categories/{cat_200['id']}",
            headers=_user_headers(site_admin),
        )
        self.assertEqual(del_res.status_code, 200)

        cols = self.client.get(
            f"/v1/sites/{site.id}/collections", headers=_user_headers(site_admin)
        ).json()
        self.assertEqual(len(cols), 1)
        self.assertIsNone(cols[0]["category_id"])

    async def test_category_subscription_notifications_and_personalized_public_site(self) -> None:
        _, site_admin, site = await self._seed_school_site()

        # Create 100L and 200L categories
        cat_100 = self.client.post(
            f"/v1/sites/{site.id}/categories",
            headers=_user_headers(site_admin),
            json={"name": "100L"},
        ).json()
        cat_200 = self.client.post(
            f"/v1/sites/{site.id}/categories",
            headers=_user_headers(site_admin),
            json={"name": "200L"},
        ).json()

        # Seed two student users with accounts + WhatsApp + email
        async with self.session_factory() as db:
            student_200 = User(
                address=str(Pubkey.new_unique()),
                email="ada200@uniuyo.edu",
                notification_channel="both",
            )
            student_100 = User(
                address=str(Pubkey.new_unique()),
                email="chidi100@uniuyo.edu",
                notification_channel="both",
            )
            db.add(student_200)
            db.add(student_100)
            await db.flush()
            db.add(WhatsAppLink(merchant_id=student_200.id, phone_e164="+2348011112000"))
            db.add(WhatsAppLink(merchant_id=student_100.id, phone_e164="+2348011111000"))
            await db.commit()
            await db.refresh(student_200)
            await db.refresh(student_100)

        # Student 200 subscribes ONLY to 200L
        s200 = self.client.post(
            f"/v1/public/sites/{site.slug}/subscribe",
            headers=_user_headers(student_200),
            json={"category_ids": [cat_200["id"]]},
        )
        self.assertEqual(s200.status_code, 200, s200.text)
        self.assertEqual(s200.json()["category_ids"], [cat_200["id"]])

        # Student 100 subscribes ONLY to 100L
        s100 = self.client.post(
            f"/v1/public/sites/{site.slug}/subscribe",
            headers=_user_headers(student_100),
            json={"category_ids": [cat_100["id"]]},
        )
        self.assertEqual(s100.status_code, 200)

        # Guest subscribes to ALL categories (no category_ids filter)
        s_guest = self.client.post(
            f"/v1/public/sites/{site.slug}/subscribe",
            json={"email": "parent@example.com", "channel": "email"},
        )
        self.assertEqual(s_guest.status_code, 200)

        # Create & publish a 100L collection, a 200L collection, and a General collection
        col_100 = self.client.post(
            f"/v1/sites/{site.id}/collections",
            headers=_user_headers(site_admin),
            json={
                "name": "100L Orientation Pack",
                "slug": "100l-orientation",
                "amount_ngn": 4000,
                "category_id": cat_100["id"],
                "form_fields": [],
            },
        ).json()
        col_200 = self.client.post(
            f"/v1/sites/{site.id}/collections",
            headers=_user_headers(site_admin),
            json={
                "name": "200L Data Structures Handbook",
                "slug": "200l-dsa-handbook",
                "amount_ngn": 5500,
                "category_id": cat_200["id"],
                "form_fields": [],
            },
        ).json()
        col_gen = self.client.post(
            f"/v1/sites/{site.id}/collections",
            headers=_user_headers(site_admin),
            json={
                "name": "Departmental Annual Dues",
                "slug": "dept-annual-dues",
                "amount_ngn": 10000,
                "form_fields": [],
            },
        ).json()

        # Publish 200L collection -> ONLY student_200 + all-categories guest are notified (NOT student_100!)
        with (
            patch("app.services.notifications.send_whatsapp", new_callable=AsyncMock) as mock_wa,
            patch("app.services.notifications.send_email", new_callable=AsyncMock) as mock_email,
        ):
            pub_200 = self.client.post(
                f"/v1/sites/{site.id}/collections/{col_200['id']}/publish",
                headers=_user_headers(site_admin),
            )
            self.assertEqual(pub_200.status_code, 200, pub_200.text)
            wa_recipients = [call.args[0] for call in mock_wa.await_args_list]
            email_recipients = [call.args[0] for call in mock_email.await_args_list]
            self.assertEqual(wa_recipients, ["+2348011112000"])
            self.assertEqual(set(email_recipients), {"ada200@uniuyo.edu", "parent@example.com"})
            self.assertNotIn("chidi100@uniuyo.edu", email_recipients)
            self.assertIn("200L", mock_email.await_args_list[0].kwargs["subject"])

        # Publish 100L & General collections
        with (
            patch("app.services.notifications.send_whatsapp", new_callable=AsyncMock) as mock_wa,
            patch("app.services.notifications.send_email", new_callable=AsyncMock) as mock_email,
        ):
            self.client.post(
                f"/v1/sites/{site.id}/collections/{col_100['id']}/publish",
                headers=_user_headers(site_admin),
            )
            self.assertEqual(
                [call.args[0] for call in mock_wa.await_args_list],
                ["+2348011111000"],
            )

            mock_wa.reset_mock()
            mock_email.reset_mock()
            self.client.post(
                f"/v1/sites/{site.id}/collections/{col_gen['id']}/publish",
                headers=_user_headers(site_admin),
            )
            # General collection notifies ALL 3 active subscribers
            self.assertEqual(
                set(call.args[0] for call in mock_email.await_args_list),
                {"ada200@uniuyo.edu", "chidi100@uniuyo.edu", "parent@example.com"},
            )

        # Signed-in 200L student sees 200L FIRST, still gets all other public collections!
        site_for_200 = self.client.get(
            f"/v1/public/sites/{site.slug}", headers=_user_headers(student_200)
        )
        self.assertEqual(site_for_200.status_code, 200)
        data_200 = site_for_200.json()
        self.assertEqual(data_200["my_category_ids"], [cat_200["id"]])
        self.assertEqual(len(data_200["collections"]), 3)
        self.assertEqual(data_200["collections"][0]["slug"], "200l-dsa-handbook")
        self.assertTrue(data_200["collections"][0]["in_my_category"])
        self.assertFalse(data_200["collections"][1]["in_my_category"])

        # Guest without account sees ALL 3 public collections (no personalization)
        site_for_guest = self.client.get(f"/v1/public/sites/{site.slug}")
        self.assertEqual(site_for_guest.status_code, 200)
        data_guest = site_for_guest.json()
        self.assertEqual(len(data_guest["collections"]), 3)
        self.assertEqual(data_guest["my_category_ids"], [])
        self.assertTrue(all(not c["in_my_category"] for c in data_guest["collections"]))

        # /v1/me/subscriptions includes the student's chosen category
        my_subs = self.client.get(
            "/v1/me/subscriptions", headers=_user_headers(student_200)
        ).json()
        self.assertEqual(my_subs[0]["categories"][0]["name"], "200L")

    async def test_private_collections_restricted_invites_and_google_docs_link_mode(self) -> None:
        _, site_admin, site = await self._seed_school_site()

        async with self.session_factory() as db:
            invited_user = User(
                address=str(Pubkey.new_unique()),
                email="vip@uniuyo.edu",
                notification_channel="both",
            )
            uninvited_user = User(
                address=str(Pubkey.new_unique()),
                email="stranger@uniuyo.edu",
            )
            db.add(invited_user)
            db.add(uninvited_user)
            await db.flush()
            db.add(WhatsAppLink(merchant_id=invited_user.id, phone_e164="+2348099990001"))
            await db.commit()
            await db.refresh(invited_user)
            await db.refresh(uninvited_user)

        # Add a public site subscriber to verify private publish NEVER blasts them
        self.client.post(
            f"/v1/public/sites/{site.slug}/subscribe",
            json={"email": "public-follower@example.com", "channel": "email"},
        )

        # 1. Create a PRIVATE (restricted) collection WITH form fields (fill & pay)
        priv_res = self.client.post(
            f"/v1/sites/{site.id}/collections",
            headers=_user_headers(site_admin),
            json={
                "name": "Excursion Bus Slot (VIP)",
                "slug": "excursion-vip",
                "description": "Invite-only bus seat reservation",
                "amount_ngn": 15000,
                "visibility": "private",
                "access_mode": "restricted",
                "form_fields": [
                    {"id": "full_name", "label": "Full name", "type": "text", "required": True, "options": []},
                    {"id": "email", "label": "Email", "type": "email", "required": True, "options": []},
                ],
            },
        )
        self.assertEqual(priv_res.status_code, 201, priv_res.text)
        priv_col = priv_res.json()
        self.assertEqual(priv_col["visibility"], "private")
        self.assertEqual(priv_col["access_mode"], "restricted")
        self.assertTrue(priv_col["share_token"])

        # Pre-invite an email user AND a phone-only non-account user while still draft
        inv_draft = self.client.post(
            f"/v1/sites/{site.id}/collections/{priv_col['id']}/invites",
            headers=_user_headers(site_admin),
            json={"recipients": ["vip@uniuyo.edu", "+2348099990002"]},
        )
        self.assertEqual(inv_draft.status_code, 201, inv_draft.text)
        invites_list = inv_draft.json()["invites"]
        self.assertEqual(len(invites_list), 2)
        phone_invite = next(i for i in invites_list if i["invitee_phone_e164"] == "+2348099990002")
        email_invite = next(i for i in invites_list if i["invitee_email"] == "vip@uniuyo.edu")

        # Publish private collection -> notifies ONLY the 2 invitees, NEVER public-follower@example.com!
        with (
            patch("app.services.notifications.send_whatsapp", new_callable=AsyncMock) as mock_wa,
            patch("app.services.notifications.send_email", new_callable=AsyncMock) as mock_email,
        ):
            pub = self.client.post(
                f"/v1/sites/{site.id}/collections/{priv_col['id']}/publish",
                headers=_user_headers(site_admin),
            )
            self.assertEqual(pub.status_code, 200, pub.text)
            self.assertNotIn("subscriber_notification", pub.json())
            self.assertEqual(pub.json()["invite_notification"]["total"], 2)
            emailed = [c.args[0] for c in mock_email.await_args_list]
            self.assertNotIn("public-follower@example.com", emailed)
            self.assertIn("vip@uniuyo.edu", emailed)
            wa_sent = [c.args[0] for c in mock_wa.await_args_list]
            self.assertIn("+2348099990002", wa_sent)

        # Private collection is HIDDEN from public site listing for guests AND uninvited users
        pub_site_guest = self.client.get(f"/v1/public/sites/{site.slug}").json()
        self.assertEqual(pub_site_guest["collections"], [])
        self.assertEqual(pub_site_guest["my_private_invites"], [])

        # Invited signed-in user sees it in my_private_invites on the site AND in /v1/me/invited-collections!
        pub_site_vip = self.client.get(
            f"/v1/public/sites/{site.slug}", headers=_user_headers(invited_user)
        ).json()
        self.assertEqual(pub_site_vip["collections"], [])
        self.assertEqual(len(pub_site_vip["my_private_invites"]), 1)
        self.assertEqual(pub_site_vip["my_private_invites"][0]["slug"], "excursion-vip")

        my_invites = self.client.get(
            "/v1/me/invited-collections", headers=_user_headers(invited_user)
        ).json()
        self.assertEqual(len(my_invites), 1)

        # Unauthorized guest or uninvited user gets 403 on GET and POST submissions
        self.assertEqual(
            self.client.get(f"/v1/public/sites/{site.slug}/collections/excursion-vip").status_code,
            403,
        )
        self.assertEqual(
            self.client.get(
                f"/v1/public/sites/{site.slug}/collections/excursion-vip",
                headers=_user_headers(uninvited_user),
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                f"/v1/public/sites/{site.slug}/collections/excursion-vip/submissions",
                json={"values": {"full_name": "Mallory", "email": "m@evil.com"}},
            ).status_code,
            403,
        )

        # In restricted mode, even ?access=<share_token> is rejected (must have personal invite!)
        self.assertEqual(
            self.client.get(
                f"/v1/public/sites/{site.slug}/collections/excursion-vip?access={priv_col['share_token']}"
            ).status_code,
            403,
        )

        # Invited signed-in user can view & submit WITHOUT token in URL
        vip_get = self.client.get(
            f"/v1/public/sites/{site.slug}/collections/excursion-vip",
            headers=_user_headers(invited_user),
        )
        self.assertEqual(vip_get.status_code, 200)
        self.assertEqual(vip_get.json()["access_via"], "invite")

        # Guest invited by phone accesses via personal ?invite=<token> and completes fill & pay!
        phone_get = self.client.get(
            f"/v1/public/sites/{site.slug}/collections/excursion-vip?invite={phone_invite['invite_token']}"
        )
        self.assertEqual(phone_get.status_code, 200)
        phone_sub = self.client.post(
            f"/v1/public/sites/{site.slug}/collections/excursion-vip/submissions?invite={phone_invite['invite_token']}",
            json={"values": {"full_name": "Emeka Phone", "email": "emeka@example.com"}},
        )
        self.assertEqual(phone_sub.status_code, 201, phone_sub.text)
        intent_id = phone_sub.json()["payment_intent_id"]

        # Simulate payment confirmed -> invite automatically marked paid
        async with self.session_factory() as db:
            intent = await db.get(PaymentIntent, UUID(intent_id))
            assert intent is not None
            intent.status = "funded"
            intent.paid_via = "fossapay"
            db.add(intent)
            await db.commit()
            with (
                patch("app.services.notifications.send_whatsapp", new_callable=AsyncMock),
                patch("app.services.notifications.send_email", new_callable=AsyncMock),
            ):
                await notify_payer_collection_receipt(db, intent=intent)
            refreshed_inv = (
                await db.execute(
                    select(SiteCollectionInvite).where(
                        SiteCollectionInvite.invite_token == phone_invite["invite_token"]
                    )
                )
            ).scalars().first()
            self.assertIsNotNone(refreshed_inv)
            self.assertEqual(refreshed_inv.status, "paid")

        # Revoking email_invite immediately blocks both ?invite=<token> AND signed-in user!
        rev = self.client.delete(
            f"/v1/sites/{site.id}/collections/{priv_col['id']}/invites/{email_invite['id']}",
            headers=_user_headers(site_admin),
        )
        self.assertEqual(rev.status_code, 200)
        self.assertEqual(rev.json()["status"], "revoked")
        self.assertEqual(
            self.client.get(
                f"/v1/public/sites/{site.slug}/collections/excursion-vip?invite={email_invite['invite_token']}"
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(
                f"/v1/public/sites/{site.slug}/collections/excursion-vip",
                headers=_user_headers(invited_user),
            ).status_code,
            403,
        )

        # 2. Switch General Access to Google Docs "Anyone with the link" (direct pay / link access)
        switch_link = self.client.patch(
            f"/v1/sites/{site.id}/collections/{priv_col['id']}",
            headers=_user_headers(site_admin),
            json={"visibility": "private", "access_mode": "link"},
        )
        self.assertEqual(switch_link.status_code, 200)
        old_token = switch_link.json()["share_token"]
        self.assertTrue(old_token)

        # Still hidden from public site directory, but anyone with ?access=<old_token> can view & submit!
        self.assertEqual(self.client.get(f"/v1/public/sites/{site.slug}").json()["collections"], [])
        link_get = self.client.get(
            f"/v1/public/sites/{site.slug}/collections/excursion-vip?access={old_token}"
        )
        self.assertEqual(link_get.status_code, 200)
        self.assertEqual(link_get.json()["access_via"], "share_link")

        # Rotate share link -> old token blocked (403), new token works (200)!
        rotated = self.client.post(
            f"/v1/sites/{site.id}/collections/{priv_col['id']}/rotate-share-link",
            headers=_user_headers(site_admin),
        )
        self.assertEqual(rotated.status_code, 200)
        new_token = rotated.json()["share_token"]
        self.assertNotEqual(old_token, new_token)
        self.assertEqual(
            self.client.get(
                f"/v1/public/sites/{site.slug}/collections/excursion-vip?access={old_token}"
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(
                f"/v1/public/sites/{site.slug}/collections/excursion-vip?access={new_token}"
            ).status_code,
            200,
        )

        # 3. WhatsApp security: public view_site hides private collections; invited phone can pay, stranger blocked!
        async with self.session_factory() as db:
            view_reply = await handle_whatsapp_collection_message(
                db, phone="+2348000000001", body=f"site {site.slug}"
            )
            self.assertNotIn("Excursion Bus Slot", str(view_reply))

            blocked_reply = await handle_whatsapp_collection_message(
                db, phone="+2348000000001", body=f"pay {site.slug}/excursion-vip"
            )
            self.assertIn("private", str(blocked_reply).lower())

            allowed_reply = await handle_whatsapp_collection_message(
                db, phone="+2348099990002", body="", button_id=f"pay_col:{priv_col['id']}"
            )
            self.assertIn("Excursion Bus Slot", str(allowed_reply))

        # 4. Private direct-pay collection (NO form fields) with link-only access
        direct_res = self.client.post(
            f"/v1/sites/{site.id}/collections",
            headers=_user_headers(site_admin),
            json={
                "name": "Executive Dinner Ticket",
                "slug": "exec-dinner",
                "amount_ngn": 25000,
                "visibility": "private",
                "access_mode": "link",
                "form_fields": [],
            },
        )
        self.assertEqual(direct_res.status_code, 201)
        direct_col = direct_res.json()
        self.client.post(
            f"/v1/sites/{site.id}/collections/{direct_col['id']}/publish",
            headers=_user_headers(site_admin),
        )
        # Direct pay works with ?access=<share_token> and empty form values
        direct_sub = self.client.post(
            f"/v1/public/sites/{site.slug}/collections/exec-dinner/submissions?access={direct_col['share_token']}",
            json={"values": {}},
        )
        self.assertEqual(direct_sub.status_code, 201, direct_sub.text)
        self.assertTrue(direct_sub.json()["checkout_url"].startswith("/pay/"))
