import json
import os
import unittest
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, patch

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
from app.models.admin import AdminAuditLog, AdminBroadcast, AdminRole
from app.models.payment import FiatPayment, FiatPaymentFlow, FiatPaymentStatus, PaymentIntent
from app.models.site import Site
from app.models.site_collection import (
    SiteCollection,
    SiteCollectionReceipt,
    SiteCollectionSubmission,
    SiteSubscription,
)
from app.models.user import User
from app.models.whatsapp import WhatsAppLink, WhatsAppSession
from app.routers.admin import router as admin_router
from app.routers.site_collections import router as collections_router
from app.routers.sites import router as sites_router
from app.routers.settings import router as settings_router
from app.routers.whatsapp import _build_inbound_reply
from app.services.admin_auth import create_admin_session, create_or_update_admin_user
from app.services.notifications import notify_payer_collection_receipt
from app.services.whatsapp_collections import notify_site_admins_collection_paid
from app.services.whatsapp_notifications import notify_merchant_payment_received
from core.config import settings
from core.session import get_session

test_app = FastAPI()
test_app.include_router(settings_router, prefix="/v1")
test_app.include_router(sites_router, prefix="/v1")
test_app.include_router(collections_router, prefix="/v1")
test_app.include_router(admin_router, prefix="/v1")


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


