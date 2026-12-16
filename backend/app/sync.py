"""Imports from PitchAPI: teams, players, profiles and match data."""

import asyncio
import logging
from uuid import uuid4

import httpx
from fastapi import APIRouter, HTTPException, Query
from sqlalchemy.exc import SQLAlchemyError

from app.config import DOMESTIC_LEAGUES, DOMESTIC_PATTERN, LEAGUE_PATTERN, LEAGUES
from app.db import get_database_url, get_session_factory, initialize_schema
from app.pitchapi import (
    MATCH_DATA_ENDPOINTS,
    extract_players,
    get_pitchapi_error_code,
    pitchapi_get_rate_limited,
)
from app.store import (
    get_saved_match_endpoints,
    get_synced_player_match_ids,
    get_unsynced_player_profile_ids,
    load_teams_collection,
    mark_player_league_synced,
    save_league_matches,
    save_match_payload,
    save_player_match,
    save_player_profile,
    save_teams_collection,
)

logger = logging.getLogger(__name__)
router = APIRouter()

player_sync_jobs: dict[str, dict] = {}
active_player_sync_jobs: dict[tuple[str, tuple[str, ...]], str] = {}
player_sync_tasks: dict[str, asyncio.Task] = {}
match_sync_jobs: dict[str, dict] = {}
active_match_sync_jobs: dict[tuple[str, tuple[str, ...]], str] = {}
match_sync_tasks: dict[str, asyncio.Task] = {}
player_profile_sync_jobs: dict[str, dict] = {}
active_player_profile_sync_job: str | None = None
player_profile_sync_tasks: dict[str, asyncio.Task] = {}


@router.get("/api/teams/top-5-leagues")
async def top_5_league_teams(
    season: str = Query("2026/2027", pattern=r"^\d{4}/\d{4}$"),
    league: str | None = Query(
        None,
        pattern=DOMESTIC_PATTERN,
    ),
    refresh: bool = False,
):
    selected_leagues = (
        [(league, DOMESTIC_LEAGUES[league])]
        if league
        else list(DOMESTIC_LEAGUES.items())
    )
    database_url = get_database_url()

    try:
        initialize_schema(database_url)
        with get_session_factory(database_url)() as session:
            if not refresh:
                saved_collection = load_teams_collection(
                    session,
                    [
                        {**league_config, "key": league_key}
                        for league_key, league_config in selected_leagues
                    ],
                    season,
                )
                if saved_collection is not None:
                    return saved_collection
    except SQLAlchemyError as exc:
        logger.exception("Could not read the team collection from PostgreSQL")
        raise HTTPException(
            status_code=503, detail="PostgreSQL is unavailable or the query failed."
        ) from exc

    leagues_output = []
    all_teams: dict[str, dict] = {}

    async with httpx.AsyncClient(timeout=60.0) as client:
        for league_key, league in selected_leagues:
            matches_payload = await pitchapi_get_rate_limited(
                client,
                f"/v1/leagues/{league['id']}/matches",
                {"season": season, "status": "all"},
            )
            matches = matches_payload.get("data", {}).get("matches", [])
            if not isinstance(matches, list):
                matches = []

            league_teams: dict[str, dict] = {}
            for match in matches:
                if not isinstance(match, dict):
                    continue
                for team_field in ("home_team", "away_team"):
                    team = match.get(team_field)
                    if not isinstance(team, dict) or not team.get("id"):
                        continue
                    team_data = {
                        "id": team["id"],
                        "name": team.get("name"),
                        "image_url": team.get("image_url"),
                    }
                    league_teams[team["id"]] = team_data
                    all_teams[team["id"]] = team_data

            leagues_output.append(
                {
                    **league,
                    "key": league_key,
                    "matches_checked": len(matches),
                    "team_count": len(league_teams),
                    "teams": sorted(
                        league_teams.values(),
                        key=lambda item: (item["name"] or "").lower(),
                    ),
                }
            )

    result = {
        "season": season,
        "storage": "postgresql",
        "league_count": len(leagues_output),
        "team_count": len(all_teams),
        "teams": sorted(
            all_teams.values(),
            key=lambda item: (item["name"] or "").lower(),
        ),
        "leagues": leagues_output,
    }

    try:
        with get_session_factory(database_url)() as session:
            save_teams_collection(session, leagues_output, season)
    except SQLAlchemyError as exc:
        logger.exception("Could not save the team collection in PostgreSQL")
        raise HTTPException(
            status_code=503, detail="PostgreSQL is unavailable or the save failed."
        ) from exc

    return result


