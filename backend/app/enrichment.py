"""Player and club profiles from Bzzoiro Sports Data (BSD)."""

import asyncio
import logging
import time
from datetime import date, datetime, timezone
from uuid import uuid4

import httpx
from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.clubs import is_reserve_of
from app.config import DEFAULT_SEASON, DOMESTIC_LEAGUES, get_settings
from app.db import get_database_url, get_session_factory, initialize_schema
from app.matching import (
    RULES,
    match_squad,
    match_teams,
    same_words,
)
from app.models import PlayerProfile, TeamProfile
from app.squads import load_collection

logger = logging.getLogger(__name__)
router = APIRouter()

BASE_URL = "https://sports.bzzoiro.com"
MIN_INTERVAL_SECONDS = 0.15
MAX_ATTEMPTS = 5
PAGE_SIZE = 200
MAX_CANDIDATES = 8

BSD_LEAGUES = {key: cfg["bsd_id"] for key, cfg in DOMESTIC_LEAGUES.items()}

# Names too different to be matched automatically, checked by hand.
PLAYER_ALIASES = {
    "p_0I4HhE": 1838,  # Marcus Holmgren Pedersen
    "p_0JPOSp": 8448,  # Angel (Matah) Yondjo
    "p_0YdRVh": 1578,  # Juan "Cucho" Hernández
    "p_0qPwnO": 5183,  # Valde (Víctor Valdepeñas)
    "p_0v5RdH": 1438,  # Mbwana Ally Samatta
    "p_12VKqF": 2661,  # Flavien Enzo Boyomo
    "p_1FxlOL": 90370,  # Adam Žulevič
    "p_1MRgeL": 36570,  # Souleymane Isaak Touré
    "p_1ZjO5M": 1224,  # Pote (Pedro Gonçalves)
    "p_2190i5": 28406,  # Chupe
    "p_21ImAI": 28431,  # Rafita (Rafa Garrido)
    "p_25szwt": 2362,  # Carlos Benavídez Protesoni
    "p_2a2R9b": 6579,  # Joseph Nonge Boende
    "p_2mZkzB": 1563,  # Andrés López Castrín
    "p_32lFTN": 2673,  # Enrique "Kike" Barja
    "p_3BjpkV": 1740,  # Junior (Eric) Dina Ebimbe
    "p_4bX3b1": 4811,  # Thelonius (Theo) Bair
}

FEET = {"L": "left", "R": "right", "B": "both"}
for _foot in ("left", "right", "both"):
    FEET[_foot] = _foot

enrichment_jobs: dict[str, dict] = {}
enrichment_tasks: dict[str, asyncio.Task] = {}


class BsdClient:
    def __init__(self, client: httpx.AsyncClient):
        self.client = client
        self.requests = 0
        self.last_request = 0.0

    async def get(self, path: str, **params) -> dict | None:
        """Return the JSON payload, or None when the resource does not exist."""
        for attempt in range(1, MAX_ATTEMPTS + 1):
            wait = self.last_request + MIN_INTERVAL_SECONDS - time.monotonic()
            if wait > 0:
                await asyncio.sleep(wait)
            self.last_request = time.monotonic()
            self.requests += 1
            try:
                response = await self.client.get(path, params=params)
            except httpx.TransportError:
                if attempt == MAX_ATTEMPTS:
                    raise
            else:
                if response.status_code == 404:
                    return None
                if response.status_code != 429 and response.status_code < 500:
                    response.raise_for_status()
                    return response.json()
                if attempt == MAX_ATTEMPTS:
                    response.raise_for_status()
            await asyncio.sleep(2**attempt)
        return None

    async def get_all(self, path: str, **params) -> list[dict]:
        results: list[dict] = []
        while True:
            page = await self.get(path, limit=PAGE_SIZE, offset=len(results), **params)
            if page is None:
                return results
            results.extend(page["results"])
            if not page.get("next") or not page["results"]:
                return results


def parse_date(value: object) -> date | None:
    try:
        return date.fromisoformat(value[:10]) if isinstance(value, str) else None
    except ValueError:
        return None


