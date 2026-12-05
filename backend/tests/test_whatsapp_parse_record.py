import os
import unittest
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///:memory:")
os.environ.setdefault("JWT_SECRET", "test-jwt-secret-at-least-32-characters-long")
os.environ.setdefault("FOSSAPAY_API_KEY", "fk_test_key")
os.environ.setdefault("FOSSAPAY_SECRET", "test_secret")
os.environ.setdefault("FOSSAPAY_WEBHOOK_SECRET", "whsec_test_secret")

from app.services import parse_record
from app.services.parse_record import (
    PARSE_RECORD_TYPE,
    anchor_with_nirium,
    build_parse_record,
    canonical_json,
    record_whatsapp_parse,
    sha256_hex,
)
from core.config import settings


def _intent():
    return SimpleNamespace(
        id=uuid4(),
        amount_atomic="9876543",
        rate_ngn_per_token="1518.75",
        mint="EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v",
    )


PARSED = {
    "amount_ngn": Decimal("15000"),
    "memo": "Chidi sneakers",
    "receive_mode": "private",
    "crypto_only": True,
}
MESSAGE = "abeg bill Chidi fifteen thousand naira for sneakers private crypto only"


class FakeResponse:
    def __init__(self, status_code, body):
        self.status_code = status_code
        self._body = body

    def json(self):
        return self._body


class FakeClient:
    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.calls = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def post(self, url, json):
        self.calls.append((url, json))
        if self.error:
            raise self.error
        return self.response


class ParseRecordTests(unittest.IsolatedAsyncioTestCase):
    def test_record_has_message_hash_not_text(self) -> None:
        intent = _intent()
        record = build_parse_record(intent=intent, message=MESSAGE, parsed=PARSED, parsed_by="gemini", model="gemini-3.5-flash-lite")
        self.assertEqual(record["type"], PARSE_RECORD_TYPE)
        self.assertEqual(record["intentId"], str(intent.id))
        self.assertEqual(record["messageSha256"], sha256_hex(MESSAGE))
        self.assertNotIn(MESSAGE, canonical_json(record))
        self.assertEqual(record["parsedBy"], "gemini")
        self.assertEqual(record["model"], "gemini-3.5-flash-lite")
        self.assertEqual(record["parsed"]["amountNgn"], "15000")
        self.assertEqual(record["rateNgnPerToken"], "1518.75")

    def test_regex_records_no_model(self) -> None:
        record = build_parse_record(intent=_intent(), message="5000 for lunch", parsed=PARSED, parsed_by="regex", model="gemini-x")
        self.assertIsNone(record["model"])

    def test_hash_is_stable_across_key_order(self) -> None:
        a = {"b": 1, "a": {"y": 2, "x": "₦"}}
        b = {"a": {"x": "₦", "y": 2}, "b": 1}
        self.assertEqual(sha256_hex(canonical_json(a)), sha256_hex(canonical_json(b)))

    async def test_nirium_off_by_default_makes_no_request(self) -> None:
        with patch.object(settings, "NIRIUM_AUDIT_URL", None), patch.object(parse_record.httpx, "AsyncClient") as client:
            self.assertIsNone(await anchor_with_nirium("ab" * 32))
        client.assert_not_called()

    async def test_nirium_receives_only_the_hash(self) -> None:
        sha = "cd" * 32
        fake = FakeClient(FakeResponse(201, {"cid": "QmTest", "content_sha256": sha}))
        with patch.object(settings, "NIRIUM_AUDIT_URL", "https://nirium.test/"), patch.object(parse_record.httpx, "AsyncClient", return_value=fake):
            cid = await anchor_with_nirium(sha)
        self.assertEqual(cid, "QmTest")
        url, body = fake.calls[0]
        self.assertEqual(url, "https://nirium.test/api/audit/log")
        self.assertEqual(body, {"hash": sha, "tag": "veil-whatsapp-parse"})

    async def test_nirium_failures_never_raise(self) -> None:
        sha = "ef" * 32
        cases = [
            FakeClient(error=TimeoutError("slow")),
            FakeClient(FakeResponse(503, {"error": "down"})),
            FakeClient(FakeResponse(201, {"cid": "QmX", "content_sha256": "00" * 32})),
        ]
        for fake in cases:
            with patch.object(settings, "NIRIUM_AUDIT_URL", "https://nirium.test"), patch.object(parse_record.httpx, "AsyncClient", return_value=fake):
                self.assertIsNone(await anchor_with_nirium(sha))

    async def test_trace_event_keeps_record_text_and_cid(self) -> None:
        intent = _intent()
        db = MagicMock()
        with (
            patch.object(parse_record, "anchor_with_nirium", new=AsyncMock(return_value="QmAnchored")),
            patch.object(parse_record, "record_trace_event", new=AsyncMock()) as trace,
        ):
            details = await record_whatsapp_parse(db, intent=intent, message=MESSAGE, parsed=PARSED, parsed_by="gemini", model="m")
        kwargs = trace.await_args.kwargs
        self.assertEqual(kwargs["event_type"], "whatsapp_parse_recorded")
        self.assertEqual(kwargs["payment_intent_id"], intent.id)
        self.assertEqual(details["message"], MESSAGE)
        self.assertEqual(details["recordSha256"], sha256_hex(canonical_json(details["record"])))
        self.assertEqual(details["niriumCid"], "QmAnchored")
        self.assertEqual(details["verifyUrl"], "https://nirium.xyz/verify?cid=QmAnchored")

    async def test_trace_failure_does_not_raise(self) -> None:
        with (
            patch.object(parse_record, "anchor_with_nirium", new=AsyncMock(return_value=None)),
            patch.object(parse_record, "record_trace_event", new=AsyncMock(side_effect=RuntimeError("db"))),
        ):
            details = await record_whatsapp_parse(MagicMock(), intent=_intent(), message="5k", parsed=PARSED, parsed_by="regex", model=None)
        self.assertNotIn("niriumCid", details)


if __name__ == "__main__":
    unittest.main()
