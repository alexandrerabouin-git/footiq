import asyncio
import logging
import random
import time

import httpx
from fastapi import HTTPException

from app.appearances import has_player_activity
from app.config import get_settings

logger = logging.getLogger(__name__)

MATCH_DATA_ENDPOINTS = (
    ("summary", "", frozenset()),
    ("team_stats", "/stats", frozenset()),
    ("player_stats", "/players", frozenset()),
    ("advanced_team_stats", "/advanced", frozenset({"ANALYTICS_UNAVAILABLE"})),
    (
        "advanced_player_stats",
        "/advanced/players",
        frozenset({"ANALYTICS_UNAVAILABLE"}),
    ),
    (
        "advanced_network",
        "/advanced/network",
        frozenset({"ANALYTICS_UNAVAILABLE"}),
    ),
    ("shots", "/shots", frozenset()),
    ("events", "/events", frozenset()),
    ("lineups", "/lineups", frozenset()),
    ("momentum", "/momentum", frozenset()),
    ("player_halves", "/players/halves", frozenset({"HALVES_UNAVAILABLE"})),
    ("heatmaps", "/heatmaps", frozenset({"ANALYTICS_UNAVAILABLE"})),
)

PITCHAPI_MIN_INTERVAL_SECONDS = 0.5
pitchapi_request_lock = asyncio.Lock()
last_pitchapi_request_at = 0.0


TRANSIENT_STATUS = {500, 502, 503, 504, 520, 521, 522, 523, 524}


async def pitchapi_get_rate_limited(
    client: httpx.AsyncClient, path: str, params: dict | None = None
):
    global last_pitchapi_request_at
    settings = get_settings()

    for attempt in range(6):
        transport_error = None
        async with pitchapi_request_lock:
            elapsed = time.monotonic() - last_pitchapi_request_at
            wait = PITCHAPI_MIN_INTERVAL_SECONDS - elapsed
            if wait > 0:
                await asyncio.sleep(wait)
            try:
                response = await client.get(
                    f"{settings.pitchapi_base_url}{path}",
                    headers={"X-API-KEY": settings.pitchapi_api_key},
                    params=params,
                )
            except httpx.TransportError as exc:
                last_pitchapi_request_at = time.monotonic()
                transport_error = exc
            else:
                last_pitchapi_request_at = time.monotonic()

        if transport_error is not None:
            if attempt == 5:
                logger.warning(
                    "PitchAPI transport failed after %s attempts: %s",
                    attempt + 1,
                    type(transport_error).__name__,
                )
                raise HTTPException(
                    status_code=502,
                    detail="PitchAPI connection failed after retries.",
                ) from transport_error

            retry_delay = min(2**attempt, 30) + random.uniform(0, 0.5)
            logger.warning(
                "PitchAPI transport failed on attempt %s/6; retrying in %.1f seconds (%s).",
                attempt + 1,
                retry_delay,
                type(transport_error).__name__,
            )
            await asyncio.sleep(retry_delay)
            continue

        # Panne passagère du serveur (502, 503, 521…) : on attend puis on réessaie
        if response.status_code in TRANSIENT_STATUS and attempt < 5:
            retry_delay = min(5 * 2**attempt, 90) + random.uniform(0, 1)
            logger.warning(
                "PitchAPI server error %s on attempt %s/6; retrying in %.1f seconds.",
                response.status_code,
                attempt + 1,
                retry_delay,
            )
            await asyncio.sleep(retry_delay)
            continue

        if response.status_code != 429:
            if response.is_error:
                try:
                    detail = response.json()
                except ValueError:
                    detail = {"message": response.text}
                raise HTTPException(status_code=response.status_code, detail=detail)
            return response.json()

        if attempt == 5:
            try:
                detail = response.json()
            except ValueError:
                detail = {"message": response.text}
            raise HTTPException(status_code=429, detail=detail)

        retry_after = response.headers.get("Retry-After")
        try:
            delay = float(retry_after) if retry_after else 2**attempt
        except ValueError:
            delay = 2**attempt
        delay = max(delay, 1.0) + random.uniform(0, 0.5)
        logger.warning(
            "PitchAPI rate limit for %s; retrying in %.1f seconds", path, delay
        )
        await asyncio.sleep(delay)


def extract_players(payload: dict) -> list[dict]:
    rows = payload.get("data", []) if isinstance(payload, dict) else []
    if not isinstance(rows, list):
        return []

    players = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        player = row.get("player")
        if (
            not isinstance(player, dict)
            or not player.get("id")
            or not row.get("team_id")
            or not has_player_activity(row.get("stats"))
        ):
            continue
        players.append(
            {
                "id": player["id"],
                "name": player.get("name"),
                "position_id": player.get("position_id"),
                "image_url": player.get("image_url"),
                "team_id": row.get("team_id"),
            }
        )
    return players


def get_pitchapi_error_code(detail) -> str | None:
    error = detail.get("error") if isinstance(detail, dict) else None
    return error.get("code") if isinstance(error, dict) else None
