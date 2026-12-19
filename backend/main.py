import subprocess
import sys
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import uvicorn
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from loguru import logger
from sqlalchemy import text
from core.config import settings
from app import models
from app.routers import (
    webhook,
    auth,
    payments,
    payroll,
    dashboard,
    rates,
    whatsapp,
    whatsapp_accounts,
    admin,
    admin_auth,
    sites,
    site_collections,
    settings as settings_router,
    privy_multisig,
)
from app.services.admin_auth import bootstrap_admin_from_env
from core.request_context import reset_request_id, set_request_id
from core.session import AsyncSessionLocal, engine


def run_migrations() -> None:
    logger.info("Checking for pending Alembic migrations...")
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "heads"],
        capture_output=True,
        text=True,
        cwd=Path(__file__).resolve().parent,
    )
    output = "\n".join(
        part.strip() for part in (result.stdout, result.stderr) if part.strip()
    )
    if result.returncode != 0:
        logger.error("Alembic migration failed:\n{}", output)
        raise RuntimeError("Database migration failed on startup")
    if output:
        logger.info("Alembic output:\n{}", output)


async def _ensure_postgres_schema() -> None:
    """Idempotently ensure schema additions and seed admin exist on Postgres startup."""
    if (
        engine.dialect.name != "postgresql"
        or "unittest" in sys.modules
        or "pytest" in sys.modules
    ):
        return
    async with engine.begin() as conn:
        await conn.execute(text("SELECT pg_advisory_xact_lock(73290411)"))
        await conn.execute(
            text('ALTER TABLE "user" DROP COLUMN IF EXISTS is_admin')
        )
        await conn.execute(
            text('ALTER TABLE "user" ADD COLUMN IF NOT EXISTS email VARCHAR(255)')
        )
        await conn.execute(
            text('CREATE UNIQUE INDEX IF NOT EXISTS ix_user_email ON "user" (email)')
        )
        await conn.execute(
            text('ALTER TABLE "user" ADD COLUMN IF NOT EXISTS is_suspended BOOLEAN NOT NULL DEFAULT FALSE')
        )
        await conn.execute(
            text('ALTER TABLE "user" ADD COLUMN IF NOT EXISTS suspended_reason VARCHAR')
        )
        await conn.execute(
            text('ALTER TABLE "user" ADD COLUMN IF NOT EXISTS default_settlement_target VARCHAR')
        )
        await conn.execute(
            text("ALTER TABLE payment_intents ADD COLUMN IF NOT EXISTS paid_via VARCHAR")
        )
        await conn.execute(
            text("ALTER TABLE payroll_groups ADD COLUMN IF NOT EXISTS payout_signatures_json TEXT")
        )
        await conn.execute(
            text("ALTER TABLE whatsapp_messages ADD COLUMN IF NOT EXISTS reply_text TEXT")
        )
        await conn.execute(
            text("ALTER TABLE whatsapp_messages ADD COLUMN IF NOT EXISTS replied_at TIMESTAMPTZ")
        )
        await conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS whatsapp_setup_tokens ("
                "token VARCHAR(64) PRIMARY KEY, "
                "phone_e164 VARCHAR NOT NULL, "
                "expires_at TIMESTAMPTZ NOT NULL, "
                "used_at TIMESTAMPTZ)"
            )
        )
        await conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_whatsapp_setup_tokens_phone_e164 "
                "ON whatsapp_setup_tokens (phone_e164)"
            )
        )
        await conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS whatsapp_auth_challenges ("
                "token VARCHAR(64) PRIMARY KEY, "
                "code VARCHAR(12) NOT NULL UNIQUE, "
                "phone_e164 VARCHAR, "
                'user_id UUID REFERENCES "user"(id), '
                "expires_at TIMESTAMPTZ NOT NULL, "
                "verified_at TIMESTAMPTZ, "
                "consumed_at TIMESTAMPTZ)"
            )
        )
        await conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_whatsapp_auth_challenges_phone_e164 "
                "ON whatsapp_auth_challenges (phone_e164)"
            )
        )
        await conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_whatsapp_auth_challenges_user_id "
                "ON whatsapp_auth_challenges (user_id)"
            )
        )
        await conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS privy_exec_wallets ("
                "id UUID PRIMARY KEY, "
                'user_id UUID NOT NULL UNIQUE REFERENCES "user"(id), '
                "privy_wallet_id VARCHAR(128) NOT NULL UNIQUE, "
                "solana_address VARCHAR(64) NOT NULL UNIQUE, "
                "created_at TIMESTAMP NOT NULL, "
                "updated_at TIMESTAMP NOT NULL)"
            )
        )
        await conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS whatsapp_decision_records ("
                "id UUID PRIMARY KEY, "
                "payment_intent_id UUID NOT NULL REFERENCES payment_intents(id), "
                "message_sha256 VARCHAR(64) NOT NULL, "
                "message_text TEXT, "
                "parser_source VARCHAR(32) NOT NULL, "
                "parser_model VARCHAR(120), "
                "parsed_json TEXT NOT NULL, "
                "rate_ngn_per_token VARCHAR, "
                "signature VARCHAR(128) NOT NULL, "
                "signing_key_id VARCHAR(64) NOT NULL, "
                "canonical_json TEXT NOT NULL, "
                "created_at TIMESTAMPTZ NOT NULL)"
            )
        )
        await conn.execute(
            text(
                "CREATE UNIQUE INDEX IF NOT EXISTS ix_whatsapp_decision_records_payment_intent_id "
                "ON whatsapp_decision_records (payment_intent_id)"
            )
        )
        for idx_col in ("message_sha256", "signing_key_id"):
            await conn.execute(
                text(
                    f"CREATE INDEX IF NOT EXISTS ix_whatsapp_decision_records_{idx_col} "
                    f"ON whatsapp_decision_records ({idx_col})"
                )
            )
        await conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS payment_trace_events ("
                "id UUID PRIMARY KEY, "
                "payment_intent_id UUID REFERENCES payment_intents(id), "
                "fiat_payment_id UUID REFERENCES fiat_payments(id), "
                "paj_order_id UUID REFERENCES paj_offramp_orders(id), "
                "payroll_group_id UUID REFERENCES payroll_groups(id), "
                "source VARCHAR NOT NULL, "
                "event_type VARCHAR NOT NULL, "
                "status VARCHAR NOT NULL DEFAULT 'info', "
                "summary VARCHAR NOT NULL, "
                "details_json TEXT, "
                "actor_address VARCHAR, "
                "created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL)"
            )
        )
        for col_ddl in (
            "ALTER TABLE site_collections ADD COLUMN IF NOT EXISTS fee_bearer VARCHAR(16) NOT NULL DEFAULT 'customer'",
            "ALTER TABLE site_collections ADD COLUMN IF NOT EXISTS historical_teller_enabled BOOLEAN NOT NULL DEFAULT FALSE",
            'ALTER TABLE site_collection_submissions ADD COLUMN IF NOT EXISTS user_id UUID REFERENCES "user"(id)',
            "ALTER TABLE site_collection_submissions ADD COLUMN IF NOT EXISTS payer_name VARCHAR(120)",
            "ALTER TABLE site_collection_submissions ADD COLUMN IF NOT EXISTS payer_email VARCHAR(255)",
            "ALTER TABLE site_collection_submissions ADD COLUMN IF NOT EXISTS payer_phone_e164 VARCHAR(32)",
            "ALTER TABLE site_collection_submissions ADD COLUMN IF NOT EXISTS source VARCHAR(24) NOT NULL DEFAULT 'web'",
            "ALTER TABLE site_collection_submissions ADD COLUMN IF NOT EXISTS fee_bearer VARCHAR(16)",
            "ALTER TABLE whatsapp_sessions ADD COLUMN IF NOT EXISTS context_json TEXT",
            "ALTER TABLE \"user\" ADD COLUMN IF NOT EXISTS payout_mode VARCHAR(16) NOT NULL DEFAULT 'immediate'",
            "ALTER TABLE \"user\" ADD COLUMN IF NOT EXISTS notification_channel VARCHAR(16) NOT NULL DEFAULT 'whatsapp'",
            'ALTER TABLE "user" ADD COLUMN IF NOT EXISTS payout_schedule VARCHAR(16)',
            'ALTER TABLE "user" ADD COLUMN IF NOT EXISTS payout_min_ngn INTEGER NOT NULL DEFAULT 0',
            'ALTER TABLE "user" ADD COLUMN IF NOT EXISTS last_scheduled_payout_at TIMESTAMP WITHOUT TIME ZONE',
            "ALTER TABLE \"user\" ADD COLUMN IF NOT EXISTS fossapay_setup_status VARCHAR(32) NOT NULL DEFAULT 'not_configured'",
            'ALTER TABLE "user" ADD COLUMN IF NOT EXISTS fossapay_customer_id VARCHAR(64)',
            'ALTER TABLE "user" ADD COLUMN IF NOT EXISTS fossapay_wallet_id VARCHAR(64)',
            'ALTER TABLE "user" ADD COLUMN IF NOT EXISTS fossapay_split_code VARCHAR(32)',
            'ALTER TABLE "user" ADD COLUMN IF NOT EXISTS fossapay_wallet_reference VARCHAR(100)',
            'ALTER TABLE "user" ADD COLUMN IF NOT EXISTS fossapay_bank_name VARCHAR(120)',
            'ALTER TABLE "user" ADD COLUMN IF NOT EXISTS fossapay_bank_code VARCHAR(20)',
            'ALTER TABLE "user" ADD COLUMN IF NOT EXISTS fossapay_account_number VARCHAR(32)',
            'ALTER TABLE "user" ADD COLUMN IF NOT EXISTS fossapay_consent_at TIMESTAMP WITHOUT TIME ZONE',
            "ALTER TABLE fiat_payments ADD COLUMN IF NOT EXISTS source_wallet_id VARCHAR(64)",
            "ALTER TABLE payment_intents ADD COLUMN IF NOT EXISTS settled_by_payout_id UUID REFERENCES fiat_payments(id)",
            "ALTER TABLE payment_trace_events ADD COLUMN IF NOT EXISTS bank_account_id UUID",
            "ALTER TABLE payment_trace_events ADD COLUMN IF NOT EXISTS refund_id UUID",
            "ALTER TABLE payment_trace_events ADD COLUMN IF NOT EXISTS site_id UUID",
            "ALTER TABLE payment_trace_events ADD COLUMN IF NOT EXISTS actor_type VARCHAR",
            "ALTER TABLE payment_trace_events ADD COLUMN IF NOT EXISTS actor_id VARCHAR",
            "ALTER TABLE payment_trace_events ADD COLUMN IF NOT EXISTS request_id VARCHAR",
            "ALTER TABLE refunds ALTER COLUMN requested_by_admin_id DROP NOT NULL",
            'ALTER TABLE refunds ADD COLUMN IF NOT EXISTS requested_by_user_id UUID REFERENCES "user"(id)',
            "ALTER TABLE refunds ADD COLUMN IF NOT EXISTS site_id UUID REFERENCES sites(id)",
            "ALTER TABLE refunds ADD COLUMN IF NOT EXISTS collection_submission_id UUID REFERENCES site_collection_submissions(id)",
        ):
            await conn.execute(text(col_ddl))
        for idx_col in (
            "payment_intent_id",
            "fiat_payment_id",
            "paj_order_id",
            "payroll_group_id",
            "bank_account_id",
            "refund_id",
            "site_id",
            "source",
            "event_type",
            "status",
            "actor_address",
            "actor_type",
            "actor_id",
            "request_id",
            "created_at",
        ):
            await conn.execute(
                text(
                    f"CREATE INDEX IF NOT EXISTS ix_payment_trace_events_{idx_col} "
                    f"ON payment_trace_events ({idx_col})"
                )
            )
        await conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS site_subscriptions ("
                "id UUID PRIMARY KEY, "
                "site_id UUID NOT NULL REFERENCES sites(id), "
                'user_id UUID REFERENCES "user"(id), '
                "phone_e164 VARCHAR(32), "
                "email VARCHAR(255), "
                "channel VARCHAR(16) NOT NULL DEFAULT 'whatsapp', "
                "is_active BOOLEAN NOT NULL DEFAULT TRUE, "
                "created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, "
                "updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, "
                "CONSTRAINT uq_site_subscriptions_site_user UNIQUE (site_id, user_id), "
                "CONSTRAINT uq_site_subscriptions_site_phone UNIQUE (site_id, phone_e164), "
                "CONSTRAINT uq_site_subscriptions_site_email UNIQUE (site_id, email))"
            )
        )
        await conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS admin_broadcasts ("
                "id UUID PRIMARY KEY, "
                "admin_user_id UUID NOT NULL REFERENCES admin_users(id), "
                "admin_email VARCHAR(255), "
                "audience_type VARCHAR(32) NOT NULL, "
                "channel_mode VARCHAR(24) NOT NULL DEFAULT 'user_preference', "
                "subject VARCHAR(160), "
                "body TEXT NOT NULL, "
                "target_user_ids_json TEXT, "
                "target_site_id UUID REFERENCES sites(id), "
                "total_recipients INTEGER NOT NULL DEFAULT 0, "
                "whatsapp_sent INTEGER NOT NULL DEFAULT 0, "
                "email_sent INTEGER NOT NULL DEFAULT 0, "
                "failed_count INTEGER NOT NULL DEFAULT 0, "
                "status VARCHAR(24) NOT NULL DEFAULT 'sent', "
                "created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL)"
            )
        )


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting Veil API...")
    run_migrations()
    await _ensure_postgres_schema()
    async with AsyncSessionLocal() as db:
        await bootstrap_admin_from_env(db)
    yield
    logger.info("Shutting down Veil API...")
    await engine.dispose()

