import logging

from fastapi import APIRouter, HTTPException, Query, Request
from sqlalchemy.exc import SQLAlchemyError

from app.analysis.data import get_dataset
from app.analysis.home import home
from app.analysis.matches import match_detail, match_list
from app.analysis.matchviz import club_network, club_season_form, player_season_detail
from app.config import DOMESTIC_PATTERN, TIER_PATTERN
from app.analysis.report import club_report, key_stats_table, player_card, player_report
from app.analysis.scouting import SORTS, directory, options, player_index, scout
from app.cache import cached_response

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/analysis", tags=["analysis"])


def _run(build, entity_id: str, missing: str) -> dict:
    try:
        result = build(entity_id)
    except SQLAlchemyError as exc:
        logger.exception("Analysis query failed")
        raise HTTPException(status_code=503, detail="PostgreSQL is unavailable or the query failed.") from exc
    if result is None:
        raise HTTPException(status_code=404, detail=missing)
    return result


def _cached(request: Request, key: tuple, build):
    """Réponse calculée, compressée et gardée jusqu'au prochain jeu de données : les visites
    suivantes la reçoivent tout de suite (ou un 304 si le navigateur l'a déjà)."""
    return cached_response(request, ("analysis", get_dataset().loaded_at, *key), build)


@router.get("/home")
def home_page(request: Request, tier: str = Query("top5", pattern=TIER_PATTERN)):
    return _cached(request, ("home", tier), lambda: home(tier))


@router.get("/players/key-stats")
def players_key_stats(request: Request, tier: str = Query("top5", pattern=TIER_PATTERN)):
    return _cached(request, ("key-stats", tier), lambda: key_stats_table(tier))


def _split(text: str | None) -> list[str]:
    return [x.strip() for x in (text or "").split(",") if x.strip()]


@router.get("/directory")
def search_directory(request: Request):
    """Annuaire des joueurs et clubs de tous les niveaux, pour la recherche globale."""
    return _cached(request, ("directory",), directory)


@router.get("/scouting/options")
def scouting_options(request: Request):
    return _cached(request, ("scouting-options",), options)


@router.get("/scouting/players")
def scouting_players(request: Request):
    return _cached(request, ("scouting-players",), player_index)


@router.get("/scouting")
def scouting(
    ref: str | None = Query(None, max_length=40),
    group: str | None = Query(None, max_length=40),
    role: str | None = Query(None, max_length=60),
    role_secondary: bool = False,
    qualities: str | None = Query(None, max_length=600, description="clé:centile, séparés par des virgules"),
    tiers: str | None = Query(None, max_length=60),
    leagues: str | None = Query(None, max_length=400),
    age_min: int | None = Query(None, ge=14, le=50),
    age_max: int | None = Query(None, ge=14, le=50),
    value_min: float | None = Query(None, ge=0, description="en millions d'euros"),
    value_max: float | None = Query(None, ge=0, description="en millions d'euros"),
    contract_max: int | None = Query(None, ge=2000, le=2100),
    foot: str | None = Query(None, pattern="^(left|right|both)$"),
    nationality: str | None = Query(None, max_length=60),
    height_min: int | None = Query(None, ge=140, le=220),
    min_playing: float = Query(20, ge=0, le=100),
    sort: str = Query("match", pattern="^(" + "|".join(SORTS) + ")$"),
    limit: int = Query(30, ge=1, le=100),
):
    wanted: dict[str, float] = {}
    for item in _split(qualities):
        key, _, minimum = item.rpartition(":")
        try:
            wanted[key or minimum] = float(minimum) if key else 70.0
        except ValueError:
            raise HTTPException(status_code=422, detail=f"Qualité invalide : {item}") from None
    to_eur = lambda v: None if v is None else int(v * 1_000_000)  # noqa: E731
    try:
        result = scout(
            ref=ref, group=group, role=role, role_secondary=role_secondary, qualities=wanted, tiers=_split(tiers),
            leagues=_split(leagues), age_min=age_min, age_max=age_max, value_min=to_eur(value_min),
            value_max=to_eur(value_max), contract_max=contract_max, foot=foot,
            nationality=nationality, height_min=height_min, min_playing=min_playing, sort=sort,
            limit=limit)
    except SQLAlchemyError as exc:
        logger.exception("Scouting query failed")
        raise HTTPException(status_code=503, detail="PostgreSQL is unavailable or the query failed.") from exc
    if result is None:
        raise HTTPException(status_code=404, detail="Player not found.")
    return result


@router.get("/players/cards")
def player_cards(ids: str = Query(..., max_length=2000)):
    """Cartes compactes de plusieurs joueurs (liste de suivi), dans l'ordre demandé."""
    return [card for pid in _split(ids)[:60] if (card := player_card(pid))]


def _entity(request: Request, kind: str, build, entity_id: str, missing: str):
    return _cached(request, (kind, entity_id), lambda: _run(build, entity_id, missing))


@router.get("/players/{player_id}/season")
def player_season(request: Request, player_id: str):
    """Forme match par match et carte des tirs."""
    return _entity(request, "player-season", player_season_detail, player_id, "Player not found.")


@router.get("/teams/{team_id}/season")
def team_season(request: Request, team_id: str):
    """Forme match par match du club (score, résultat, xG pour et contre)."""
    return _entity(request, "team-season", club_season_form, team_id, "Team not found.")


@router.get("/teams/{team_id}/network")
def team_network(request: Request, team_id: str):
    """Réseau de passes moyen de la saison."""
    return _entity(request, "team-network", club_network, team_id, "Team not found.")


@router.get("/matches")
def matches(request: Request, league: str = Query(..., pattern=DOMESTIC_PATTERN)):
    """Matchs joués d'un championnat, du plus récent au plus ancien."""
    return _entity(request, "matches", match_list, league, "League not found.")


@router.get("/matches/{match_id}")
def match(request: Request, match_id: str):
    """Fiche d'un match : récap, compos, stats des équipes et de chaque joueur."""
    return _entity(request, "match", match_detail, match_id, "Match not found.")


@router.get("/players/{player_id}")
def player_analysis(request: Request, player_id: str):
    return _entity(request, "player", player_report, player_id, "Player not found.")


@router.get("/teams/{team_id}")
def team_analysis(request: Request, team_id: str):
    return _entity(request, "team", club_report, team_id, "Team not found.")
