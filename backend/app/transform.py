"""Transformations dbt (dossier backend/dbt) : JSON bruts de PitchAPI → tables d'analyse.

Le backend lance `dbt build` dès que de nouvelles réponses de matchs sont arrivées et
qu'aucune synchronisation n'est en cours. Les pages lisent ensuite les tables du schéma
« analytics » au lieu de relire tout le JSON : le dataset se construit en ~15 s et
~0,6 Go au lieu de ~85 s et ~2,5 Go. Sans tables dbt, le calcul Python historique prend
le relais (voir les fonctions *_from_marts).
"""

import asyncio
import json
import logging
import os
import subprocess
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.exc import OperationalError, ProgrammingError

from app.config import DOMESTIC_LEAGUES, get_settings
from app.db import get_database_url, get_session_factory

logger = logging.getLogger(__name__)
DBT_DIR = Path(__file__).resolve().parent.parent / "dbt"
QUIET_SECONDS = 120  # dernière réponse reçue il y a au moins 2 min : la synchro est finie
TIMEOUT_SECONDS = 30 * 60
_running = threading.Lock()
last_run: dict = {}  # état du dernier lancement, pour /api/health et les journaux


def _sync_running() -> bool:
    from app.enrichment import enrichment_tasks
    from app.sync import match_sync_tasks, player_profile_sync_tasks, player_sync_tasks

    return any(
        not task.done()
        for tasks in (player_sync_tasks, match_sync_tasks, player_profile_sync_tasks,
                      enrichment_tasks)
        for task in tasks.values()
    )


def _latest_data(session) -> datetime | None:
    return session.execute(text("select max(updated_at) from match_payloads")).scalar()


def _last_built(session) -> datetime | None:
    """Données couvertes par le dernier dbt réussi (None : jamais lancé)."""
    try:
        with session.begin_nested():
            return session.execute(
                text("select max(data_until) from analytics.dbt_runs where success")
            ).scalar()
    except (ProgrammingError, OperationalError):
        return None


def _record(session, data_until: datetime | None, success: bool, seconds: float) -> None:
    session.execute(text("create schema if not exists analytics"))
    session.execute(text(
        "create table if not exists analytics.dbt_runs ("
        "finished_at timestamptz not null default now(), data_until timestamptz, "
        "success boolean not null, seconds real)"
    ))
    session.execute(
        text("insert into analytics.dbt_runs (data_until, success, seconds) "
             "values (:until, :success, :seconds)"),
        {"until": data_until, "success": success, "seconds": round(seconds, 1)},
    )
    session.commit()


def run_dbt() -> bool:
    """`dbt build` (modèles puis tests). Vrai si les tables ont été reconstruites."""
    if not _running.acquire(blocking=False):
        return False
    started = time.time()
    try:
        factory = get_session_factory(get_database_url())
        with factory() as session:
            data_until = _latest_data(session)
        settings = get_settings()
        env = {
            **os.environ,
            "POSTGRES_HOST": settings.postgres_host,
            "POSTGRES_PORT": str(settings.postgres_port),
            "POSTGRES_DB": settings.postgres_db,
            "POSTGRES_USER": settings.postgres_user,
            "POSTGRES_PASSWORD": settings.postgres_password,
            "DBT_SEND_ANONYMOUS_USAGE_STATS": "false",
        }
        variables = json.dumps({"domestic_leagues": list(DOMESTIC_LEAGUES)})
        result = subprocess.run(
            ["dbt", "build", "--project-dir", str(DBT_DIR), "--profiles-dir", str(DBT_DIR),
             "--target-path", "/tmp/dbt/target", "--log-path", "/tmp/dbt/logs",
             "--vars", variables],
            env=env, capture_output=True, text=True, timeout=TIMEOUT_SECONDS,
        )
        seconds = time.time() - started
        success = result.returncode == 0
        summary = next((line for line in reversed(result.stdout.splitlines())
                        if "PASS=" in line), result.stdout[-300:])
        warnings = [line for line in result.stdout.splitlines() if "WARN" in line and "PASS=" not in line]
        with factory() as session:
            _record(session, data_until, success, seconds)
        last_run.update(finished_at=datetime.now(timezone.utc).isoformat(), success=success,
                        seconds=round(seconds), summary=summary.strip())
        if success:
            logger.warning("dbt build finished in %.0f s: %s", seconds, summary.strip())
            for line in warnings[:10]:
                logger.warning("dbt test warning: %s", line.strip())
            from app.analysis.data import reload_soon
            from app.cache import invalidate_all

            invalidate_all()
            reload_soon()
            from app.analysis.data import get_dataset

            get_dataset()  # lance le recalcul tout de suite, puis la préparation des pages
        else:
            logger.error("dbt build failed after %.0f s:\n%s", seconds, result.stdout[-3000:])
        return success
    except Exception:
        logger.exception("dbt build could not run")
        last_run.update(finished_at=datetime.now(timezone.utc).isoformat(), success=False)
        return False
    finally:
        _running.release()


def needs_build() -> bool:
    """Nouvelles réponses de matchs depuis le dernier dbt réussi, et synchro terminée."""
    if _running.locked() or _sync_running():
        return False
    with get_session_factory(get_database_url())() as session:
        latest = _latest_data(session)
        built = _last_built(session)
    if latest is None:
        return False
    if latest.tzinfo is None:
        latest = latest.replace(tzinfo=timezone.utc)
    if datetime.now(timezone.utc) - latest < timedelta(seconds=QUIET_SECONDS):
        return False  # des réponses arrivent encore
    return built is None or latest > built


async def check_transform() -> None:
    """Appelé chaque minute par le planificateur."""
    if await asyncio.to_thread(needs_build):
        await asyncio.to_thread(run_dbt)
