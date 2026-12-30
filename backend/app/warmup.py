"""Pages lourdes préparées à l'avance : aucun visiteur n'attend leur calcul.

Après le démarrage et après chaque rechargement des données d'analyse, on rejoue en interne
(sans passer par le réseau) les adresses des grandes listes : celles par défaut, plus celles
que le site a réellement demandées (le classement, par exemple, précise ses colonnes)."""

import asyncio
import logging
import threading
from collections import OrderedDict

import httpx
from fastapi import Request

from app.config import DEFAULT_SEASON, TIERS

logger = logging.getLogger(__name__)

# Grandes listes communes à tous les visiteurs ; les fiches, légères, se calculent à la demande.
WARM_PATHS = frozenset({
    "/api/players/top-5-leagues",
    "/api/players/top-5-leagues/ranking",
    "/api/teams/top-5-leagues/season-stats",
    "/api/analysis/home",
    "/api/analysis/players/key-stats",
    "/api/analysis/directory",
    "/api/analysis/scouting/options",
    "/api/analysis/scouting/players",
})
MAX_REMEMBERED = 12
WARM_HOST = "warmup"  # adresse fictive des requêtes internes de préparation

_seen: OrderedDict[str, None] = OrderedDict()
_seen_lock = threading.Lock()
_running = threading.Lock()


def remember(request: Request) -> None:
    """Note une adresse de grande liste demandée par le site, pour la préparer la fois suivante."""
    # Les requêtes de préparation ne comptent pas : elles chasseraient celles du site.
    if request.url.path not in WARM_PATHS or request.url.hostname == WARM_HOST:
        return
    url = request.url.path + (f"?{request.url.query}" if request.url.query else "")
    with _seen_lock:
        _seen[url] = None
        _seen.move_to_end(url)
        while len(_seen) > MAX_REMEMBERED:
            _seen.popitem(last=False)


def default_urls() -> list[str]:
    season = f"season={DEFAULT_SEASON}"
    urls = ["/api/analysis/directory", "/api/analysis/scouting/options",
            "/api/analysis/scouting/players"]
    for tier in TIERS:
        urls += [f"/api/analysis/home?tier={tier}",
                 f"/api/players/top-5-leagues?{season}&tier={tier}",
                 f"/api/teams/top-5-leagues/season-stats?{season}&tier={tier}",
                 f"/api/analysis/players/key-stats?tier={tier}"]
    return urls


async def _fetch_all(urls: list[str]) -> int:
    from app.main import app

    done = 0
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url=f"http://{WARM_HOST}",
                                 headers={"Accept-Encoding": "br, gzip"}, timeout=300) as client:
        for url in urls:  # l'une après l'autre : le serveur reste disponible pour les visiteurs
            try:
                response = await client.get(url)
                done += response.status_code == 200
            except Exception:
                logger.warning("Warm-up failed for %s", url, exc_info=True)
    return done


def warm() -> None:
    """Prépare toutes les grandes listes. Un seul passage à la fois."""
    if not _running.acquire(blocking=False):
        return
    try:
        with _seen_lock:
            remembered = list(_seen)
        urls = list(dict.fromkeys(default_urls() + remembered))
        done = asyncio.run(_fetch_all(urls))
        logger.info("Warm-up: %d/%d pages ready", done, len(urls))
    except Exception:
        logger.warning("Warm-up skipped", exc_info=True)
    finally:
        _running.release()


def warm_soon() -> None:
    threading.Thread(target=warm, name="warm-up", daemon=True).start()
