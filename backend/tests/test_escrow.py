import json
import os
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from uuid import uuid4

os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///:memory:")
os.environ.setdefault("JWT_SECRET", "test-jwt-secret-at-least-32-chars-long")
os.environ.setdefault("FOSSAPAY_API_KEY", "fk_test_key")
os.environ.setdefault("FOSSAPAY_SECRET", "test_secret")
os.environ.setdefault("FOSSAPAY_WEBHOOK_SECRET", "whsec_test_secret")
os.environ.setdefault("ESCROW_PROGRAM_ID", "GKXZRHzkHjCuKpjrhcYnQNSy8BANMSz74oadvESxVzMA")

import jwt
from fastapi.testclient import TestClient
from solders.pubkey import Pubkey
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlmodel import SQLModel
from unittest.mock import AsyncMock, patch
import unittest

import app.models  # noqa: F401
from app.models.escrow import EscrowAgreement
from app.models.user import User
from app.services.solana_escrow import (
    ESCROW_ACCOUNT_DISCRIMINATOR,
    EscrowOnChain,
    MAX_RECIPIENTS,
    parse_escrow_account,
)
from core.config import settings
from core.session import get_session
from main import app


def _recipient_payload():
    return [
        {"name": "Ada", "walletAddress": str(Pubkey.new_unique()), "amountAtomic": "600"},
        {"name": "Bode", "walletAddress": str(Pubkey.new_unique()), "amountAtomic": "400"},
    ]


def _onchain(agreement: dict, *, state: str = "initialized", **overrides) -> EscrowOnChain:
    release_at = datetime.fromisoformat(agreement["releaseAt"].replace("Z", "+00:00"))
    values = dict(
        address=agreement["escrowAddress"],
        version=1,
        depositor=agreement["depositor"],
        mint=agreement["mint"],
        escrow_id=int(agreement["escrowId"]),
        total_amount=int(agreement["totalAmountAtomic"]),
        released_amount=0,
        recipient_count=len(agreement["recipients"]),
        recipients=tuple(
            (item["walletAddress"], int(item["amountAtomic"]))
            for item in agreement["recipients"]
        ),
        released_bitmap=0,
        release_at=int(release_at.timestamp()),
        created_at=int(release_at.timestamp()) - 60,
        funded_at=0,
        locked_at=0,
        released_at=0,
        cancelled_at=0,
        refunded_at=0,
        state=state,
        agreement_hash=bytes.fromhex(agreement["agreementHash"]),
    )
    values.update(overrides)
    return EscrowOnChain(**values)


class EscrowRouterTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self._previous_program_id = settings.ESCROW_PROGRAM_ID
        settings.ESCROW_PROGRAM_ID = "GKXZRHzkHjCuKpjrhcYnQNSy8BANMSz74oadvESxVzMA"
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
            user = User(address=str(Pubkey.new_unique()))
            other = User(address=str(Pubkey.new_unique()))
            db.add(user)
            db.add(other)
            await db.commit()
            await db.refresh(user)
            await db.refresh(other)
            self.user = user
            self.other = other

        self.token = jwt.encode(
            {"sub": str(self.user.id)}, settings.JWT_SECRET, algorithm="HS256"
        )
        self.other_token = jwt.encode(
            {"sub": str(self.other.id)}, settings.JWT_SECRET, algorithm="HS256"
        )
        self.client = TestClient(app)

    async def asyncTearDown(self) -> None:
        app.dependency_overrides.clear()
        settings.ESCROW_PROGRAM_ID = self._previous_program_id
        await self.engine.dispose()

    def auth(self, token: str | None = None) -> dict:
        return {"Authorization": f"Bearer {token or self.token}"}

    def create_agreement(self, **overrides) -> dict:
        recipients = overrides.pop("recipients", _recipient_payload())
        payload = {
            "title": "Website milestone",
            "token": "USDC",
            "releaseAt": (datetime.now(timezone.utc) + timedelta(days=2)).isoformat(),
            "recipients": recipients,
            **overrides,
        }
        response = self.client.post(
            "/v1/escrow/agreements", json=payload, headers=self.auth()
        )
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    async def test_create_and_list_agreement(self) -> None:
        data = self.create_agreement()
        self.assertEqual(data["status"], "draft")
        self.assertEqual(data["totalAmountAtomic"], "1000")
        self.assertEqual(data["token"], "USDC")
        self.assertGreater(int(data["escrowId"]), 0)
        self.assertIsNotNone(data["escrowAddress"])
        self.assertIsNotNone(data["vaultAddress"])
        self.assertEqual(len(data["agreementHash"]), 64)

        listing = self.client.get("/v1/escrow/agreements", headers=self.auth())
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(len(listing.json()), 1)

    async def test_other_user_cannot_read_agreement(self) -> None:
        data = self.create_agreement()
        response = self.client.get(
            f"/v1/escrow/agreements/{data['id']}", headers=self.auth(self.other_token)
        )
        self.assertEqual(response.status_code, 404)

    async def test_validation_rejects_duplicate_and_bad_amounts(self) -> None:
        wallet = str(Pubkey.new_unique())
        duplicate = [
            {"name": "A", "walletAddress": wallet, "amountAtomic": "100"},
            {"name": "B", "walletAddress": wallet, "amountAtomic": "100"},
        ]
        response = self.client.post(
            "/v1/escrow/agreements",
            json={
                "title": "Bad",
                "releaseAt": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
                "recipients": duplicate,
            },
            headers=self.auth(),
        )
        self.assertEqual(response.status_code, 400)

        bad_amount = [{"name": "A", "walletAddress": wallet, "amountAtomic": "-1"}]
        response = self.client.post(
            "/v1/escrow/agreements",
            json={
                "title": "Bad",
                "releaseAt": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
                "recipients": bad_amount,
            },
            headers=self.auth(),
        )
        self.assertEqual(response.status_code, 400)

        past = [
            {
                "name": "A",
                "walletAddress": wallet,
                "amountAtomic": "100",
            }
        ]
        response = self.client.post(
            "/v1/escrow/agreements",
            json={
                "title": "Bad",
                "releaseAt": (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(),
                "recipients": past,
            },
            headers=self.auth(),
        )
        self.assertEqual(response.status_code, 400)

    async def test_full_confirmation_flow_reads_chain_state(self) -> None:
        data = self.create_agreement()
        data["depositor"] = self.user.address

        with patch(
            "app.routers.escrow.solana_escrow.verify_signature_confirmed",
            new=AsyncMock(return_value=True),
        ), patch(
            "app.routers.escrow.solana_escrow.fetch_escrow_account",
            new=AsyncMock(return_value=_onchain(data)),
        ), patch(
            "app.routers.escrow.solana_escrow.fetch_vault_balance",
            new=AsyncMock(return_value=1000),
        ):
            response = self.client.post(
                f"/v1/escrow/agreements/{data['id']}/confirm-initialized",
                json={"signature": "init-sig"},
                headers=self.auth(),
            )
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()["status"], "initialized")
            self.assertEqual(response.json()["initSignature"], "init-sig")

            funded = _onchain(data, state="funded", funded_at=1)
            with patch(
                "app.routers.escrow.solana_escrow.fetch_escrow_account",
                new=AsyncMock(return_value=funded),
            ):
                response = self.client.post(
                    f"/v1/escrow/agreements/{data['id']}/confirm-funded",
                    json={"signature": "fund-sig"},
                    headers=self.auth(),
                )
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json()["status"], "funded")

            locked = _onchain(data, state="locked", funded_at=1, locked_at=2)
            with patch(
                "app.routers.escrow.solana_escrow.fetch_escrow_account",
                new=AsyncMock(return_value=locked),
            ):
                response = self.client.post(
                    f"/v1/escrow/agreements/{data['id']}/confirm-locked",
                    json={"signature": "lock-sig"},
                    headers=self.auth(),
                )
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json()["status"], "locked")

            partial = _onchain(
                data,
                state="locked",
                funded_at=1,
                locked_at=2,
                released_amount=600,
                released_bitmap=0b01,
            )
            with patch(
                "app.routers.escrow.solana_escrow.fetch_escrow_account",
                new=AsyncMock(return_value=partial),
            ):
                response = self.client.post(
                    f"/v1/escrow/agreements/{data['id']}/confirm-release",
                    json={"signatures": ["release-sig-1"]},
                    headers=self.auth(),
                )
                self.assertEqual(response.status_code, 200, response.text)
                body = response.json()
                self.assertEqual(body["status"], "locked")
                self.assertEqual(body["releasedAmountAtomic"], "600")
                self.assertEqual(body["releaseSignatures"], ["release-sig-1"])

            released = _onchain(
                data,
                state="released",
                funded_at=1,
                locked_at=2,
                released_amount=1000,
                released_bitmap=0b11,
            )
            with patch(
                "app.routers.escrow.solana_escrow.fetch_escrow_account",
                new=AsyncMock(return_value=released),
            ):
                response = self.client.post(
                    f"/v1/escrow/agreements/{data['id']}/confirm-release",
                    json={"signatures": ["release-sig-2"]},
                    headers=self.auth(),
                )
                self.assertEqual(response.status_code, 200, response.text)
                body = response.json()
                self.assertEqual(body["status"], "released")
                self.assertEqual(body["releasedAmountAtomic"], "1000")
                self.assertEqual(
                    body["releaseSignatures"], ["release-sig-1", "release-sig-2"]
                )

        events = self.client.get(
            f"/v1/escrow/agreements/{data['id']}/events", headers=self.auth()
        )
        self.assertEqual(events.status_code, 200)
        event_types = [event["eventType"] for event in events.json()]
        self.assertIn("agreement_created", event_types)
        self.assertIn("escrow_initialized", event_types)
        self.assertIn("escrow_released", event_types)

    async def test_mismatched_onchain_commitment_is_rejected(self) -> None:
        data = self.create_agreement()
        data["depositor"] = self.user.address
        wrong_mint = str(Pubkey.new_unique())
        with patch(
            "app.routers.escrow.solana_escrow.verify_signature_confirmed",
            new=AsyncMock(return_value=True),
        ), patch(
            "app.routers.escrow.solana_escrow.fetch_escrow_account",
            new=AsyncMock(return_value=_onchain(data, mint=wrong_mint)),
        ):
            response = self.client.post(
                f"/v1/escrow/agreements/{data['id']}/confirm-initialized",
                json={"signature": "init-sig"},
                headers=self.auth(),
            )
        self.assertEqual(response.status_code, 409)

    async def test_draft_can_be_cancelled_offchain(self) -> None:
        data = self.create_agreement()
        response = self.client.post(
            f"/v1/escrow/agreements/{data['id']}/cancel-draft", headers=self.auth()
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "cancelled")