async def run_player_sync_job(
    job_id: str,
    season: str,
    selected_leagues: list[tuple[str, dict]],
    database_url,
) -> None:
    job = player_sync_jobs[job_id]
    players_seen: set[str] = set()
    try:
        initialize_schema(database_url)
        async with httpx.AsyncClient(timeout=60.0) as client:
            for league_key, league in selected_leagues:
                league_config = {**league, "key": league_key}
                job["current_league"] = league["name"]

                with get_session_factory(database_url)() as session:
                    synced_match_ids = get_synced_player_match_ids(
                        session, league_key, season
                    )

                matches_payload = await pitchapi_get_rate_limited(
                    client,
                    f"/v1/leagues/{league['id']}/matches",
                    {"season": season, "status": "played"},
                )
                data = matches_payload.get("data")
                matches = data.get("matches") if isinstance(data, dict) else None
                if not isinstance(matches, list):
                    raise HTTPException(
                        status_code=502,
                        detail=f"PitchAPI returned an invalid match list for {league['name']}.",
                    )
                if any(
                    not isinstance(match, dict) or not match.get("id")
                    for match in matches
                ):
                    raise HTTPException(
                        status_code=502,
                        detail=f"PitchAPI returned a match without an ID for {league['name']}.",
                    )
                valid_matches = matches
                job["total_matches"] += len(valid_matches)

                for match in valid_matches:
                    match_id = match["id"]
                    if match_id in synced_match_ids:
                        job["completed_matches"] += 1
                        continue

                    players_payload = await pitchapi_get_rate_limited(
                        client, f"/v1/matches/{match_id}/players"
                    )
                    if not isinstance(players_payload, dict) or not isinstance(
                        players_payload.get("data"), list
                    ):
                        raise HTTPException(
                            status_code=502,
                            detail=(
                                "PitchAPI returned an invalid player list "
                                f"for match {match_id}."
                            ),
                        )
                    players = extract_players(players_payload)
                    match_teams: dict[str, dict] = {}
                    for team_field in ("home_team", "away_team"):
                        team = match.get(team_field)
                        if isinstance(team, dict) and team.get("id"):
                            match_teams[team["id"]] = {
                                "id": team["id"],
                                "name": team.get("name") or "",
                                "image_url": team.get("image_url"),
                            }
                    for player in players:
                        if player["team_id"]:
                            player["team_ids"] = [player["team_id"]]
                            players_seen.add(player["id"])

                    with get_session_factory(database_url)() as session:
                        save_player_match(
                            session,
                            league_config,
                            season,
                            len(valid_matches),
                            match_id,
                            list(match_teams.values()),
                            players,
                        )

                    synced_match_ids.add(match_id)
                    job["completed_matches"] += 1
                    job["players_found"] = len(players_seen)

                with get_session_factory(database_url)() as session:
                    mark_player_league_synced(
                        session, league_key, season, len(valid_matches)
                    )

        job["status"] = "completed"
        job["current_league"] = None
    except HTTPException as exc:
        job["status"] = "failed"
        job["error"] = exc.detail
        logger.warning("Player sync job %s failed: %s", job_id, exc.detail)
    except SQLAlchemyError:
        job["status"] = "failed"
        job["error"] = "PostgreSQL read or write failed."
        logger.exception("Player sync job %s failed while accessing PostgreSQL", job_id)
    except Exception:
        job["status"] = "failed"
        job["error"] = "Unexpected player sync failure; see backend logs."
        logger.exception("Player sync job %s failed unexpectedly", job_id)
    finally:
        key = (season, tuple(league_key for league_key, _ in selected_leagues))
        active_player_sync_jobs.pop(key, None)
        player_sync_tasks.pop(job_id, None)


