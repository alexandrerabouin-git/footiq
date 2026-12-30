import asyncio
import logging
import threading
from collections.abc import Callable
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.gzip import GZipMiddleware
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.appearances import get_latest_player_appearances
from app.cache import cached_response
from app.config import DEFAULT_SEASON, DOMESTIC_PATTERN, TIER_PATTERN, leagues_of_tier
from app.db import get_database_url, get_session_factory, initialize_schema
from app import warmup
from app.analysis import data as analysis_data
from app.analysis.router import router as analysis_router
from app.assistant import router as assistant_router
from app.enrichment import router as enrichment_router
from app.player_stats import get_player_season_stats, get_top_5_player_season_stats
from app.scheduler import run_scheduler
from app.squads import load_collection, synced_configs
from app.sync import router as sync_router
from app.team_stats import get_team_season_stats, get_top_5_team_season_stats

logger = logging.getLogger(__name__)

SEASON_PATTERN = r"^\d{4}/\d{4}$"
LEAGUE_PATTERN = DOMESTIC_PATTERN


def read_database(read: Callable[[Session], dict | None]) -> dict | None:
    try:
        database_url = get_database_url()
        initialize_schema(database_url)
        with get_session_factory(database_url)() as session:
            return read(session)
    except SQLAlchemyError as exc:
        logger.exception("Could not read PostgreSQL")
        raise HTTPException(
            status_code=503, detail="PostgreSQL is unavailable or the query failed."
        ) from exc


def warm_up() -> None:
    """Prepare the data shared by most pages right after startup."""
    try:
        read_database(
            lambda session: get_latest_player_appearances(session, DEFAULT_SEASON)
        )
    except Exception:
        logger.warning("Cache warm-up skipped", exc_info=True)
    try:
        from app.analysis.roles import roles

        roles()  # charge les données et apprend les rôles de jeu
    except Exception:
        logger.warning("Analysis warm-up skipped", exc_info=True)
    warmup.warm()  # grandes listes prêtes avant le premier visiteur


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Nouveau jeu de données (toutes les 15 min, ou après une synchro) : pages refaites en fond.
    if warmup.warm_soon not in analysis_data.after_reload:
        analysis_data.after_reload.append(warmup.warm_soon)
    threading.Thread(target=warm_up, daemon=True).start()
    scheduler = asyncio.create_task(run_scheduler())
    yield
    scheduler.cancel()


app = FastAPI(title="FootIQ API", version="0.1.0", lifespan=lifespan)
app.add_middleware(GZipMiddleware, minimum_size=1000)
app.include_router(sync_router)
app.include_router(enrichment_router)
app.include_router(analysis_router)
app.include_router(assistant_router)


IMAGE_HOST = "cdn.pitchapi.dev"
_images: dict[str, bytes] = {}


@app.get("/api/image")
async def image_proxy(src: str = Query(..., max_length=300)):
    """Relais des photos de joueurs et des écussons, pour que le navigateur puisse les dessiner
    dans l'image exportée d'une fiche (le CDN n'autorise pas la lecture depuis une autre page).
    Seules les images du CDN des données sont acceptées."""
    from urllib.parse import urlparse

    url = urlparse(src)
    if url.scheme != "https" or url.hostname != IMAGE_HOST or not url.path.startswith("/images/"):
        raise HTTPException(status_code=400, detail="Image non autorisée.")
    body = _images.get(src)
    if body is None:
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                response = await client.get(src)
        except httpx.InvalidURL:
            raise HTTPException(status_code=400, detail="Image non autorisée.")
        except httpx.HTTPError:  # CDN injoignable : erreur passagère, pas un plantage
            raise HTTPException(status_code=502, detail="Image momentanément indisponible.")
        if response.status_code != 200 or not response.headers.get("content-type", "").startswith("image/"):
            raise HTTPException(status_code=404, detail="Image introuvable.")
        body = response.content[:2_000_000]
        if len(_images) > 500:
            _images.clear()
        _images[src] = body
    return Response(body, media_type="image/webp" if src.endswith(".webp") else "image/png",
                    headers={"Cache-Control": "public, max-age=604800"})


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/api/players/top-5-leagues")
def top_5_league_players(
    request: Request,
    season: str = Query(DEFAULT_SEASON, pattern=SEASON_PATTERN),
    league: str | None = Query(None, pattern=LEAGUE_PATTERN),
    tier: str = Query("top5", pattern=TIER_PATTERN),
):
    configs = [
        {**config, "key": key}
        for key, config in leagues_of_tier(tier).items()
        if league in (None, key)
    ]

    def build() -> dict:
        result = read_database(
            lambda session: load_collection(
                session, synced_configs(session, configs, season), season
            )
            if synced_configs(session, configs, season)
            else None
        )
        if result is None:
            raise HTTPException(
                status_code=409,
                detail=(
                    "Player data has not been synchronized for this season. "
                    "Start a sync with POST /api/players/top-5-leagues/sync."
                ),
            )
        # Les listes globales répètent celles des ligues (moitié du poids) : le site lit les ligues.
        return {k: v for k, v in result.items() if k not in ("players", "teams")}

    return cached_response(request, ("players", season, league, tier), build)


@app.get("/api/players/top-5-leagues/ranking")
def top_5_leagues_player_ranking(
    request: Request,
    season: str = Query(DEFAULT_SEASON, pattern=SEASON_PATTERN),
    stats: str | None = Query(
        None, max_length=4000, description="Comma-separated stat keys to return."
    ),
    tier: str = Query("top5", pattern=TIER_PATTERN),
):
    stat_keys = frozenset(stats.split(",")) if stats else None
    return cached_response(
        request,
        ("ranking", season, stat_keys, tier),
        lambda: read_database(
            lambda session: get_top_5_player_season_stats(
                session, list(leagues_of_tier(tier)), season, stat_keys
            )
        ),
    )


@app.get("/api/players/{player_id}/season-stats")
def player_season_stats(
    request: Request,
    player_id: str,
    season: str = Query(DEFAULT_SEASON, pattern=SEASON_PATTERN),
):
    def build() -> dict:
        result = read_database(
            lambda session: get_player_season_stats(session, player_id, season)
        )
        if result is None:
            raise HTTPException(status_code=404, detail="Player not found.")
        return result

    return cached_response(request, ("player", player_id, season), build)


@app.get("/api/teams/top-5-leagues/season-stats")
def top_5_leagues_team_season_stats(
    request: Request,
    season: str = Query(DEFAULT_SEASON, pattern=SEASON_PATTERN),
    tier: str = Query("top5", pattern=TIER_PATTERN),
):
    return cached_response(
        request,
        ("teams", season, tier),
        lambda: read_database(
            lambda session: get_top_5_team_season_stats(
                session, list(leagues_of_tier(tier)), season
            )
        ),
    )


@app.get("/api/teams/{team_id}/season-stats")
def team_season_stats(
    request: Request,
    team_id: str,
    league_key: str = Query(..., min_length=1, max_length=32),
    season: str = Query(DEFAULT_SEASON, pattern=SEASON_PATTERN),
):
    def build() -> dict:
        result = read_database(
            lambda session: get_team_season_stats(session, team_id, league_key, season)
        )
        if result is None:
            raise HTTPException(status_code=404, detail="Team not found.")
        return result

    return cached_response(request, ("team", team_id, league_key, season), build)
