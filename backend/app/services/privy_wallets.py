import base64
from dataclasses import dataclass
from typing import Any

import httpx
from solders.transaction import VersionedTransaction

from core.config import settings

ASSOCIATED_TOKEN_PROGRAM_ID = "ATokenGPvbdGVxr1b2hvZbsiqW5xWH25efTNsLJA8knL"
COMPUTE_BUDGET_PROGRAM_ID = "ComputeBudget111111111111111111111111111111"


class PrivyWalletError(Exception):
    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class ProvisionedPrivyWallet:
    wallet_id: str
    address: str


def is_privy_multisig_enabled() -> bool:
    return bool(
        (settings.PRIVY_APP_ID or "").strip()
        and (settings.PRIVY_APP_SECRET or "").strip()
        and (settings.VEIL_TREASURY_PROGRAM_ID or "").strip()
    )


def _privy_headers() -> dict[str, str]:
    app_id = (settings.PRIVY_APP_ID or "").strip()
    app_secret = (settings.PRIVY_APP_SECRET or "").strip()
    if not app_id or not app_secret:
        raise PrivyWalletError("Privy server wallet credentials are not configured.", 503)
    basic = base64.b64encode(f"{app_id}:{app_secret}".encode("utf-8")).decode("ascii")
    return {
        "Authorization": f"Basic {basic}",
        "privy-app-id": app_id,
        "Content-Type": "application/json",
    }


def validate_multisig_transaction(
    transaction_b64: str,
    expected_signer_address: str,
    treasury_program_id: str,
) -> VersionedTransaction:
    """Ensure the unsigned tx only signs for the user's Privy wallet on veil_treasury."""
    try:
        raw = base64.b64decode(transaction_b64, validate=True)
        tx = VersionedTransaction.from_bytes(raw)
    except Exception as exc:
        raise PrivyWalletError(f"Invalid base64 Solana transaction: {exc}", 400) from exc

    message = tx.message
    account_keys = [str(key) for key in message.account_keys]
    if not account_keys:
        raise PrivyWalletError("Transaction contains no accounts.", 400)

    if account_keys[0] != expected_signer_address:
        raise PrivyWalletError(
            "Transaction fee payer does not match the authenticated exec's Privy wallet.",
            403,
        )

    instructions = list(message.instructions)
    if not instructions:
        raise PrivyWalletError("Transaction contains no instructions.", 400)

    allowed_programs = {
        treasury_program_id.strip(),
        ASSOCIATED_TOKEN_PROGRAM_ID,
        COMPUTE_BUDGET_PROGRAM_ID,
    }
    touches_treasury = False
    for ix in instructions:
        if ix.program_id_index >= len(account_keys):
            raise PrivyWalletError("Instruction references an out-of-range program index.", 400)
        program_id = account_keys[ix.program_id_index]
        if program_id not in allowed_programs:
            raise PrivyWalletError(
                f"Unauthorized program in Privy multisig transaction: {program_id}",
                403,
            )
        if program_id == treasury_program_id.strip():
            touches_treasury = True

    if not touches_treasury:
        raise PrivyWalletError(
            "Transaction must invoke the configured Veil Treasury program.",
            403,
        )

    return tx


class PrivyWalletClient:
    def __init__(self, base_url: str | None = None, timeout: float = 20.0):
        self.base_url = (base_url or settings.PRIVY_API_BASE_URL).rstrip("/")
        self.timeout = timeout

    async def create_solana_wallet(self) -> ProvisionedPrivyWallet:
        url = f"{self.base_url}/wallets"
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.post(
                url,
                headers=_privy_headers(),
                json={"chain_type": "solana"},
            )
        if resp.status_code >= 400:
            raise PrivyWalletError(
                f"Privy wallet creation failed ({resp.status_code}): {resp.text[:300]}",
                502,
            )
        data: dict[str, Any] = resp.json()
        wallet_id = str(data.get("id") or "").strip()
        address = str(data.get("address") or "").strip()
        if not wallet_id or not address:
            raise PrivyWalletError("Privy returned an incomplete Solana wallet payload.", 502)
        return ProvisionedPrivyWallet(wallet_id=wallet_id, address=address)

    async def sign_solana_transaction(self, wallet_id: str, transaction_b64: str) -> str:
        url = f"{self.base_url}/wallets/{wallet_id}/rpc"
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.post(
                url,
                headers=_privy_headers(),
                json={
                    "method": "signTransaction",
                    "params": {
                        "transaction": transaction_b64,
                        "encoding": "base64",
                    },
                },
            )
        if resp.status_code >= 400:
            raise PrivyWalletError(
                f"Privy signing failed ({resp.status_code}): {resp.text[:300]}",
                502,
            )
        payload: dict[str, Any] = resp.json()
        signed = str((payload.get("data") or {}).get("signed_transaction") or "").strip()
        if not signed:
            raise PrivyWalletError("Privy response did not include a signed_transaction.", 502)
        return signed


async def broadcast_signed_solana_tx(signed_tx_b64: str) -> str:
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.post(
            settings.SOLANA_RPC_URL,
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "sendTransaction",
                "params": [
                    signed_tx_b64,
                    {"encoding": "base64", "preflightCommitment": "confirmed"},
                ],
            },
        )
    if resp.status_code >= 400:
        raise PrivyWalletError(f"Solana RPC broadcast failed ({resp.status_code}).", 502)
    body = resp.json()
    if "error" in body:
        raise PrivyWalletError(f"Solana RPC rejected transaction: {body['error']}", 400)
    signature = str(body.get("result") or "").strip()
    if not signature:
        raise PrivyWalletError("Solana RPC returned an empty transaction signature.", 502)
    return signature