def positive(value: object) -> int | None:
    return int(value) if isinstance(value, (int, float)) and value > 0 else None


def player_values(data: dict) -> dict:
    return {
        "bsd_id": data["id"],
        "date_of_birth": parse_date(data.get("date_of_birth")),
        "height_cm": positive(data.get("height_cm")),
        "preferred_foot": FEET.get(data.get("preferred_foot")),
        "nationality": data.get("nationality") or None,
        "national_team": (data.get("national_team") or {}).get("name"),
        "shirt_number": positive(data.get("jersey_number")),
        "club_bsd_id": data.get("current_team_id"),
        "club_name": (data.get("current_team") or {}).get("name"),
        "contract_until": parse_date(data.get("contract_until")),
        "market_value_eur": positive(data.get("market_value_eur")),
    }


# Facts that do not change: a missing value never erases a known one.
STABLE_FIELDS = {"date_of_birth", "height_cm", "preferred_foot", "nationality"}


def save_player(session, player_id: str, data: dict) -> None:
    row = session.get(PlayerProfile, player_id)
    if row is None:
        row = PlayerProfile(player_id=player_id)
        session.add(row)
    for field, value in player_values(data).items():
        if value is None and field in STABLE_FIELDS:
            continue
        setattr(row, field, value)
    row.updated_at = datetime.now(timezone.utc)


def played_for(transfers: dict | None, club_id: int, since: str) -> bool:
    return any(
        club_id in (item.get("from_team_id"), item.get("to_team_id"))
        and (item.get("transfer_date") or "") >= since
        for item in (transfers or {}).get("transfers", [])
    )


async def search_player(
    bsd: BsdClient, player: dict, club: dict, taken: set[int], season: str
) -> dict | None:
    """Find a player who left, checked against the club: one match or nothing."""
    page = await bsd.get("/api/v2/players/", name=player["name"], limit=50)
    candidates = [
        item
        for item in (page or {}).get("results", [])
        if item["id"] not in taken
        and item.get("date_of_birth")
        and same_words(player["name"], item["name"])
    ][:MAX_CANDIDATES]
    since = f"{int(season[:4]) - 1}-01-01"
    confirmed = []
    for item in candidates:
        current = (item.get("current_team") or {}).get("name")
        if is_reserve_of(current, club["name"]) or played_for(
            await bsd.get(f"/api/v2/players/{item['id']}/transfers/"),
            club["id"],
            since,
        ):
            confirmed.append(item)
    return confirmed[0] if len(confirmed) == 1 else None


async def fetch_league(bsd: BsdClient, league_id: int, season: str) -> list[dict]:
    league = await bsd.get(f"/api/v2/leagues/{league_id}/")
    current = (league or {}).get("current_season") or {}
    if current.get("year") != int(season[:4]):
        raise RuntimeError(f"BSD league {league_id} has no season {season}.")
    teams = await bsd.get_all("/api/v2/teams/", season_id=current["id"])
    for team in teams:
        team["players"] = await bsd.get_all("/api/v2/players/", team_id=team["id"])
    return teams


def save_teams(factory, clubs: dict[str, dict]) -> None:
    with factory() as session:
        for team_id, club in clubs.items():
            session.merge(
                TeamProfile(
                    team_id=team_id,
                    bsd_id=club["id"],
                    updated_at=datetime.now(timezone.utc),
                )
            )
        session.commit()