@router.post("/api/players/top-5-leagues/sync", status_code=202)
async def start_player_sync(
    season: str = Query("2026/2027", pattern=r"^\d{4}/\d{4}$"),
    league: str | None = Query(
        None,
        pattern=DOMESTIC_PATTERN,
    ),
):
    selected_leagues = (
        [(league, DOMESTIC_LEAGUES[league])]
        if league
        else list(DOMESTIC_LEAGUES.items())
    )
    job_key = (season, tuple(league_key for league_key, _ in selected_leagues))
    active_job_id = active_player_sync_jobs.get(job_key)
    if active_job_id:
        return player_sync_jobs[active_job_id]

    database_url = get_database_url()
    try:
        initialize_schema(database_url)
    except SQLAlchemyError as exc:
        logger.exception("Could not initialize PostgreSQL for player sync")
        raise HTTPException(
            status_code=503, detail="PostgreSQL is unavailable or the schema failed."
        ) from exc

    job_id = str(uuid4())
    job = {
        "job_id": job_id,
        "season": season,
        "leagues": [league_config["name"] for _, league_config in selected_leagues],
        "status": "running",
        "current_league": None,
        "total_matches": 0,
        "completed_matches": 0,
        "players_found": 0,
    }
    player_sync_jobs[job_id] = job
    active_player_sync_jobs[job_key] = job_id
    player_sync_tasks[job_id] = asyncio.create_task(
        run_player_sync_job(job_id, season, selected_leagues, database_url)
    )
    return job


@router.get("/api/players/top-5-leagues/sync/{job_id}")
async def player_sync_status(job_id: str):
    job = player_sync_jobs.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Player sync job not found.")
    return job


async def fetch_player_profile(
    client: httpx.AsyncClient, player_id: str
) -> tuple[dict | None, str | None]:
    try:
        payload = await pitchapi_get_rate_limited(
            client, f"/v1/players/{player_id}"
        )
    except HTTPException as exc:
        error_code = get_pitchapi_error_code(exc.detail)
        if exc.status_code == 404 and error_code == "RESOURCE_NOT_FOUND":
            return None, error_code
        raise

    profile = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(profile, dict) or profile.get("id") != player_id:
        raise HTTPException(
            status_code=502,
            detail=f"PitchAPI returned an invalid player profile for {player_id}.",
        )
    return profile, None


async def run_player_profile_sync_job(
    job_id: str,
    season: str,
    league_keys: list[str],
    database_url,
) -> None:
    job = player_profile_sync_jobs[job_id]
    try:
        initialize_schema(database_url)
        with get_session_factory(database_url)() as session:
            player_ids = get_unsynced_player_profile_ids(
                session, league_keys, season
            )
        job["total_players"] = len(player_ids)

        async with httpx.AsyncClient(timeout=60.0) as client:
            for player_id in player_ids:
                job["current_player"] = player_id
                profile, error_code = await fetch_player_profile(client, player_id)
                with get_session_factory(database_url)() as session:
                    save_player_profile(
                        session, player_id, profile, error_code
                    )

                job["profiles_completed"] += 1
                if profile is None:
                    job["profiles_unavailable"] += 1
                else:
                    job["profiles_found"] += 1
                    if profile.get("position_id") is not None:
                        job["positions_found"] += 1

        job["status"] = "completed"
        job["current_player"] = None
    except HTTPException as exc:
        job["status"] = "failed"
        job["error"] = exc.detail
        logger.warning(
            "Player profile sync job %s failed: %s", job_id, exc.detail
        )
    except SQLAlchemyError:
        job["status"] = "failed"
        job["error"] = "PostgreSQL read or write failed."
        logger.exception(
            "Player profile sync job %s failed while accessing PostgreSQL",
            job_id,
        )
    except ValueError as exc:
        job["status"] = "failed"
        job["error"] = str(exc)
        logger.warning(
            "Player profile sync job %s received invalid profile data: %s",
            job_id,
            exc,
        )
    except Exception:
        job["status"] = "failed"
        job["error"] = "Unexpected player profile sync failure; see backend logs."
        logger.exception("Player profile sync job %s failed unexpectedly", job_id)
    finally:
        global active_player_profile_sync_job
        if active_player_profile_sync_job == job_id:
            active_player_profile_sync_job = None
        player_profile_sync_tasks.pop(job_id, None)


