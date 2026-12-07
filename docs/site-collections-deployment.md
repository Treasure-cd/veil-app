# Site Collections, Teller Review, Receipts, & WhatsApp Checkout Deployment

This guide covers deployment and operations specifically for the **Site Collections** feature (customizable receipts, delegated site admins, fee-bearer controls, WhatsApp collection checkout, historical teller review with private Cloudinary storage, and Excel reporting).

## Environment Variables (Introduced for This Feature Only)

Set these variables in `backend/.env` (or secret manager) when enabling historical teller uploads and OCR:

- `CLOUDINARY_CLOUD_NAME`: Cloudinary cloud name (required if historical teller uploads are used).
- `CLOUDINARY_API_KEY`: Cloudinary API key (kept server-side only).
- `CLOUDINARY_API_SECRET`: Cloudinary API secret used for signed `authenticated` uploads, server-proxied reads, and deletion sweeps.
- `CLOUDINARY_UPLOAD_FOLDER`: Folder prefix for private teller assets (default: `veil/historical-tellers`).
- `TELLER_MAX_UPLOAD_BYTES`: Hard byte cap enforced server-side on actual uploaded bytes (default: `2097152` = 2 MB).
- `TELLER_RETENTION_DAYS`: Minimum days to retain terminal reviewed assets (`verified`, `receipt_issued`, `rejected`) before cleanup eligibility (default: `1`).
- `TELLER_OCR_ENABLED`: Enables self-hosted OCR screening (`true` by default; `false` routes directly to `pending_review`).
- `TELLER_TESSERACT_CMD`: Optional explicit path to local `tesseract` binary when not on `PATH`.

> Existing WhatsApp, FossaPay, database, and Admin Portal variables remain unchanged; reuse your configured Meta WhatsApp webhook (`/v1/whatsapp/webhook`) and FossaPay webhook (`/v1/webhook/fossapay`).

## Database Migrations

From `backend/`:

```sh
uv run alembic upgrade heads
```

This applies `p9b2c3d4e5f6_site_collections_teller_receipts_rbac.py` (adding `fee_bearer`, `historical_teller_enabled`, `site_memberships`, `site_receipt_templates`, `historical_teller_submissions`, `site_collection_receipts`, `site_audit_events`, and `whatsapp_sessions.context_json`).

## Local Docker Compose Stack (API + OCR/Cleanup Worker + Persistent Postgres)

The root `docker-compose.yml` provisions:

- `postgres`: PostgreSQL 16 with persistent named volume `veil_pgdata`.
- `api`: FastAPI service (`backend/Dockerfile` with `tesseract-ocr` and `poppler-utils`).
- `worker`: Asynchronous OCR & weekly retention cleanup worker (`python -m app.workers.teller_worker`). No teller files are stored in persistent or public local volumes; PDF rendering uses short-lived ephemeral `TemporaryDirectory` cleaned immediately on completion.

Start the stack locally:

```sh
docker compose up --build
```

Run a one-off OCR + cleanup pass manually:

```sh
docker compose exec worker uv run --no-sync python -m app.workers.teller_worker --once
```

Run only the retention deletion sweep (weekly cron equivalent):

```sh
docker compose exec worker uv run --no-sync python -m app.workers.teller_worker --cleanup-only
```

## Safe Test Mode & Operational Checks

- **Safe testing**: Keep `FOSSAPAY_BASE_URL` on sandbox/test keys, keep `CLOUDINARY_*` credentials out of client bundles/docs, and run backend tests against SQLite in-memory (`unittest`) where no real external payouts or transfers occur.
- **Health checks**:
  - Verify `GET /docs` responds cleanly on the API service.
  - Confirm pending OCR count (`ocr_status = 'pending'`) drains when the worker is running.
  - Note: reviewed assets retained for `TELLER_RETENTION_DAYS` are deleted on the worker's next weekly run (`--cleanup-interval-hours 168`). Items in `submitted`, `processing`, `pending_review`, or `resubmission_required` (and parents with active child appeals) are never deleted.

## Rollback

1. Stop `worker` or disable historical uploads per-collection (`historical_teller_enabled=false`) without affecting normal online checkout or existing confirmed receipts.
2. To revert the schema migration if no production collection teller/receipt data must be kept:

```sh
cd backend && uv run alembic downgrade o8a1b2c3d4e5
```