def match_players(
    collection: dict, leagues: dict[str, list[dict]], saved: dict[str, int]
) -> tuple[dict[str, int], dict[str, dict], dict[str, dict]]:
    """Return matched BSD ids, BSD clubs by team id and players by id."""
    players: dict[str, dict] = {}
    clubs: dict[str, dict] = {}
    matched = {**saved, **PLAYER_ALIASES}
    everyone: dict[int, dict] = {}
    for league in collection["leagues"]:
        bsd_teams = {team["id"]: team for team in leagues[league["key"]]}
        for team in bsd_teams.values():
            everyone.update({item["id"]: item for item in team["players"]})
        squads: dict[str, list[dict]] = {team["id"]: [] for team in league["teams"]}
        for player in league["players"]:
            players[player["id"]] = player
            if player["current_team_id"] in squads:
                squads[player["current_team_id"]].append(player)
        pairs = match_teams(
            {key: [item["name"] for item in squad] for key, squad in squads.items()},
            {
                key: [item["name"] for item in team["players"]]
                for key, team in bsd_teams.items()
            },
        )
        for team_id, bsd_id in pairs.items():
            clubs[team_id] = bsd_teams[bsd_id]
            taken = set(matched.values())
            found = match_squad(
                [item for item in squads[team_id] if item["id"] not in matched],
                [
                    item
                    for item in bsd_teams[bsd_id]["players"]
                    if item["id"] not in taken
                ],
                RULES,
            )
            matched.update({key: item["id"] for key, item in found.items()})
    return (
        {key: value for key, value in matched.items() if key in players},
        clubs,
        players,
    )


async def enrich(job: dict, season: str) -> None:
    key = get_settings().bsd_api_key
    if not key:
        raise RuntimeError("BSD_API_KEY is missing from backend/.env.")
    database_url = get_database_url()
    initialize_schema(database_url)
    factory = get_session_factory(database_url)
    configs = [{**config, "key": name} for name, config in DOMESTIC_LEAGUES.items()]

    def read_collection():
        with factory() as session:
            return load_collection(session, configs, season), {
                row.player_id: row.bsd_id for row in session.scalars(select(PlayerProfile))
            }

    collection, saved = await asyncio.to_thread(read_collection)
    if collection is None:
        raise RuntimeError("Players have not been synchronized yet.")

    async with httpx.AsyncClient(
        base_url=BASE_URL,
        headers={"Authorization": f"Token {key}"},
        timeout=60.0,
    ) as client:
        bsd = BsdClient(client)
        leagues = {}
        for name, league_id in BSD_LEAGUES.items():
            job["step"] = name
            leagues[name] = await fetch_league(bsd, league_id, season)
        matched, clubs, players = await asyncio.to_thread(
            match_players, collection, leagues, saved
        )
        job["clubs"] = len(clubs)
        job["step"] = "clubs"
        save_teams(factory, clubs)

        data = {
            item["id"]: item
            for teams in leagues.values()
            for team in teams
            for item in team["players"]
        }
        job["step"] = "players"
        for player_id, player in players.items():
            club = clubs.get(player["current_team_id"])
            if player_id in matched or club is None:
                continue
            found = await search_player(
                bsd, player, club, set(matched.values()), season
            )
            if found is not None:
                matched[player_id] = found["id"]
                data[found["id"]] = found
        for bsd_id in set(matched.values()) - data.keys():
            detail = await bsd.get(f"/api/v2/players/{bsd_id}/")
            if detail is not None:
                data[bsd_id] = detail

        with factory() as session:
            for player_id, bsd_id in matched.items():
                if bsd_id in data:
                    save_player(session, player_id, data[bsd_id])
            session.commit()
        job["players_total"] = len(players)
        job["players_matched"] = sum(value in data for value in matched.values())
        job["requests"] = bsd.requests


async def run_enrichment_job(job_id: str, season: str) -> None:
    job = enrichment_jobs[job_id]
    try:
        await enrich(job, season)
    except Exception as exc:
        job["status"] = "failed"
        job["error"] = f"{type(exc).__name__}: {exc}"
        logger.exception("BSD enrichment %s failed", job_id)
    else:
        job["status"] = "completed"
        job["step"] = None
    finally:
        enrichment_tasks.pop(job_id, None)


@router.post("/api/enrichment/sync", status_code=202)
async def start_enrichment():
    for job_id in enrichment_tasks:
        return enrichment_jobs[job_id]
    job_id = str(uuid4())
    job = {"job_id": job_id, "season": DEFAULT_SEASON, "status": "running", "step": None}
    enrichment_jobs[job_id] = job
    enrichment_tasks[job_id] = asyncio.create_task(
        run_enrichment_job(job_id, DEFAULT_SEASON)
    )
    return job


@router.get("/api/enrichment/sync/{job_id}")
async def enrichment_status(job_id: str):
    job = enrichment_jobs.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Enrichment job not found.")
    return job
