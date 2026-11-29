"""Solana-side helpers for the opt-in escrow feature.

The on-chain program is authoritative. This module reads escrow accounts and
token balances directly from the configured RPC and parses the fixed Anchor
account layout, so the database can never authorize a payout on its own.
"""

from __future__ import annotations

import asyncio
import hashlib
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

from solana.rpc.async_api import AsyncClient
from solana.rpc.commitment import Confirmed
from solders.pubkey import Pubkey
from solders.signature import Signature
from solders.transaction_status import TransactionConfirmationStatus

from core.config import settings


MAX_RECIPIENTS = 16
MAX_RELEASE_BATCH = 4

ESCROW_SEED = b"escrow"
VAULT_SEED = b"vault"
CONFIG_SEED = b"config"

ESCROW_ACCOUNT_DISCRIMINATOR = hashlib.sha256(b"account:Escrow").digest()[:8]
STATE_NAMES = (
    "initialized",
    "funded",
    "locked",
    "released",
    "cancelled",
    "refunded",
)


class EscrowNotConfigured(RuntimeError):
    pass


class EscrowAccountError(RuntimeError):
    pass


@dataclass(frozen=True)
class EscrowOnChain:
    address: str
    version: int
    depositor: str
    mint: str
    escrow_id: int
    total_amount: int
    released_amount: int
    recipient_count: int
    recipients: tuple[tuple[str, int], ...]
    released_bitmap: int
    release_at: int
    created_at: int
    funded_at: int
    locked_at: int
    released_at: int
    cancelled_at: int
    refunded_at: int
    state: str
    agreement_hash: bytes

    @property
    def is_fully_released(self) -> bool:
        return self.released_amount == self.total_amount


def get_program_id() -> Pubkey:
    raw = (settings.ESCROW_PROGRAM_ID or "").strip()
    if not raw:
        raise EscrowNotConfigured(
            "ESCROW_PROGRAM_ID is not configured on this backend."
        )
    try:
        return Pubkey.from_string(raw)
    except ValueError as exc:
        raise EscrowNotConfigured("ESCROW_PROGRAM_ID is not a valid Solana address.") from exc


def derive_escrow_address(depositor: str, escrow_id: int) -> str:
    program_id = get_program_id()
    seeds = [
        ESCROW_SEED,
        bytes(Pubkey.from_string(depositor)),
        int(escrow_id).to_bytes(8, "little"),
    ]
    address, _bump = Pubkey.find_program_address(seeds, program_id)
    return str(address)


def derive_vault_address(escrow_address: str) -> str:
    program_id = get_program_id()
    escrow = Pubkey.from_string(escrow_address)
    address, _bump = Pubkey.find_program_address(
        [VAULT_SEED, bytes(escrow)], program_id
    )
    return str(address)