@router.post("/api/players/top-5-leagues/profiles/sync", status_code=202)
async def start_player_profile_sync(
    season: str = Query("2026/2027", pattern=r"^\d{4}/\d{4}$"),
    league: str | None = Query(
        None,
        pattern=DOMESTIC_PATTERN,
    ),
):
    global active_player_profile_sync_job
    selected_leagues = (
        [(league, DOMESTIC_LEAGUES[league])]
        if league
        else list(DOMESTIC_LEAGUES.items())
    )
    league_keys = [league_key for league_key, _ in selected_leagues]
    if active_player_profile_sync_job is not None:
        active_job = player_profile_sync_jobs[active_player_profile_sync_job]
        if (
            active_job["season"] == season
            and active_job["league_keys"] == league_keys
        ):
            return active_job
        raise HTTPException(
            status_code=409,
            detail=(
                "Another player profile sync is running: "
                f"{active_player_profile_sync_job}."
            ),
        )

    database_url = get_database_url()
    try:
        initialize_schema(database_url)
    except SQLAlchemyError as exc:
        logger.exception("Could not initialize PostgreSQL for player profile sync")
        raise HTTPException(
            status_code=503, detail="PostgreSQL is unavailable or the schema failed."
        ) from exc

    job_id = str(uuid4())
    job = {
        "job_id": job_id,
        "season": season,
        "league_keys": league_keys,
        "leagues": [league_config["name"] for _, league_config in selected_leagues],
        "status": "running",
        "current_player": None,
        "total_players": 0,
        "profiles_completed": 0,
        "profiles_found": 0,
        "profiles_unavailable": 0,
        "positions_found": 0,
    }
    player_profile_sync_jobs[job_id] = job
    active_player_profile_sync_job = job_id
    player_profile_sync_tasks[job_id] = asyncio.create_task(
        run_player_profile_sync_job(job_id, season, league_keys, database_url)
    )
    return job


@router.get("/api/players/top-5-leagues/profiles/sync/{job_id}")
async def player_profile_sync_status(job_id: str):
    job = player_profile_sync_jobs.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Player profile sync job not found.")
    return job


async def fetch_match_resource(
    client: httpx.AsyncClient,
    match_id: str,
    endpoint: str,
    optional_error_codes: frozenset[str],
) -> tuple[str, dict, str | None]:
    try:
        payload = await pitchapi_get_rate_limited(
            client, f"/v1/matches/{match_id}{endpoint}"
        )
        return "available", payload, None
    except HTTPException as exc:
        error_code = get_pitchapi_error_code(exc.detail)
        if exc.status_code == 404 and error_code in optional_error_codes:
            return "unavailable", exc.detail, error_code
        raise


