"""Background worker for asynchronous teller OCR screening and weekly Cloudinary retention cleanup.

Uses short-lived in-memory / ephemeral temporary files only; teller files are stored
privately in Cloudinary and deleted 1 day after terminal review on the weekly sweep.
"""

import argparse
import asyncio
from datetime import datetime, timedelta

from loguru import logger
from sqlmodel import select

from app.models.site import utc_now
from app.models.site_collection import HistoricalTellerSubmission
from app.services.historical_tellers import run_ocr_for_submission, run_teller_retention_cleanup
from app.services.settlement_accounting import run_scheduled_payout_sweep
from core.session import AsyncSessionLocal, engine


async def process_pending_ocr_batch(*, limit: int = 10) -> int:
    """Process any historical teller submissions still awaiting advisory OCR."""
    processed = 0
    async with AsyncSessionLocal() as db:
        pending_ids = list(
            (
                await db.execute(
                    select(HistoricalTellerSubmission.id)
                    .where(HistoricalTellerSubmission.ocr_status == "pending")
                    .order_by(HistoricalTellerSubmission.created_at.asc())
                    .limit(limit)
                )
            ).scalars().all()
        )
    for sub_id in pending_ids:
        async with AsyncSessionLocal() as db:
            await run_ocr_for_submission(db, sub_id)
            processed += 1
    return processed


async def run_cleanup_pass() -> dict[str, int]:
    """Run one retention cleanup sweep against eligible reviewed teller uploads."""
    async with AsyncSessionLocal() as db:
        summary = await run_teller_retention_cleanup(db)
    logger.info("Teller retention cleanup sweep result: {}", summary)
    return summary


async def run_payout_sweep_pass() -> dict[str, int]:
    """Run one scheduled merchant payout sweep."""
    async with AsyncSessionLocal() as db:
        summary = await run_scheduled_payout_sweep(db)
    if summary["intentsSettled"]:
        logger.info("Scheduled payout sweep settled: {}", summary)
    return summary


async def worker_loop(
    *,
    poll_seconds: int = 15,
    cleanup_interval_hours: int = 168,
    once: bool = False,
    cleanup_only: bool = False,
    payout_only: bool = False,
) -> None:
    if cleanup_only:
        await run_cleanup_pass()
        return
    if payout_only:
        await run_payout_sweep_pass()
        return

    last_cleanup: datetime | None = None
    last_payout_sweep: datetime | None = None
    cleanup_interval = timedelta(hours=cleanup_interval_hours)
    payout_interval = timedelta(minutes=15)

    while True:
        try:
            count = await process_pending_ocr_batch()
            if count:
                logger.info("Processed {} historical teller OCR job(s)", count)
        except Exception:
            logger.exception("Error while running teller OCR worker batch")

        now = utc_now()
        if last_payout_sweep is None or (now - last_payout_sweep) >= payout_interval:
            try:
                await run_payout_sweep_pass()
                last_payout_sweep = now
            except Exception:
                logger.exception("Error while running scheduled payout sweep")

        if last_cleanup is None or (now - last_cleanup) >= cleanup_interval:
            try:
                await run_cleanup_pass()
                last_cleanup = now
            except Exception:
                logger.exception("Error while running teller retention cleanup sweep")

        if once:
            break
        await asyncio.sleep(poll_seconds)


def main() -> None:
    parser = argparse.ArgumentParser(description="Veil teller OCR & cleanup worker")
    parser.add_argument("--once", action="store_true", help="Run a single OCR + cleanup pass and exit")
    parser.add_argument("--cleanup-only", action="store_true", help="Run retention cleanup sweep once and exit")
    parser.add_argument("--payout-only", action="store_true", help="Run scheduled merchant payout sweep once and exit")
    parser.add_argument("--poll-seconds", type=int, default=15, help="Polling interval between OCR checks")
    parser.add_argument(
        "--cleanup-interval-hours",
        type=int,
        default=168,
        help="Hours between automated retention cleanup sweeps (default 168 = weekly)",
    )
    args = parser.parse_args()

    async def _run() -> None:
        try:
            await worker_loop(
                poll_seconds=args.poll_seconds,
                cleanup_interval_hours=args.cleanup_interval_hours,
                once=args.once,
                cleanup_only=args.cleanup_only,
                payout_only=args.payout_only,
            )
        finally:
            await engine.dispose()

    asyncio.run(_run())


if __name__ == "__main__":
    main()