class EscrowParserTests(unittest.TestCase):
    def test_parses_program_account_layout(self) -> None:
        depositor = Pubkey.new_unique()
        mint = Pubkey.new_unique()
        wallet_one = Pubkey.new_unique()
        wallet_two = Pubkey.new_unique()
        recipients = [(wallet_one, 600), (wallet_two, 400)]
        agreement = bytes.fromhex("ab" * 32)

        data = bytearray(ESCROW_ACCOUNT_DISCRIMINATOR)
        data += bytes([1])
        data += bytes(depositor)
        data += bytes(mint)
        data += (77).to_bytes(8, "little")
        data += (1000).to_bytes(8, "little")
        data += (600).to_bytes(8, "little")
        data += bytes([2])
        for index in range(MAX_RECIPIENTS):
            wallet, amount = recipients[index] if index < len(recipients) else (Pubkey.new_unique(), 0)
            data += bytes(wallet) + amount.to_bytes(8, "little")
        data += (0b01).to_bytes(8, "little")
        for value in (2_000_000, 1_999_000, 1_999_500, 2_000_100, 0, 0, 0):
            data += value.to_bytes(8, "little", signed=True)
        data += bytes([2])  # Locked
        data += agreement
        data += bytes([255, 254])

        parsed = parse_escrow_account(bytes(data), "escrow-address")
        self.assertEqual(parsed.depositor, str(depositor))
        self.assertEqual(parsed.mint, str(mint))
        self.assertEqual(parsed.escrow_id, 77)
        self.assertEqual(parsed.total_amount, 1000)
        self.assertEqual(parsed.released_amount, 600)
        self.assertEqual(parsed.recipient_count, 2)
        self.assertEqual(parsed.recipients, ((str(wallet_one), 600), (str(wallet_two), 400)))
        self.assertEqual(parsed.state, "locked")
        self.assertEqual(parsed.agreement_hash, agreement)

    def test_rejects_foreign_account(self) -> None:
        with self.assertRaises(Exception):
            parse_escrow_account(b"\0" * 900, "escrow-address")
