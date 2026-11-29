# Escrow implementation

This is the implementation companion to [solana-payroll-escrow.md](./solana-payroll-escrow.md).
Escrow is an **opt-in, self-contained feature**. Existing payments, private
settlement, payroll, WhatsApp, and Fiat flows are unchanged and do not use the
escrow program.

## What was added

| Layer | Location |
| --- | --- |
| Anchor program | `programs/veil_escrow` |
| Program tests (LiteSVM) | `programs/veil_escrow/tests/test_escrow.rs` |
| Backend models | `backend/app/models/escrow.py` |
| Backend API | `backend/app/routers/escrow.py` |
| On-chain reader / RPC helpers | `backend/app/services/solana_escrow.py` |
| Backend tests | `backend/tests/test_escrow.py` |
| Migration | `backend/alembic/versions/k6a8b0c2d4e6_add_escrow_agreements.py` |
| Frontend client | `frontend/src/lib/escrow.ts` |
| Frontend service | `frontend/src/services/escrow.ts` |
| Frontend workspace | `frontend/src/pages/Escrow.tsx` (`/escrow`) |
| Navigation | Sidebar and mobile bottom navigation item |

The only edits to existing files are additive registration: one router include
in `backend/main.py`, one model import, one route, and one navigation item.

## Program model

### Accounts

**Config** (`seeds = ["config"]`)

- Admin (upgrade authority at first initialization)
- Up to 4 allowed mints
- `paused` flag (blocks new escrows only; never blocks release or refund)
- Bump

**Escrow** (`seeds = ["escrow", depositor, escrow_id_le_bytes]`)

- Depositor, mint, escrow ID
- Total amount, released amount, recipient count
- Up to 16 committed recipients (`wallet`, `amount`)
- Released bitmap (one bit per recipient)
- `release_at`, lifecycle timestamps
- Terminal/current state
- 32-byte agreement hash binding the on-chain record to the off-chain agreement

**Vault** (`seeds = ["vault", escrow]`)

- Classic SPL token account
- Mint = escrow mint
- Authority = escrow PDA

The escrow PDA, not the user wallet, controls the vault after funding.

### Lifecycle

```text
Draft (off-chain)
  └─ initialize_escrow ──▶ Initialized
       └─ fund_escrow ────▶ Funded (exact total)
            └─ lock_escrow ▶ Locked
                 ├─ release_escrow (batches of ≤4) ─▶ Locked … ─▶ Released
                 └─ refund_escrow (before release_at) ─────────▶ Refunded

Initialized ─ cancel_escrow ─▶ Cancelled
```

### Instructions

| Instruction | Signer | Rules |
| --- | --- | --- |
| `initialize_config` | Upgrade authority | One-time mint allowlist setup |
| `update_config` | Admin | Update allowlist / pause new escrows |
| `initialize_escrow` | Depositor | 1–16 unique recipients, positive amounts, exact total, future release time, allowed mint |
| `fund_escrow` | Depositor | Only `Initialized`; transfers the exact total into the vault |
| `lock_escrow` | Depositor | Only `Funded`; verifies vault holds the exact total |
| `release_escrow` | Anyone | Only `Locked` and `now >= release_at`; pays committed wallets/amounts only; batched and replay-safe |
| `cancel_escrow` | Depositor | Only `Initialized` |
| `refund_escrow` | Depositor | `Funded` at any time, or `Locked` before `release_at`; no payout may have happened |

### Why release is batched

A Solana transaction is limited to 1232 bytes. A payroll-sized recipient list
cannot fit in one transaction once destination token accounts are included.
`release_escrow` accepts up to four recipient indexes and destination token
accounts per call. Every index is checked against the committed list and marked
in the on-chain `released_bitmap`, so a recipient can never be paid twice. The
escrow stays `Locked` until the full total has been paid, then becomes
`Released`.

### Events

`ConfigInitialized`, `ConfigUpdated`, `EscrowInitialized`, `EscrowFunded`,
`EscrowLocked`, `RecipientReleased`, `EscrowReleased`, `EscrowCancelled`,
`EscrowRefunded`. Events are available for indexing without changing the
database into a source of truth.

## Backend API

