"""Weekly PitchAPI and BSD update, caught up at the next start when it was missed."""

import asyncio
import logging
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import DEFAULT_SEASON
from app.db import get_database_url, get_session_factory, initialize_schema
from app.enrichment import enrichment_tasks, start_enrichment
from app.models import ScheduledSync
from app.sync import (
    match_sync_tasks,
    player_profile_sync_tasks,
    player_sync_tasks,
    start_match_sync,
    start_player_profile_sync,
    start_player_sync,
)

logger = logging.getLogger(__name__)

TIMEZONE = ZoneInfo("Europe/Paris")
WEEKDAY = 1  # Tuesday
HOUR = 9
CHECK_SECONDS = 60
MAX_ATTEMPTS = 3
RETRY_DELAY = timedelta(hours=1)

async def start_profiles(season: str, league: str | None) -> dict:
    return await start_enrichment()


STEPS = (
    (start_player_sync, player_sync_tasks),
    (start_match_sync, match_sync_tasks),
    (start_player_profile_sync, player_profile_sync_tasks),
    (start_profiles, enrichment_tasks),
)


def latest_slot(now: datetime) -> date:
    """Day of the most recent scheduled update that should have started."""
    local = now.astimezone(TIMEZONE)
    slot = local.date() - timedelta(days=(local.weekday() - WEEKDAY) % 7)
    if slot == local.date() and local.hour < HOUR:
        slot -= timedelta(days=7)
    return slot


def claim_slot(session: Session, now: datetime) -> str | None:
    """Reserve the due update, or return None when there is nothing to do."""
    slot = latest_slot(now).isoformat()
    row = session.get(ScheduledSync, slot)
    if row is None:
        # The very first start only marks the past slot: no immediate import.
        first_start = not session.scalar(select(func.count(ScheduledSync.slot)))
        row = ScheduledSync(
            slot=slot, status="skipped" if first_start else "running", attempts=0
        )
        session.add(row)
        if first_start:
            row.updated_at = now
            session.commit()
            return None
    elif row.status in ("completed", "skipped") or row.attempts >= MAX_ATTEMPTS:
        return None
    elif row.status == "failed":
        updated_at = row.updated_at
        if updated_at.tzinfo is None:
            updated_at = updated_at.replace(tzinfo=timezone.utc)
        if now - updated_at < RETRY_DELAY:
            return None
    # A row still "running" here was interrupted by a restart: resume it.
    row.status = "running"
    row.attempts += 1
    row.updated_at = now
    row.error = None
    session.commit()
    return slot


async def run_update() -> None:
    """Run the imports in order; saved matches and profiles are skipped."""
    for start, tasks in STEPS:
        job = await start(season=DEFAULT_SEASON, league=None)
        task = tasks.get(job["job_id"])
        if task is not None:
            await task
        if job["status"] != "completed":
            raise RuntimeError(f"{start.__name__}: {job.get('error', job['status'])}")


async def check_schedule() -> None:
    database_url = get_database_url()
    initialize_schema(database_url)
    factory = get_session_factory(database_url)
    with factory() as session:
        slot = claim_slot(session, datetime.now(timezone.utc))
    if slot is None:
        return

    logger.warning("Weekly PitchAPI update of %s started", slot)
    error = None
    try:
        await run_update()
    except Exception as exc:
        error = str(exc)[:500]
        logger.exception("Weekly PitchAPI update of %s failed", slot)
    else:
        logger.warning("Weekly PitchAPI update of %s completed", slot)
    with factory() as session:
        row = session.get(ScheduledSync, slot)
        row.status = "failed" if error else "completed"
        row.error = error
        row.updated_at = datetime.now(timezone.utc)
        session.commit()


async def run_scheduler() -> None:
    from app.transform import check_transform

    while True:
        try:
            await check_schedule()
        except Exception:
            logger.exception("Could not check the weekly update")
        try:
            # tables d'analyse dbt reconstruites dès que de nouvelles données sont arrivées
            await check_transform()
        except Exception:
            logger.exception("Could not run the dbt transformations")
        await asyncio.sleep(CHECK_SECONDS)