def agreement_hash(
    agreement_id: str,
    title: str,
    mint: str,
    total_amount_atomic: str,
    release_at: datetime,
) -> str:
    payload = "|".join(
        (
            agreement_id,
            title.strip(),
            mint,
            str(int(total_amount_atomic)),
            release_at.astimezone(timezone.utc).isoformat()
            if release_at.tzinfo
            else release_at.replace(tzinfo=timezone.utc).isoformat(),
        )
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class _Reader:
    def __init__(self, data: bytes):
        self.data = data
        self.offset = 0

    def take(self, size: int) -> bytes:
        end = self.offset + size
        if end > len(self.data):
            raise EscrowAccountError("Escrow account data is truncated.")
        chunk = self.data[self.offset:end]
        self.offset = end
        return chunk

    def u8(self) -> int:
        return self.take(1)[0]

    def u64(self) -> int:
        return int.from_bytes(self.take(8), "little")

    def i64(self) -> int:
        return int.from_bytes(self.take(8), "little", signed=True)

    def pubkey(self) -> str:
        return str(Pubkey.from_bytes(self.take(32)))


def parse_escrow_account(data: bytes, address: str) -> EscrowOnChain:
    if len(data) < 8 or data[:8] != ESCROW_ACCOUNT_DISCRIMINATOR:
        raise EscrowAccountError("Account is not a Veil escrow account.")

    reader = _Reader(data[8:])
    version = reader.u8()
    depositor = reader.pubkey()
    mint = reader.pubkey()
    escrow_id = reader.u64()
    total_amount = reader.u64()
    released_amount = reader.u64()
    recipient_count = reader.u8()
    if recipient_count > MAX_RECIPIENTS:
        raise EscrowAccountError("Escrow recipient count exceeds the program limit.")

    recipients = []
    for _ in range(MAX_RECIPIENTS):
        wallet = reader.pubkey()
        amount = reader.u64()
        recipients.append((wallet, amount))
    recipients = tuple(recipients[:recipient_count])

    released_bitmap = reader.u64()
    release_at = reader.i64()
    created_at = reader.i64()
    funded_at = reader.i64()
    locked_at = reader.i64()
    released_at = reader.i64()
    cancelled_at = reader.i64()
    refunded_at = reader.i64()
    state_index = reader.u8()
    if state_index >= len(STATE_NAMES):
        raise EscrowAccountError("Escrow account has an unknown state.")
    agreement = reader.take(32)
    reader.u8()  # escrow bump
    reader.u8()  # vault bump

    return EscrowOnChain(
        address=address,
        version=version,
        depositor=depositor,
        mint=mint,
        escrow_id=escrow_id,
        total_amount=total_amount,
        released_amount=released_amount,
        recipient_count=recipient_count,
        recipients=recipients,
        released_bitmap=released_bitmap,
        release_at=release_at,
        created_at=created_at,
        funded_at=funded_at,
        locked_at=locked_at,
        released_at=released_at,
        cancelled_at=cancelled_at,
        refunded_at=refunded_at,
        state=STATE_NAMES[state_index],
        agreement_hash=agreement,
    )


async def verify_signature_confirmed(signature_str: str, attempts: int = 5) -> bool:
    try:
        signature = Signature.from_string(signature_str)
    except (ValueError, TypeError):
        return False

    async with AsyncClient(settings.SOLANA_RPC_URL, commitment=Confirmed) as client:
        for attempt in range(attempts):
            try:
                response = await client.get_signature_statuses(
                    [signature], search_transaction_history=True
                )
            except Exception:
                if attempt == attempts - 1:
                    return False
                await asyncio.sleep(0.8)
                continue

            status = response.value[0] if response.value else None
            if status is not None:
                if status.err is not None:
                    return False
                if status.confirmation_status in (
                    TransactionConfirmationStatus.Confirmed,
                    TransactionConfirmationStatus.Finalized,
                ):
                    return True
            if attempt < attempts - 1:
                await asyncio.sleep(0.8)
    return False


async def fetch_escrow_account(
    escrow_address: str, attempts: int = 3
) -> Optional[EscrowOnChain]:
    try:
        escrow = Pubkey.from_string(escrow_address)
    except ValueError as exc:
        raise EscrowAccountError("Invalid escrow address.") from exc

    program_id = get_program_id()
    async with AsyncClient(settings.SOLANA_RPC_URL, commitment=Confirmed) as client:
        for attempt in range(attempts):
            response = await client.get_account_info(escrow, commitment=Confirmed)
            account = response.value
            if account is not None:
                if account.owner != program_id:
                    raise EscrowAccountError(
                        "Escrow account is not owned by the configured program."
                    )
                return parse_escrow_account(bytes(account.data), escrow_address)
            if attempt < attempts - 1:
                await asyncio.sleep(0.8)
    return None


async def fetch_vault_balance(vault_address: str) -> Optional[int]:
    try:
        vault = Pubkey.from_string(vault_address)
    except ValueError as exc:
        raise EscrowAccountError("Invalid vault address.") from exc

    async with AsyncClient(settings.SOLANA_RPC_URL, commitment=Confirmed) as client:
        try:
            response = await client.get_token_account_balance(
                vault, commitment=Confirmed
            )
        except Exception:
            return None
    if response.value is None:
        return None
    return int(response.value.amount)