async def run_match_sync_job(
    job_id: str,
    season: str,
    selected_leagues: list[tuple[str, dict]],
    database_url,
) -> None:
    job = match_sync_jobs[job_id]
    try:
        initialize_schema(database_url)
        async with httpx.AsyncClient(timeout=90.0) as client:
            for league_key, league in selected_leagues:
                league_config = {**league, "key": league_key}
                job["current_league"] = league["name"]
                matches_payload = await pitchapi_get_rate_limited(
                    client,
                    f"/v1/leagues/{league['id']}/matches",
                    {"season": season, "status": "all"},
                )
                matches = matches_payload.get("data", {}).get("matches", [])
                if not isinstance(matches, list):
                    raise HTTPException(
                        status_code=502,
                        detail=f"PitchAPI returned an invalid match list for {league['name']}.",
                    )
                valid_matches = [
                    match
                    for match in matches
                    if isinstance(match, dict) and match.get("id")
                ]
                with get_session_factory(database_url)() as session:
                    save_league_matches(session, league_config, season, valid_matches)

                played_matches = [
                    match
                    for match in valid_matches
                    if match.get("status") == "finished"
                ]
                job["fixtures_total"] += len(valid_matches)
                job["played_matches"] += len(played_matches)
                job["endpoints_total"] += len(played_matches) * len(
                    MATCH_DATA_ENDPOINTS
                )

                for match in valid_matches:
                    match_id = match["id"]
                    if match.get("status") != "finished":
                        job["completed_matches"] += 1
                        continue

                    job["current_match"] = match_id
                    with get_session_factory(database_url)() as session:
                        saved_endpoints = get_saved_match_endpoints(session, match_id)

                    for endpoint_name, path_suffix, optional_codes in (
                        MATCH_DATA_ENDPOINTS
                    ):
                        job["current_endpoint"] = endpoint_name
                        if endpoint_name in saved_endpoints:
                            job["endpoints_completed"] += 1
                            continue

                        availability, payload, error_code = await fetch_match_resource(
                            client, match_id, path_suffix, optional_codes
                        )
                        with get_session_factory(database_url)() as session:
                            save_match_payload(
                                session,
                                match_id,
                                endpoint_name,
                                availability,
                                payload,
                                error_code,
                            )
                        saved_endpoints.add(endpoint_name)
                        job["endpoints_completed"] += 1
                        if availability == "unavailable":
                            job["unavailable_endpoints"] += 1

                    job["completed_matches"] += 1

        job["status"] = "completed"
        job["current_league"] = None
        job["current_match"] = None
        job["current_endpoint"] = None
    except HTTPException as exc:
        job["status"] = "failed"
        job["error"] = exc.detail
        logger.warning("Match sync job %s failed: %s", job_id, exc.detail)
    except SQLAlchemyError:
        job["status"] = "failed"
        job["error"] = "PostgreSQL read or write failed."
        logger.exception("Match sync job %s failed while accessing PostgreSQL", job_id)
    except ValueError as exc:
        job["status"] = "failed"
        job["error"] = str(exc)
        logger.warning("Match sync job %s received invalid match data: %s", job_id, exc)
    except Exception:
        job["status"] = "failed"
        job["error"] = "Unexpected match sync failure; see backend logs."
        logger.exception("Match sync job %s failed unexpectedly", job_id)
    finally:
        key = (season, tuple(league_key for league_key, _ in selected_leagues))
        active_match_sync_jobs.pop(key, None)
        match_sync_tasks.pop(job_id, None)


@router.post("/api/sync/matches/top-5-leagues", status_code=202)
async def start_match_sync(
    season: str = Query("2026/2027", pattern=r"^\d{4}/\d{4}$"),
    league: str | None = Query(
        None,
        pattern=LEAGUE_PATTERN,
    ),
):
    selected_leagues = (
        [(league, LEAGUES[league])]
        if league
        else list(LEAGUES.items())
    )
    job_key = (season, tuple(league_key for league_key, _ in selected_leagues))
    active_job_id = active_match_sync_jobs.get(job_key)
    if active_job_id:
        return match_sync_jobs[active_job_id]

    database_url = get_database_url()
    try:
        initialize_schema(database_url)
    except SQLAlchemyError as exc:
        logger.exception("Could not initialize PostgreSQL for match sync")
        raise HTTPException(
            status_code=503, detail="PostgreSQL is unavailable or the schema failed."
        ) from exc

    job_id = str(uuid4())
    job = {
        "job_id": job_id,
        "season": season,
        "leagues": [league_config["name"] for _, league_config in selected_leagues],
        "status": "running",
        "current_league": None,
        "current_match": None,
        "current_endpoint": None,
        "fixtures_total": 0,
        "played_matches": 0,
        "completed_matches": 0,
        "endpoints_total": 0,
        "endpoints_completed": 0,
        "unavailable_endpoints": 0,
    }
    match_sync_jobs[job_id] = job
    active_match_sync_jobs[job_key] = job_id
    match_sync_tasks[job_id] = asyncio.create_task(
        run_match_sync_job(job_id, season, selected_leagues, database_url)
    )
    return job


@router.get("/api/sync/matches/top-5-leagues/{job_id}")
async def match_sync_status(job_id: str):
    job = match_sync_jobs.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Match sync job not found.")
    return job