All routes require the normal Veil JWT (`Authorization: Bearer …`) and are
owner-scoped.

| Method | Route | Purpose |
| --- | --- | --- |
| `POST` | `/v1/escrow/agreements` | Create a draft and derive the escrow/vault PDAs |
| `GET` | `/v1/escrow/agreements` | List the caller's agreements |
| `GET` | `/v1/escrow/agreements/{id}` | Agreement detail |
| `POST` | `/v1/escrow/agreements/{id}/confirm-initialized` | Verify the init transaction and on-chain commitments |
| `POST` | `/v1/escrow/agreements/{id}/confirm-funded` | Verify the vault holds the exact total |
| `POST` | `/v1/escrow/agreements/{id}/confirm-locked` | Verify `Locked` state |
| `POST` | `/v1/escrow/agreements/{id}/confirm-release` | Verify release batches and update progress |
| `POST` | `/v1/escrow/agreements/{id}/confirm-cancel` | Verify `Cancelled` state |
| `POST` | `/v1/escrow/agreements/{id}/confirm-refund` | Verify `Refunded` state and empty vault |
| `POST` | `/v1/escrow/agreements/{id}/sync` | Reconcile the database from chain |
| `POST` | `/v1/escrow/agreements/{id}/cancel-draft` | Cancel a draft before initialization |
| `GET` | `/v1/escrow/agreements/{id}/events` | Activity log |

The backend never authorizes a payout. It fetches the escrow account, parses
the fixed Anchor account layout, and compares the depositor, mint, total,
release time, recipient list, and agreement hash before marking any transaction
confirmed. The database is a mirror; the program is authoritative.

## Frontend

The `/escrow` workspace is intentionally independent of Payments and Payroll.
It supports:

1. Draft creation with token, amount, beneficiaries, and release time.
2. On-chain initialization.
3. Exact funding.
4. Term locking.
5. Batched permissionless release when the release time arrives.
6. Pre-release refunds and unfunded cancellation.
7. State sync, on-chain signatures, and activity history.

Amounts in the escrow UI are entered in token units (USDC/USDT), not NGN,
because the program stores fixed atomic token amounts. NGN estimates belong to
the existing payment and payroll experiences.

## Configuration

Backend (`.env`):

```bash
ESCROW_PROGRAM_ID=your-program-id
```

Frontend (`.env`):

```bash
VITE_ESCROW_PROGRAM_ID=your-program-id
```

When the program ID is missing, the backend returns `503` for on-chain actions
and the frontend shows a configuration notice. Draft creation remains
available off-chain.

## Local development

```bash
# Build and test the program (LiteSVM; no validator required)
anchor build
cargo test -p veil_escrow

# Backend tests
cd backend
uv run python -m unittest tests.test_escrow

# Frontend typecheck/build
cd frontend
pnpm build
```

The LiteSVM tests cover the full lifecycle, exact payout amounts, replay
protection, partial batches, wrong destination owners/mints, refund windows,
cancellation, mint allowlist enforcement, and invalid terms.

## Deployment

1. Deploy `veil_escrow` to the target cluster.
2. Call `initialize_config` once with the allowed mints (USDC, optionally USDT)
   using the upgrade authority.
3. Set `ESCROW_PROGRAM_ID` on the backend and `VITE_ESCROW_PROGRAM_ID` on the
   frontend.
4. Run the Alembic migration (`alembic upgrade head`, also run automatically by
   the API startup).
5. Verify the backend can read the program account before enabling the nav item
   in production.

Program IDs in `Anchor.toml` must be kept in sync with `declare_id!` and both
environment variables.

## Limits and deliberate v1 choices

- One mint per escrow; USDC and USDT are never mixed.
- At most 16 recipients per escrow.
- At most 4 recipients per release transaction.
- Token-2022 mints are rejected by the classic SPL token account types.
- No keeper is required: release is permissionless after `release_at` and can
  be submitted by the employer, a beneficiary, or any relayer.
- No off-chain data (phone numbers, bank accounts, messages, NGN values) is
  written on-chain.
- The first version does not implement Merkle commitments, per-beneficiary
  self-claims, multi-approval, or recurring escrows; the design document lists
  those as later phases.