app = FastAPI(
    title="Veil API",
    description="""Seamless payment and automated payroll solution for SMEs and corporate clients.
    Veil transforms everyday mobile devices into complete payment terminals (Invoicing & Tap-to-Pay)
    and replaces exposed corporate ledgers with confidential, cross-border-ready payroll — all settled
    instantly in local fiat.""",
    lifespan=lifespan,
)


@app.exception_handler(Exception)
async def handle_unexpected_error(request: Request, exc: Exception):
    if request.url.path == "/v1/whatsapp/webhook":
        logger.exception("Unhandled WhatsApp webhook error", exc_info=exc)
        return Response(
            content='{"status":"ok"}',
            status_code=200,
            media_type="application/json",
        )
    logger.exception("Unhandled API error", exc_info=exc)
    return Response(content='{"detail":"Internal server error"}', status_code=500, media_type="application/json")

@app.middleware("http")
async def attach_request_id(request: Request, call_next):
    req_id = (request.headers.get("x-request-id") or "").strip()[:64] or uuid4().hex
    token = set_request_id(req_id)
    try:
        response = await call_next(request)
        response.headers["X-Request-ID"] = req_id
        return response
    finally:
        reset_request_id(token)


app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins_list,
    allow_origin_regex=r"https://veil-sol.*\.vercel\.app",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(webhook.router, prefix="/v1")
app.include_router(auth.router, prefix="/v1")
app.include_router(payments.router, prefix="/v1")
app.include_router(payroll.router, prefix="/v1")
app.include_router(dashboard.router, prefix="/v1")
app.include_router(rates.router, prefix="/v1")
app.include_router(whatsapp.router, prefix="/v1")
app.include_router(whatsapp_accounts.router, prefix="/v1")
app.include_router(admin_auth.router, prefix="/v1")
app.include_router(admin.router, prefix="/v1")
app.include_router(sites.router, prefix="/v1")
app.include_router(site_collections.router, prefix="/v1")
app.include_router(settings_router.router, prefix="/v1")
app.include_router(privy_multisig.router, prefix="/v1")

@app.get("/")
async def root():
    """Root Endpoint"""
    logger.info("Reading root...")
    return {
        "message": "Veil API running...",
        "status": "healthy"
    }

if __name__ == "__main__":
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=settings.PORT,
    )