class NotificationsSubscriptionsBroadcastsTests(unittest.IsolatedAsyncioTestCase):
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

    async def _seed_admin_headers(self, role: AdminRole, email: str) -> dict[str, str]:
        async with self.session_factory() as db:
            admin = await create_or_update_admin_user(
                db,
                email=email,
                password="AdminPassword123!",
                role=role,
            )
            admin.must_complete_setup = False
            db.add(admin)
            await db.commit()
            await db.refresh(admin)
            access_token, _, _ = await create_admin_session(
                db,
                admin=admin,
                auth_method="password",
                setup_only=False,
            )
            return {"Authorization": f"Bearer {access_token}"}

    async def test_notification_preference_defaults_to_whatsapp_and_routes_email_or_both(self) -> None:
        async with self.session_factory() as db:
            user = User(address=str(Pubkey.new_unique()), email="merchant@example.com")
            db.add(user)
            await db.flush()
            db.add(WhatsAppLink(merchant_id=user.id, phone_e164="+2348011112222"))
            await db.commit()
            await db.refresh(user)

        headers = _user_headers(user)
        res = self.client.get("/v1/settings/notifications", headers=headers)
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["notification_channel"], "whatsapp")
        self.assertTrue(body["has_whatsapp_linked"])
        self.assertTrue(body["has_email"])

        # Switch to email only
        upd = self.client.patch(
            "/v1/settings/notifications",
            json={"notification_channel": "email"},
            headers=headers,
        )
        self.assertEqual(upd.status_code, 200)
        self.assertEqual(upd.json()["notification_channel"], "email")

        async with self.session_factory() as db:
            intent = PaymentIntent(
                user_id=user.id,
                merchant_ref="INV-EMAIL-1",
                mint=settings.USDC_MINT,
                amount_atomic="2000000",
                amount_ngn="3000",
                recipient_address=user.address,
                status="funded",
            )
            db.add(intent)
            await db.commit()
            await db.refresh(intent)

            with (
                patch("app.services.whatsapp_notifications.send_whatsapp", new=AsyncMock()) as wa_mock,
                patch("app.services.whatsapp_notifications.send_email", new=AsyncMock()) as email_mock,
            ):
                await notify_merchant_payment_received(db, intent)
                wa_mock.assert_not_awaited()
                email_mock.assert_awaited_once()
                self.assertEqual(email_mock.await_args.args[0], "merchant@example.com")

        # Switch to both
        upd_both = self.client.patch(
            "/v1/settings/notifications",
            json={"notification_channel": "both"},
            headers=headers,
        )
        self.assertEqual(upd_both.status_code, 200)
        async with self.session_factory() as db:
            intent = (await db.execute(select(PaymentIntent))).scalars().first()
            with (
                patch("app.services.whatsapp_notifications.send_whatsapp", new=AsyncMock()) as wa_mock,
                patch("app.services.whatsapp_notifications.send_email", new=AsyncMock()) as email_mock,
            ):
                await notify_merchant_payment_received(db, intent)
                wa_mock.assert_awaited_once()
                email_mock.assert_awaited_once()

    async def test_site_subscriptions_and_new_collection_publish_notifications(self) -> None:
        async with self.session_factory() as db:
            owner = User(address=str(Pubkey.new_unique()), email="owner@uni.edu")
            wa_sub_user = User(address=str(Pubkey.new_unique()), email="wa@student.edu", notification_channel="whatsapp")
            email_sub_user = User(address=str(Pubkey.new_unique()), email="mail@student.edu", notification_channel="email")
            db.add_all([owner, wa_sub_user, email_sub_user])
            await db.flush()
            db.add(WhatsAppLink(merchant_id=wa_sub_user.id, phone_e164="+2348022223333"))
            site = Site(
                owner_id=owner.id,
                name="CSC Department",
                slug="csc-dept",
                status="published",
                draft_data={},
                published_data={},
                fossapay_setup_status="ready",
                fossapay_wallet_id="wal_csc",
                fossapay_split_code="SPL_CSC",
            )
            db.add(site)
            await db.flush()
            collection = SiteCollection(
                site_id=site.id,
                name="2026 Departmental Dues",
                slug="2026-dues",
                description="Annual student dues",
                amount_ngn=5000,
                status="draft",
                form_fields=[],
            )
            db.add(collection)
            await db.commit()
            await db.refresh(owner)
            await db.refresh(wa_sub_user)
            await db.refresh(email_sub_user)
            await db.refresh(site)
            await db.refresh(collection)

        # Authenticated users subscribe
        r1 = self.client.post("/v1/public/sites/csc-dept/subscribe", headers=_user_headers(wa_sub_user))
        self.assertEqual(r1.status_code, 200)
        self.assertTrue(r1.json()["subscribed"])
        self.assertEqual(r1.json()["channel"], "whatsapp")

        r2 = self.client.post("/v1/public/sites/csc-dept/subscribe", headers=_user_headers(email_sub_user))
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r2.json()["channel"], "email")

        # Guest subscriber via WhatsApp phone (no login)
        r3 = self.client.post(
            "/v1/public/sites/csc-dept/subscribe",
            json={"phone_e164": "+2348033334444"},
        )
        self.assertEqual(r3.status_code, 200)
        self.assertEqual(r3.json()["subscriber_count"], 3)

        # Unauthenticated empty payload rejected
        r_bad = self.client.post("/v1/public/sites/csc-dept/subscribe", json={})
        self.assertEqual(r_bad.status_code, 422)

        # User can list their own subscriptions
        mine = self.client.get("/v1/me/subscriptions", headers=_user_headers(wa_sub_user))
        self.assertEqual(mine.status_code, 200)
        self.assertEqual(len(mine.json()), 1)
        self.assertEqual(mine.json()[0]["site_slug"], "csc-dept")

        # Site owner can inspect subscribers
        sub_list = self.client.get(f"/v1/sites/{site.id}/subscribers", headers=_user_headers(owner))
        self.assertEqual(sub_list.status_code, 200)
        self.assertEqual(sub_list.json()["count"], 3)

        # Publishing collection notifies all 3 subscribers via their chosen channels
        with (
            patch("app.services.notifications.send_whatsapp", new=AsyncMock()) as wa_mock,
            patch("app.services.notifications.send_email", new=AsyncMock()) as email_mock,
        ):
            pub = self.client.post(
                f"/v1/sites/{site.id}/collections/{collection.id}/publish",
                headers=_user_headers(owner),
            )
            self.assertEqual(pub.status_code, 200)
            notif = pub.json()["subscriber_notification"]
            self.assertEqual(notif["whatsapp_sent"], 2)
            self.assertEqual(notif["email_sent"], 1)
            self.assertEqual(wa_mock.await_count, 2)
            # Interactive Pay now button attached
            wa_msg = wa_mock.await_args_list[0].kwargs["message"]
            self.assertEqual(wa_msg["type"], "interactive")
            btn_ids = [b["reply"]["id"] for b in wa_msg["interactive"]["action"]["buttons"]]
            self.assertIn(f"pay_col:{collection.id}", btn_ids)
            email_mock.assert_awaited_once()
            self.assertEqual(email_mock.await_args.args[0], "mail@student.edu")

        # Unsubscribe works idempotently
        unsub = self.client.post("/v1/public/sites/csc-dept/unsubscribe", headers=_user_headers(wa_sub_user))
        self.assertEqual(unsub.status_code, 200)
        self.assertFalse(unsub.json()["subscribed"])
        self.assertEqual(unsub.json()["subscriber_count"], 2)

    async def test_admin_broadcasts_all_selected_single_site_subscribers_and_rbac(self) -> None:
        support_headers = await self._seed_admin_headers(AdminRole.SUPPORT, "support@veil.xyz")
        ops_headers = await self._seed_admin_headers(AdminRole.OPS_ADMIN, "ops@veil.xyz")

        async with self.session_factory() as db:
            u1 = User(address=str(Pubkey.new_unique()), email="u1@veil.test", notification_channel="whatsapp")
            u2 = User(address=str(Pubkey.new_unique()), email="u2@veil.test", notification_channel="email")
            u3 = User(address=str(Pubkey.new_unique()), email="u3@veil.test", notification_channel="both")
            db.add_all([u1, u2, u3])
            await db.flush()
            db.add(WhatsAppLink(merchant_id=u1.id, phone_e164="+2348044440001"))
            db.add(WhatsAppLink(merchant_id=u3.id, phone_e164="+2348044440003"))
            site = Site(owner_id=u1.id, name="Demo Site", slug="demo-site", status="published", draft_data={}, published_data={})
            db.add(site)
            await db.flush()
            db.add(SiteSubscription(site_id=site.id, phone_e164="+2348099990001", channel="whatsapp"))
            db.add(SiteSubscription(site_id=site.id, email="guest@demo.test", channel="email"))
            await db.commit()
            await db.refresh(u1)
            await db.refresh(u2)
            await db.refresh(u3)
            await db.refresh(site)

        # Support role cannot preview or send broadcasts
        denied = self.client.post(
            "/v1/admin/broadcasts",
            json={"audience_type": "all", "channel_mode": "user_preference", "body": "Hi"},
            headers=support_headers,
        )
        self.assertEqual(denied.status_code, 403)

        # Preview all users with user_preference: u1(WA), u2(Email), u3(WA+Email) => 2 WA, 2 Email
        prev = self.client.post(
            "/v1/admin/broadcasts/preview",
            json={"audience_type": "all", "channel_mode": "user_preference"},
            headers=ops_headers,
        )
        self.assertEqual(prev.status_code, 200)
        self.assertEqual(prev.json()["totalRecipients"], 3)
        self.assertEqual(prev.json()["whatsappTargets"], 2)
        self.assertEqual(prev.json()["emailTargets"], 2)

        # Send to all users
        with (
            patch("app.routers.admin.send_whatsapp", new=AsyncMock()) as wa_mock,
            patch("app.routers.admin.send_email", new=AsyncMock()) as email_mock,
        ):
            sent_all = self.client.post(
                "/v1/admin/broadcasts",
                json={
                    "audience_type": "all",
                    "channel_mode": "user_preference",
                    "subject": "Scheduled Maintenance",
                    "body": "Veil will upgrade at midnight.",
                },
                headers=ops_headers,
            )
            self.assertEqual(sent_all.status_code, 200)
            self.assertEqual(sent_all.json()["whatsappSent"], 2)
            self.assertEqual(sent_all.json()["emailSent"], 2)
            self.assertEqual(sent_all.json()["status"], "sent")
            self.assertEqual(wa_mock.await_count, 2)
            self.assertEqual(email_mock.await_count, 2)

        # Send to single user
        with (
            patch("app.routers.admin.send_whatsapp", new=AsyncMock()) as wa_mock,
            patch("app.routers.admin.send_email", new=AsyncMock()) as email_mock,
        ):
            sent_single = self.client.post(
                "/v1/admin/broadcasts",
                json={
                    "audience_type": "single",
                    "channel_mode": "whatsapp",
                    "user_ids": [str(u1.id)],
                    "body": "Direct hello to u1",
                },
                headers=ops_headers,
            )
            self.assertEqual(sent_single.status_code, 200)
            self.assertEqual(sent_single.json()["whatsappSent"], 1)
            self.assertEqual(sent_single.json()["emailSent"], 0)
            wa_mock.assert_awaited_once()
            email_mock.assert_not_awaited()

        # Send to site subscribers (including guest phone & guest email)
        with (
            patch("app.routers.admin.send_whatsapp", new=AsyncMock()) as wa_mock,
            patch("app.routers.admin.send_email", new=AsyncMock()) as email_mock,
        ):
            sent_subs = self.client.post(
                "/v1/admin/broadcasts",
                json={
                    "audience_type": "site_subscribers",
                    "channel_mode": "user_preference",
                    "site_id": str(site.id),
                    "body": "New semester dues open!",
                },
                headers=ops_headers,
            )
            self.assertEqual(sent_subs.status_code, 200)
            self.assertEqual(sent_subs.json()["whatsappSent"], 1)
            self.assertEqual(sent_subs.json()["emailSent"], 1)
            wa_mock.assert_awaited_once()
            email_mock.assert_awaited_once()

        # History & audit log persisted
        hist = self.client.get("/v1/admin/broadcasts", headers=support_headers)
        self.assertEqual(hist.status_code, 200)
        self.assertEqual(hist.json()["total"], 3)

        async with self.session_factory() as db:
            audits = (
                await db.execute(
                    select(AdminAuditLog).where(AdminAuditLog.action == "admin_broadcast_sent")
                )
            ).scalars().all()
            self.assertEqual(len(audits), 3)

    async def test_seamless_whatsapp_browse_subscribe_checkout_receipts_and_bugfixes(self) -> None:
        payer_phone = "+2348055551111"
        merchant_phone = "+2348055552222"

        async with self.session_factory() as db:
            # Non-Solana WhatsApp-only site owner (tests checkout fix!)
            wa_owner = User(address="whatsapp:+2348055559999", email="dept@uni.edu")
            merchant = User(address=str(Pubkey.new_unique()), email="shop@veil.test")
            db.add_all([wa_owner, merchant])
            await db.flush()
            db.add(WhatsAppLink(merchant_id=merchant.id, phone_e164=merchant_phone))
            site = Site(
                owner_id=wa_owner.id,
                name="Uniuyo CSC",
                slug="uniuyo-csc",
                status="published",
                draft_data={},
                published_data={},
                fossapay_setup_status="ready",
                fossapay_wallet_id="wal_uni",
                fossapay_split_code="SPL_UNI",
            )
            db.add(site)
            await db.flush()
            col = SiteCollection(
                site_id=site.id,
                name="NACOS Dues",
                slug="nacos-dues",
                amount_ngn=4000,
                status="published",
                form_fields=[
                    {"id": "level", "label": "Level", "type": "select", "required": True, "options": ["100L", "200L"]},
                ],
            )
            db.add(col)
            await db.commit()
            await db.refresh(wa_owner)
            await db.refresh(merchant)
            await db.refresh(site)
            await db.refresh(col)

            # 1. Unlinked payer browses sites -> interactive list
            sites_reply = await _build_inbound_reply(db, payer_phone, "sites")
            self.assertIn("Uniuyo CSC", sites_reply)
            self.assertIsNotNone(getattr(sites_reply, "interactive", None))
            self.assertEqual(sites_reply.interactive["interactive"]["type"], "list")

            # 2. Unlinked payer taps view_site -> interactive collections + subscribe row
            view_reply = await _build_inbound_reply(db, payer_phone, "Uniuyo CSC", button_id="view_site:uniuyo-csc")
            self.assertIn("NACOS Dues", view_reply)
            self.assertEqual(view_reply.interactive["interactive"]["type"], "list")

            # 3. Unlinked payer taps sub_site -> subscribed directly in WhatsApp
            sub_reply = await _build_inbound_reply(db, payer_phone, "Subscribe", button_id=f"sub_site:{site.id}")
            self.assertIn("Subscribed to Uniuyo CSC", sub_reply)
            subs_list_reply = await _build_inbound_reply(db, payer_phone, "subscriptions")
            self.assertIn("Uniuyo CSC", subs_list_reply)

            # 4. Unlinked payer taps pay_col -> interactive select buttons -> confirm -> FossaPay checkout
            start_reply = await _build_inbound_reply(db, payer_phone, "NACOS Dues", button_id=f"pay_col:{col.id}")
            self.assertIn("Level", start_reply)
            self.assertEqual(start_reply.interactive["interactive"]["type"], "button")

            ans_reply = await _build_inbound_reply(db, payer_phone, "100L", button_id="form_opt:1")
            self.assertIn("100L", ans_reply)
            self.assertIn("Confirm & Pay", json.dumps(ans_reply.interactive))

            fake_fiat = FiatPayment(
                user_id=wa_owner.id,
                flow=FiatPaymentFlow.CHECKOUT.value,
                status=FiatPaymentStatus.PENDING.value,
                reference="FP-TEST-1",
                amount="4000",
                amount_payable="4100",
                fee="100",
                bank_name="Wema Bank",
                account_number="0123456789",
                account_name="Uniuyo CSC",
            )
            with (
                patch("app.services.payment_intents.get_rates", new=AsyncMock(return_value={"usdc": Decimal("1500"), "sol": Decimal("250000")})),
                patch("app.routers.payments._ensure_intent_fiat_checkout", new=AsyncMock(return_value=fake_fiat)),
            ):
                checkout_reply = await _build_inbound_reply(
                    db, payer_phone, "Confirm & Pay", button_id="confirm_collection"
                )
            self.assertIn("0123456789", checkout_reply)
            self.assertIn("Wema Bank", checkout_reply)

            # 5. Simulate verified payment -> payer receives receipt in WhatsApp & `receipts` works
            intent = (await db.execute(select(PaymentIntent).where(PaymentIntent.site_collection_id == col.id))).scalars().first()
            self.assertIsNotNone(intent)
            intent.status = "funded"
            intent.paid_via = "fossapay"
            db.add(intent)
            rcp = SiteCollectionReceipt(
                receipt_number="RCP-2026-0001",
                site_id=site.id,
                collection_id=col.id,
                source_type="online",
                payment_intent_id=intent.id,
                payer_phone_e164=payer_phone,
                amount_ngn=4000,
                rendered_html="<p>Receipt</p>",
            )
            db.add(rcp)
            await db.commit()

            with patch("app.services.notifications.send_whatsapp", new=AsyncMock()) as wa_rcp:
                await notify_payer_collection_receipt(db, intent=intent, receipt=rcp)
                wa_rcp.assert_awaited_once()
                self.assertIn("RCP-2026-0001", wa_rcp.await_args.kwargs["message"]["interactive"]["body"]["text"])

            receipts_reply = await _build_inbound_reply(db, payer_phone, "receipts")
            self.assertIn("RCP-2026-0001", receipts_reply)
            self.assertIn("NACOS Dues", receipts_reply)

            # 6. Linked user can switch notification preference directly in WhatsApp
            notify_reply = await _build_inbound_reply(db, merchant_phone, "notify email")
            self.assertIn("updated to *Email*", notify_reply)
            await db.refresh(merchant)
            self.assertEqual(merchant.notification_channel, "email")

            # 7. Bugfix check: change_payment re-prompts amount & confirm_payment creates link cleanly
            db.add(
                WhatsAppSession(
                    phone_e164=merchant_phone,
                    state="awaiting_confirmation",
                    draft_amount_ngn="5000",
                    draft_memo="Design deposit",
                    updated_at=datetime.now(timezone.utc),
                )
            )
            await db.commit()
            change_reply = await _build_inbound_reply(
                db, merchant_phone, "Change details", button_id="change_payment"
            )
            self.assertIn("how much in naira", change_reply.lower())

            # Put back into awaiting_confirmation and confirm via button
            sess = await db.get(WhatsAppSession, merchant_phone)
            sess.state = "awaiting_confirmation"
            sess.draft_amount_ngn = "7500"
            sess.draft_memo = "Logo sprint"
            db.add(sess)
            await db.commit()

            with patch("app.services.payment_intents.get_rates", new=AsyncMock(return_value={"usdc": Decimal("1500"), "sol": Decimal("250000")})):
                confirmed = await _build_inbound_reply(
                    db, merchant_phone, "Create link", button_id="confirm_payment"
                )
            self.assertIn("Your payment link is ready", confirmed)
            self.assertIn("₦7,500", confirmed)


if __name__ == "__main__":
    unittest.main()
