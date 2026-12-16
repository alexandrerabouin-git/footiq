"""« Qui monte » : progression du niveau des joueurs d'une mise à jour des données à l'autre.

L'indice d'un joueur est la moyenne pondérée de ses centiles sur les stats clés de son poste
(les mêmes que l'onglet Comparer). À chaque nouvel état des données (date du dernier match
importé), l'indice de chaque joueur est enregistré. La progression compare l'état actuel au
précédent enregistré.

Au premier lancement, aucun état précédent n'existe : on le reconstitue une fois à partir des
matchs joués avant la dernière semaine, pour que la section ait du contenu tout de suite.
"""

import logging
import threading
import time
from datetime import date, timedelta

from sqlalchemy import delete, func, select

from app.analysis.catalog import KEY_STATS
from app.analysis.data import Dataset, Player, get_dataset
from app.config import DOMESTIC_LEAGUES
from app.models import Match, PlayerSnapshot

logger = logging.getLogger(__name__)
_busy = threading.Lock()
MIN_GAIN = 3.0  # en points d'indice : en dessous, c'est du bruit


def player_index(p: Player) -> float | None:
    weights = KEY_STATS.get(p.group or "")
    if not weights:
        return None
    total = weight = 0.0
    for key, w in weights:
        pct = p.percentiles.get(key)
        if pct is not None:
            total += pct * w
            weight += w
    return round(total / weight, 1) if weight else None


def _session():
    from app.db import get_database_url, get_session_factory, initialize_schema

    url = get_database_url()
    initialize_schema(url)
    return get_session_factory(url)()


def _data_date(session, season: str) -> str | None:
    return session.scalar(select(func.max(Match.match_date)).where(
        Match.season == season, Match.status == "finished",
        Match.league_key.in_(list(DOMESTIC_LEAGUES))))


def _save(session, ds: Dataset, data_date: str) -> int:
    session.execute(delete(PlayerSnapshot).where(
        PlayerSnapshot.season == ds.season, PlayerSnapshot.data_date == data_date))
    rows = [PlayerSnapshot(season=ds.season, data_date=data_date, player_id=p.id, tier=p.tier,
                           score=score)
            for p in ds.players.values() if p.in_cohort and (score := player_index(p)) is not None]
    session.add_all(rows)
    session.commit()
    return len(rows)


def record(ds: Dataset) -> None:
    """Enregistre l'état actuel s'il est nouveau ; reconstitue l'état précédent s'il manque."""
    if not _busy.acquire(blocking=False):
        return
    try:
        with _session() as session:
            current = _data_date(session, ds.season)
            if not current:
                return
            dates = set(session.scalars(select(PlayerSnapshot.data_date).distinct().where(
                PlayerSnapshot.season == ds.season)))
            if current not in dates:
                logger.info("Snapshot %s: %s players", current, _save(session, ds, current))
            if not any(d < current for d in dates):
                from app.analysis.data import build_dataset

                cutoff = (date.fromisoformat(current) - timedelta(days=7)).isoformat()
                started = time.time()
                past = build_dataset(session, ds.season, before=cutoff)
                past_date = _data_date_before(session, ds.season, cutoff)
                if past_date:
                    count = _save(session, past, past_date)
                    logger.info("Past snapshot %s rebuilt in %.0f s: %s players", past_date,
                                time.time() - started, count)
    except Exception:
        logger.exception("Snapshot failed")
    finally:
        _busy.release()


def _data_date_before(session, season: str, cutoff: str) -> str | None:
    return session.scalar(select(func.max(Match.match_date)).where(
        Match.season == season, Match.status == "finished", Match.match_date < cutoff,
        Match.league_key.in_(list(DOMESTIC_LEAGUES))))


def record_in_background(ds: Dataset) -> None:
    threading.Thread(target=record, args=(ds,), name="snapshots", daemon=True).start()


_cache: dict[str, tuple[float, dict]] = {}
_previous: tuple[float, str | None, dict[str, float]] | None = None


def previous_scores() -> tuple[str | None, dict[str, float]]:
    """Indices de la photo précédente (avant les données actuelles), tous niveaux, gardés 2 min."""
    global _previous
    if _previous and time.time() - _previous[0] < 120:
        return _previous[1], _previous[2]
    ds = get_dataset()
    with _session() as session:
        current = _data_date(session, ds.season)
        since = session.scalar(select(func.max(PlayerSnapshot.data_date)).where(
            PlayerSnapshot.season == ds.season, PlayerSnapshot.data_date < (current or "")))
        scores = dict(session.execute(select(PlayerSnapshot.player_id, PlayerSnapshot.score).where(
            PlayerSnapshot.season == ds.season, PlayerSnapshot.data_date == since)).all()) if since else {}
    _previous = (time.time(), since, scores)
    return since, scores


def index_with_change(p: Player) -> dict:
    """Indice actuel du joueur et son évolution depuis la photo précédente."""
    now = player_index(p)
    since, scores = previous_scores()
    before = scores.get(p.id)
    return {"index": None if now is None else round(now),
            "index_change": None if now is None or before is None else round(now - before, 1),
            "index_since": since if before is not None else None}


def risers(tier: str = "top5", limit: int = 8) -> dict:
    """Joueurs réguliers dont l'indice a le plus progressé depuis l'état précédent."""
    cached = _cache.get(tier)
    if cached and time.time() - cached[0] < 120:
        return cached[1]
    ds = get_dataset()
    with _session() as session:
        current = _data_date(session, ds.season)
        previous = session.scalar(select(func.max(PlayerSnapshot.data_date)).where(
            PlayerSnapshot.season == ds.season, PlayerSnapshot.data_date < (current or "")))
        before = dict(session.execute(select(PlayerSnapshot.player_id, PlayerSnapshot.score).where(
            PlayerSnapshot.season == ds.season, PlayerSnapshot.data_date == previous,
            PlayerSnapshot.tier == tier)).all()) if previous else {}
    rows = []
    for p in ds.players.values():
        if p.tier != tier or not p.in_cohort or p.id not in before:
            continue
        now = player_index(p)
        if now is not None and now - before[p.id] >= MIN_GAIN:
            rows.append((now - before[p.id], now, p))
    rows.sort(key=lambda r: -r[0])
    out = {"since": previous, "current": current, "players": [
        {"id": p.id, "name": p.name, "team": p.team, "team_id": p.team_id, "league": p.league,
         "image_url": p.image_url, "team_image_url": p.team_image_url,
         "position_detail": p.position_detail or p.group, "age": p.age,
         "index": round(now), "gain": round(gain, 1)} for gain, now, p in rows[:limit]]}
    _cache[tier] = (time.time(), out)
    return out
