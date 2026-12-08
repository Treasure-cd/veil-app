# Site Collections, Teller Review, Master-Wallet Audit & Payouts Deployment Guide

This guide covers everything needed to deploy and operate **Site Collections** (customizable receipts, delegated site admins, fee-bearer controls, WhatsApp collection checkout, historical teller review with private Cloudinary storage, self-hosted OCR, and Excel reporting), **Collection vs Settlement Accounting / Master-Wallet Audit**, and **Opt-In User Wallet Procurement + Scheduled Batch Payouts**.

## System & Infrastructure Requirements

1. **Database**: PostgreSQL 16 (configured via `DATABASE_URL_DEV` / `DATABASE_URL`; Docker Compose provisions `postgres:16-alpine` with named volume `veil_pgdata`).
2. **Self-Hosted OCR & PDF Rendering Dependencies** (installed automatically inside [backend/Dockerfile](file:///home/peni/Projects/veil/backend/Dockerfile)):
   - `tesseract-ocr`: required for advisory text extraction on PNG/JPEG/WEBP tellers and scanned PDFs.
   - `poppler-utils` (`pdftoppm`): required to rasterize scanned PDF pages for Tesseract OCR.
   - Python packages managed via `backend/pyproject.toml` & `backend/uv.lock`: `pillow`, `pypdf`, `pytesseract`, `openpyxl`, `reportlab`, and `nh3`.
   - **Host behavior without `tesseract`**: if running the API/worker directly on a host without `tesseract-ocr` installed, image/scanned-PDF OCR safely records `ocr_status="unavailable"` and keeps every item in `pending_review` for human review (embedded PDF text extraction via `pypdf` still works). Never send teller documents to third-party OCR APIs.
3. **Cloudinary (Private Storage Only)**: Required if `historical_teller_enabled=true` is used on any collection. Tellers are uploaded with `type="authenticated"`, validated by magic bytes/content (`.png`, `.jpg`, `.webp`, `.pdf`, `<= 2 MB`), proxied only to authorized reviewers, and deleted after retention sweeps.
4. **FossaPay**: Required for virtual-account checkouts, Site wallets, User opt-in procured wallets (`create_customer`, `create_fiat_wallet`, `create_split`, `get_fiat_wallet`), Master Wallet balance checks (`get_master_ngn_wallet`), and immediate/scheduled payouts (`/api/v1/payouts` with optional `sourceWalletId`).
5. **Detached Admin Portal (`admin/`)**: Required for platform-level site reassignment, collection fee-bearer overrides, refunds, and Master-Wallet Audit (`Payroll & Fiat` -> `Master Wallet Audit & Settlement Ledger`).
6. **Meta WhatsApp Cloud API** (optional, reuses `/v1/whatsapp/webhook`): Required only if accepting WhatsApp collection checkouts and `balance` queries.

## Newly Added Environment Variables

Add these to `backend/.env` (see [backend/.env.example](file:///home/peni/Projects/veil/backend/.env.example)):

### Historical Teller Storage & Self-Hosted OCR (PR #18)

- `CLOUDINARY_CLOUD_NAME`: Cloudinary cloud name (required for historical teller uploads).
- `CLOUDINARY_API_KEY`: Cloudinary API key (server-side only; never expose to client bundles).
- `CLOUDINARY_API_SECRET`: Cloudinary API secret for signed `authenticated` uploads, private reads, and cleanup deletion sweeps.
- `CLOUDINARY_UPLOAD_FOLDER`: Cloudinary folder prefix for private teller assets (default: `veil/historical-tellers`).
- `TELLER_MAX_UPLOAD_BYTES`: Hard cap checked against actual uploaded bytes (default: `2097152` = 2 MB).
- `TELLER_RETENTION_DAYS`: Minimum days reviewed assets (`verified`, `receipt_issued`, `rejected`) are retained before cleanup eligibility (default: `1`).
- `TELLER_OCR_ENABLED`: Enables self-hosted OCR (`true` by default; `false` marks OCR `unavailable` and routes directly to `pending_review`).
- `TELLER_TESSERACT_CMD`: Explicit path to the `tesseract` binary when it is not on `PATH` (for example `/usr/bin/tesseract`).

### Detached Admin Portal & Master-Wallet Audit Prerequisites

- `ADMIN_JWT_SECRET`: Distinct secret (`>= 32` chars) for admin session JWTs.
- `ADMIN_ALLOWED_ORIGINS`: Comma-separated allowed origins for the standalone Admin Portal (for example `http://localhost:5174,https://admin.yourveil.xyz`).
- `ADMIN_SEED_WALLETS`: Optional comma-separated Solana admin wallet addresses seeded via `uv run python -m app.cli seed-wallets`.
- `ADMIN_BOOTSTRAP_EMAIL` / `ADMIN_BOOTSTRAP_PASSWORD`: Optional one-time initial `super_admin` credentials when `admin_users` is empty.
- `ADMIN_REFUND_DUAL_APPROVAL_THRESHOLD_NGN`: Refunds above this NGN threshold require dual-admin approval (default: `10000`).

> No new `.env` variables were added for Master-Wallet Audit, Opt-In User Wallet Procurement, or Scheduled Batch Payouts (`PR #19`) — those reuse `FOSSAPAY_BASE_URL`, `FOSSAPAY_API_KEY`, `FOSSAPAY_SECRET`, and `FOSSAPAY_WEBHOOK_SECRET`.

### Existing Integration Variables Reused

- `DATABASE_URL_DEV` / `DATABASE_URL`, `JWT_SECRET`, `ALLOWED_ORIGINS`, `FRONTEND_URL`
- `FOSSAPAY_BASE_URL`, `FOSSAPAY_API_KEY`, `FOSSAPAY_SECRET`, `FOSSAPAY_WEBHOOK_SECRET`
- `WHATSAPP_VERIFY_TOKEN`, `WHATSAPP_APP_SECRET`, `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_BUSINESS_PHONE_NUMBER`

## Note on OCR Design (`../fin-eng-basics` Evaluation)

Evaluation of the sibling `../fin-eng-basics` notebooks (`receipt_field_extraction.ipynb`, `ocr_fundamentals.ipynb`, `easyocr.ipynb`) showed that retail POS line-item heuristics (`qty`, `description`, `rebate` tables) do not generalize to Nigerian bank tellers or e-receipts. Only grayscale/autocontrast normalization and `pytesseract.image_to_data` line reconstruction were retained in [teller_ocr.py](file:///home/peni/Projects/veil/backend/app/services/teller_ocr.py), paired with NGN amount, date, Nigerian bank keyword, and teller/NIBSS/session reference patterns. OCR output is strictly advisory and never approves payments or issues receipts automatically.

## Database Migrations

From `backend/`:

```sh
uv run alembic upgrade heads
```

Key migrations in this stack:

- `p9b2c3d4e5f6_site_collections_teller_receipts_rbac.py`: adds `fee_bearer`, `historical_teller_enabled`, `site_memberships`, `site_receipt_templates`, `historical_teller_submissions`, `site_collection_receipts`, `site_audit_events`, and `whatsapp_sessions.context_json`.
- `q0c3d4e5f6a7_user_fossa_wallet_and_payout_schedule.py`: adds `user.payout_mode`, `user.payout_schedule`, `user.payout_min_ngn`, `user.last_scheduled_payout_at`, opt-in `user.fossapay_*` procurement columns, `fiat_payments.source_wallet_id`, and `payment_intents.settled_by_payout_id`.

## Local Docker Compose Stack (API + Background Worker + Persistent Postgres)

The root [docker-compose.yml](file:///home/peni/Projects/veil/docker-compose.yml) provisions:

- `postgres`: PostgreSQL 16 with persistent named volume `veil_pgdata`.
- `api`: FastAPI service ([backend/Dockerfile](file:///home/peni/Projects/veil/backend/Dockerfile) with `tesseract-ocr` and `poppler-utils`).
- `worker`: Asynchronous OCR, weekly retention cleanup, and scheduled merchant batch payout worker (`python -m app.workers.teller_worker`). No teller files are stored in persistent or public local volumes; PDF rendering uses short-lived ephemeral `TemporaryDirectory` cleaned immediately on completion.

Start the stack locally:

```sh
docker compose up --build
```

Manual worker commands:

```sh
# Run one pass of OCR + cleanup + scheduled payout sweep
docker compose exec worker uv run --no-sync python -m app.workers.teller_worker --once

# Run only the retention deletion sweep (weekly cron equivalent)
docker compose exec worker uv run --no-sync python -m app.workers.teller_worker --cleanup-only

# Run only scheduled merchant batch payouts (for daily/weekly scheduled payout users)
docker compose exec worker uv run --no-sync python -m app.workers.teller_worker --payout-only
```

## Safe Test Mode & Operational Checks

- **Safe testing**: Keep `FOSSAPAY_BASE_URL` on sandbox/test keys, keep `CLOUDINARY_*` credentials out of client bundles/docs, and run backend tests against SQLite in-memory (`unittest`) where no real external payouts or transfers occur.
- **Health checks**:
  - Verify `GET /docs` responds cleanly on the API service.
  - Confirm pending OCR count (`ocr_status = 'pending'`) drains when the worker is running.
  - Note: reviewed assets retained for `TELLER_RETENTION_DAYS` are deleted on the worker's next weekly run (`--cleanup-interval-hours 168`). Items in `submitted`, `processing`, `pending_review`, or `resubmission_required` (and parents with active child appeals) are never deleted.

## Rollback

1. Stop `worker` or disable historical uploads per-collection (`historical_teller_enabled=false`) without affecting normal online checkout or existing confirmed receipts.
2. To revert the schema migrations if no production collection teller/receipt/payout data must be kept:

```sh
cd backend && uv run alembic downgrade o8a1b2c3d4e5
```
