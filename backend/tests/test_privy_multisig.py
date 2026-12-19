import base64

import pytest
from solders.hash import Hash
from solders.instruction import AccountMeta, Instruction
from solders.keypair import Keypair
from solders.message import MessageV0
from solders.pubkey import Pubkey
from solders.signature import Signature
from solders.system_program import ID as SYSTEM_PROGRAM_ID
from solders.transaction import VersionedTransaction

from app.services.privy_wallets import (
    PrivyWalletError,
    is_privy_multisig_enabled,
    validate_multisig_transaction,
)
from core.config import settings

TREASURY_PROGRAM_ID = "5wDjby7EyZEeRrEPa8NcNyCiqBuKUcWagAwdvGhNk9j7"


def _build_unsigned_v0_b64(payer: Pubkey, instructions: list[Instruction]) -> str:
    msg = MessageV0.try_compile(
        payer=payer,
        instructions=instructions,
        address_lookup_table_accounts=[],
        recent_blockhash=Hash.default(),
    )
    tx = VersionedTransaction.populate(msg, [Signature.default()])
    return base64.b64encode(bytes(tx)).decode("ascii")


def test_privy_feature_flag_unpluggable(monkeypatch):
    monkeypatch.setattr(settings, "PRIVY_APP_ID", None)
    monkeypatch.setattr(settings, "PRIVY_APP_SECRET", None)
    monkeypatch.setattr(settings, "VEIL_TREASURY_PROGRAM_ID", None)
    assert is_privy_multisig_enabled() is False

    monkeypatch.setattr(settings, "PRIVY_APP_ID", "app-123")
    monkeypatch.setattr(settings, "PRIVY_APP_SECRET", "sec-456")
    monkeypatch.setattr(settings, "VEIL_TREASURY_PROGRAM_ID", TREASURY_PROGRAM_ID)
    assert is_privy_multisig_enabled() is True


def test_validate_multisig_transaction_accepts_valid_treasury_ix():
    exec_wallet = Keypair().pubkey()
    treasury_pda = Keypair().pubkey()
    ix = Instruction(
        program_id=Pubkey.from_string(TREASURY_PROGRAM_ID),
        accounts=[
            AccountMeta(pubkey=exec_wallet, is_signer=True, is_writable=False),
            AccountMeta(pubkey=treasury_pda, is_signer=False, is_writable=True),
        ],
        data=b"\x01\x02\x03\x04\x05\x06\x07\x08",
    )
    tx_b64 = _build_unsigned_v0_b64(exec_wallet, [ix])
    parsed = validate_multisig_transaction(tx_b64, str(exec_wallet), TREASURY_PROGRAM_ID)
    assert str(parsed.message.account_keys[0]) == str(exec_wallet)


def test_validate_multisig_transaction_rejects_wrong_signer():
    exec_wallet = Keypair().pubkey()
    other_wallet = Keypair().pubkey()
    ix = Instruction(
        program_id=Pubkey.from_string(TREASURY_PROGRAM_ID),
        accounts=[AccountMeta(pubkey=other_wallet, is_signer=True, is_writable=False)],
        data=b"\x01" * 8,
    )
    tx_b64 = _build_unsigned_v0_b64(other_wallet, [ix])
    with pytest.raises(PrivyWalletError) as exc_info:
        validate_multisig_transaction(tx_b64, str(exec_wallet), TREASURY_PROGRAM_ID)
    assert exc_info.value.status_code == 403


def test_validate_multisig_transaction_rejects_unauthorized_program():
    exec_wallet = Keypair().pubkey()
    attacker = Keypair().pubkey()
    # Attempt to sneak a raw SystemProgram transfer past the Privy multisig signer
    rogue_ix = Instruction(
        program_id=SYSTEM_PROGRAM_ID,
        accounts=[
            AccountMeta(pubkey=exec_wallet, is_signer=True, is_writable=True),
            AccountMeta(pubkey=attacker, is_signer=False, is_writable=True),
        ],
        data=b"\x02\x00\x00\x00" + (1_000_000).to_bytes(8, "little"),
    )
    tx_b64 = _build_unsigned_v0_b64(exec_wallet, [rogue_ix])
    with pytest.raises(PrivyWalletError) as exc_info:
        validate_multisig_transaction(tx_b64, str(exec_wallet), TREASURY_PROGRAM_ID)
    assert exc_info.value.status_code == 403
    assert "Unauthorized program" in str(exc_info.value)


def test_validate_multisig_transaction_rejects_invalid_base64():
    exec_wallet = Keypair().pubkey()
    with pytest.raises(PrivyWalletError) as exc_info:
        validate_multisig_transaction("not-valid-base64!!!", str(exec_wallet), TREASURY_PROGRAM_ID)
    assert exc_info.value.status_code == 400


def test_privy_endpoints_degrade_cleanly_without_privy_config(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.models.user import User
    from app.routers.dependencies import get_current_user
    from app.routers.privy_multisig import router as privy_router
    from core.session import get_session

    monkeypatch.setattr(settings, "PRIVY_APP_ID", None)
    monkeypatch.setattr(settings, "PRIVY_APP_SECRET", None)
    monkeypatch.setattr(settings, "VEIL_TREASURY_PROGRAM_ID", None)

    app = FastAPI()
    app.include_router(privy_router, prefix="/v1")
    app.dependency_overrides[get_current_user] = lambda: User(address="whatsapp:+2348012345678")
    app.dependency_overrides[get_session] = lambda: None

    client = TestClient(app)

    status_res = client.get("/v1/multisig/privy/status")
    assert status_res.status_code == 200
    assert status_res.json()["enabled"] is False
    assert status_res.json()["treasuryProgramId"] is None

    assert client.get("/v1/multisig/privy/wallet").status_code == 503
    assert client.post("/v1/multisig/privy/wallet").status_code == 503
    assert (
        client.post(
            "/v1/multisig/privy/sign-and-send",
            json={"transactionBase64": "A" * 64},
        ).status_code
        == 503
    )
