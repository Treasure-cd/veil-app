import hashlib
import hmac
import os
import unittest
from decimal import Decimal
from unittest.mock import AsyncMock, patch

os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///:memory:")
os.environ.setdefault("JWT_SECRET", "test-jwt-secret-at-least-32-characters-long")
os.environ.setdefault("FOSSAPAY_API_KEY", "fk_test_key")
os.environ.setdefault("FOSSAPAY_SECRET", "test_secret")
os.environ.setdefault("FOSSAPAY_WEBHOOK_SECRET", "whsec_test_secret")

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlmodel import SQLModel, select

import app.models  # noqa: F401
from app.models.payment import PaymentIntent
from app.models.user import User
from app.models.whatsapp import WhatsAppDecisionRecord, WhatsAppLink
from app.routers.whatsapp import _build_inbound_reply
from app.services.whatsapp_decision import (
    _canonical_json,
    _decimal_text,
    _signing_seed,
    format_decision_record,
)
from core.config import settings

PHONE = "2348012345678"


class CanonicalSerializationTests(unittest.TestCase):
    def test_decimal_text_is_stable_across_representations(self) -> None:
        self.assertEqual(_decimal_text(Decimal("1500.0")), "1500")
        self.assertEqual(_decimal_text(Decimal("1500.00")), "1500")
        self.assertEqual(_decimal_text(1500.0), "1500")
        self.assertEqual(_decimal_text("1500.0"), "1500")
        self.assertEqual(_decimal_text(Decimal("0.10")), "0.1")
        self.assertIsNone(_decimal_text(None))

    def test_canonical_json_is_deterministic(self) -> None:
        payload = {"b": 2, "a": {"rate": "1500", "amount": "5000"}}
        self.assertEqual(
            _canonical_json(payload),
            '{"a":{"amount":"5000","rate":"1500"},"b":2}',
        )

    def test_fallback_key_derivation_is_domain_separated(self) -> None:
        with patch.object(settings, "WHATSAPP_DECISION_RECORD_KEY", None):
            seed = _signing_seed()
        expected = hmac.new(
            settings.JWT_SECRET.encode("utf-8"),
            b"veil-whatsapp-decision-record-v1",
            hashlib.sha256,
        ).digest()
        self.assertEqual(seed, expected)
        self.assertNotEqual(seed, hashlib.sha256(settings.JWT_SECRET.encode()).digest())


class WhatsAppDecisionRecordTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with self.engine.begin() as conn:
            await conn.run_sync(SQLModel.metadata.create_all)
        self.session_factory = async_sessionmaker(
            self.engine, class_=AsyncSession, expire_on_commit=False
        )
        async with self.session_factory() as db:
            self.user = User(address="7EcDhSYGxXyscszYEp35KHN8vvw3svAuLKTzXwCFLtV")
            db.add(self.user)
            await db.flush()
            db.add(WhatsAppLink(merchant_id=self.user.id, phone_e164=f"+{PHONE}"))
            await db.commit()

    async def asyncTearDown(self) -> None:
        await self.engine.dispose()

    async def _create_link(self, body: str) -> PaymentIntent:
        async with self.session_factory() as db:
            with (
                patch.object(settings, "WHATSAPP_DECISION_RECORDS_ENABLED", True),
                patch("app.services.payment_intents.get_rates", new=AsyncMock(
                    return_value={"usdc": Decimal("1500"), "sol": Decimal("220000")}
                )),
            ):
                reply = await _build_inbound_reply(db, PHONE, body)
            self.assertIn("Checkout link:", reply)
            return (
                await db.execute(
                    select(PaymentIntent).where(PaymentIntent.user_id == self.user.id)
                )
            ).scalars().one()

    async def _record(self, intent_id) -> WhatsAppDecisionRecord:
        async with self.session_factory() as db:
            return (
                await db.execute(
                    select(WhatsAppDecisionRecord).where(
                        WhatsAppDecisionRecord.payment_intent_id == intent_id
                    )
                )
            ).scalars().one()

    async def test_regex_decision_is_signed_and_stores_hash_only_by_default(self) -> None:
        body = "link 1.5k for lunch"
        intent = await self._create_link(body)
        record = await self._record(intent.id)

        self.assertEqual(record.message_sha256, hashlib.sha256(body.encode()).hexdigest())
        self.assertIsNone(record.message_text)
        self.assertEqual(record.parser_source, "regex")
        self.assertIsNone(record.parser_model)
        self.assertEqual(record.rate_ngn_per_token, intent.rate_ngn_per_token)

        formatted = format_decision_record(record)
        self.assertEqual(formatted["signatureStatus"], "valid")
        self.assertEqual(formatted["parsed"]["amountNgn"], "1500")
        self.assertEqual(formatted["rateNgnPerToken"], "1500")
        self.assertEqual(formatted["parsed"]["memo"], "lunch")
        self.assertFalse(formatted["messageTextStored"])

    async def test_message_text_is_kept_only_when_opted_in(self) -> None:
        body = "link 5k for generator repair"
        async with self.session_factory() as db:
            with (
                patch.object(settings, "WHATSAPP_DECISION_RECORDS_ENABLED", True),
                patch.object(settings, "WHATSAPP_DECISION_RECORDS_STORE_TEXT", True),
                patch("app.services.payment_intents.get_rates", new=AsyncMock(
                    return_value={"usdc": Decimal("1500"), "sol": Decimal("220000")}
                )),
            ):
                reply = await _build_inbound_reply(db, PHONE, body)
            self.assertIn("Checkout link:", reply)
            intent = (
                await db.execute(
                    select(PaymentIntent).where(PaymentIntent.user_id == self.user.id)
                )
            ).scalars().one()

        record = await self._record(intent.id)
        self.assertEqual(record.message_text, body)
        self.assertEqual(format_decision_record(record)["signatureStatus"], "valid")

    async def test_no_record_is_written_when_feature_is_off(self) -> None:
        async with self.session_factory() as db:
            with (
                patch.object(settings, "WHATSAPP_DECISION_RECORDS_ENABLED", False),
                patch("app.services.payment_intents.get_rates", new=AsyncMock(
                    return_value={"usdc": Decimal("1500"), "sol": Decimal("220000")}
                )),
            ):
                reply = await _build_inbound_reply(db, PHONE, "link 5k for lunch")
            self.assertIn("Checkout link:", reply)
            records = (
                await db.execute(select(WhatsAppDecisionRecord))
            ).scalars().all()

        self.assertEqual(records, [])

    async def test_gemini_provenance_is_recorded(self) -> None:
        body = "Abeg collect twenty five thousand five hundred naira for shoes"
        ai_result = {
            "intent": "create_link",
            "code": None,
            "amount_ngn": Decimal("25500"),
            "memo": "shoes",
            "amount_error": None,
            "receive_mode": None,
            "crypto_only": False,
        }
        async with self.session_factory() as db:
            with (
                patch.object(settings, "WHATSAPP_DECISION_RECORDS_ENABLED", True),
                patch.object(settings, "GEMINI_MODEL", "gemini-test-model"),
                patch(
                    "app.routers.whatsapp.parse_message_with_gemini",
                    new=AsyncMock(return_value=ai_result),
                ),
                patch("app.services.payment_intents.get_rates", new=AsyncMock(
                    return_value={"usdc": Decimal("1500"), "sol": Decimal("220000")}
                )),
            ):
                reply = await _build_inbound_reply(db, PHONE, body)
            self.assertIn("Checkout link:", reply)
            intent = (
                await db.execute(
                    select(PaymentIntent).where(PaymentIntent.user_id == self.user.id)
                )
            ).scalars().one()

        record = await self._record(intent.id)
        formatted = format_decision_record(record)
        self.assertEqual(formatted["parserSource"], "gemini")
        self.assertEqual(formatted["parserModel"], "gemini-test-model")
        self.assertEqual(formatted["parsed"]["amountNgn"], "25500")
        self.assertEqual(formatted["signatureStatus"], "valid")

    async def test_tampered_row_is_reported_as_invalid(self) -> None:
        intent = await self._create_link("link 5k for lunch")
        record = await self._record(intent.id)

        async with self.session_factory() as db:
            stored = await db.get(WhatsAppDecisionRecord, record.id)
            stored.parser_source = "gemini"
            db.add(stored)
            await db.commit()
            stored = await db.get(WhatsAppDecisionRecord, record.id)
            self.assertEqual(format_decision_record(stored)["signatureStatus"], "invalid")


if __name__ == "__main__":
    unittest.main()
