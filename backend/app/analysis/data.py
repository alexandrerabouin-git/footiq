"""Données des analyses, chargées depuis PostgreSQL et gardées en mémoire.

Les centiles et la similarité reprennent les règles du site : joueurs comparés
au même poste avec au moins 20 % des minutes de leur club, clubs comparés aux
96 clubs du top 5, valeurs par 90 minutes (par match pour les clubs).
"""

import math
import threading
import time
import unicodedata
from dataclasses import dataclass, field
from datetime import date

from app.analysis.catalog import (
    LOWER_IS_BETTER,
    MIN_PLAYING_TIME,
    POSSESSION_ADJUSTED,
    position_group,
    PLAYER_THEMES,
    TEAM_SUMMARY,
    TEAM_THEMES,
    curate,
)
from app.config import DEFAULT_SEASON, DOMESTIC_LEAGUES

LEAGUE_NAMES = {key: cfg["name"] for key, cfg in DOMESTIC_LEAGUES.items()}
LEAGUE_TIERS = {key: cfg["tier"] for key, cfg in DOMESTIC_LEAGUES.items()}
RELOAD_SECONDS = 15 * 60


def fold(text: str | None) -> str:
    text = unicodedata.normalize("NFD", (text or "").replace("ß", "ss").replace("ø", "o").replace("Ø", "O"))
    return "".join(c for c in text if unicodedata.category(c) != "Mn").lower().strip()


@dataclass
class Player:
    id: str
    name: str
    team: str | None
    league: str | None
    position: str | None
    position_detail: str | None
    age: int | None
    market_value_eur: int | None
    nationality: str | None
    foot: str | None
    height_cm: int | None
    contract_until: str | None
    matches: int
    minutes: int
    playing_time_pct: float
    stats: dict[str, dict]
    percentiles: dict[str, float] = field(default_factory=dict)
    image_url: str | None = None
    team_image_url: str | None = None
    team_id: str | None = None
    secondary_detail: str | None = None
    zones: dict[str, float] = field(default_factory=dict)
    team_possession: float | None = None  # possession moyenne de son équipe, en %
    tier: str = "top5"  # niveau de son championnat : top5, tremplin, d2
    league_key: str | None = None

    @property
    def group(self) -> str | None:
        """Groupe de comparaison des notes (poste précis, sinon grand poste)."""
        return position_group(self.position, self.position_detail)

    @property
    def in_cohort(self) -> bool:
        return self.position is not None and self.playing_time_pct >= MIN_PLAYING_TIME


@dataclass
class Club:
    id: str
    name: str
    league: str
    matches: int
    summary: dict[str, int]
    stats: dict[str, dict]
    percentiles: dict[str, float] = field(default_factory=dict)
    image_url: str | None = None
    tier: str = "top5"
    league_key: str | None = None
    # effectif actuel (même source que la colonne du classement des clubs)
    squad_value: int | None = None  # somme des valeurs marchandes, en euros
    top_value: dict | None = None  # joueur le plus cher : id, name, value


@dataclass
class Dataset:
    season: str
    players: dict[str, Player]
    clubs: dict[str, Club]
    loaded_at: float
    # note FootIQ de chaque match : (match_id, player_id) -> {"rating", "group"}
    match_ratings: dict[tuple[str, str], dict] = field(default_factory=dict)


def _age(dob: str | None) -> int | None:
    if not dob:
        return None
    born = date.fromisoformat(dob[:10])
    today = date.today()
    return today.year - born.year - ((today.month, today.day) < (born.month, born.day))


def _percentiles(values: dict[str, float], lower_is_better: bool) -> dict[str, float]:
    """Centile = (en dessous + égalités / 2) / n × 100, comme sur le site."""
    ordered = sorted(values.values())
    n = len(ordered)
    out = {}
    if not n:
        return out
    import bisect

    for entity_id, v in values.items():
        below = bisect.bisect_left(ordered, v)
        equal = bisect.bisect_right(ordered, v) - below
        p = (below + equal / 2) / n * 100
        out[entity_id] = round(100 - p if lower_is_better else p, 1)
    return out


def club_value(club: Club, key: str) -> float | None:
    if key in TEAM_SUMMARY:
        return club.summary[key] / club.matches if club.matches else None
    stat = club.stats.get(key)
    return stat["value"] if stat else None


def rank_value(p: "Player", key: str) -> float | None:
    """Valeur utilisée pour les centiles : ajustée à la possession pour les stats défensives."""
    s = p.stats.get(key)
    if not s:
        return None
    return s.get("adjusted", s.get("value"))


ZONE_COLUMNS = ("zone_def", "zone_mid", "zone_off", "zone_box", "zone_left", "zone_axis",
                "zone_right", "zone_wide")


def _with_spread(zones: dict[str, float]) -> dict[str, float]:
    """Dispersion : 1 = actions réparties partout, 0 = concentrées dans une seule zone."""
    thirds = [zones[k] for k in ("zone_def", "zone_mid", "zone_off")]
    lanes = [zones[k] for k in ("zone_left", "zone_axis", "zone_right")]
    mix = [t * la for t in thirds for la in lanes]
    zones["zone_spread"] = -sum(m * math.log(m) for m in mix if m > 0) / math.log(9)
    return zones


def _zones_from_marts(session, season: str) -> dict[str, dict[str, float]] | None:
    """Zones calculées par dbt (schéma « analytics ») ; None si dbt n'a jamais tourné."""
    from sqlalchemy import text
    from sqlalchemy.exc import OperationalError, ProgrammingError

    try:
        with session.begin_nested():
            rows = session.execute(
                text(f"select player_id, {', '.join(ZONE_COLUMNS)} "
                     "from analytics.player_zones where season = :season"),
                {"season": season},
            ).all()
    except (ProgrammingError, OperationalError):
        return None
    return {row[0]: _with_spread(dict(zip(ZONE_COLUMNS, row[1:]))) for row in rows}


def player_zones(session, season: str) -> dict[str, dict[str, float]]:
    """Répartition des actions de chaque joueur sur le terrain, cumulée sur la saison.

    Repère des grilles : l'équipe attaque vers x croissant ; y élevé = couloir gauche.
    """
    from_marts = _zones_from_marts(session, season)
    if from_marts is not None:
        return from_marts
    from sqlalchemy import select

    from app.models import Match, MatchPayload

    cells: dict[str, dict[tuple[int, int], float]] = {}
    grid = {"length": 16, "width": 12}
    rows = session.scalars(
        select(MatchPayload.payload).join(Match, Match.id == MatchPayload.match_id)
        .where(Match.season == season, Match.status == "finished",
               Match.league_key.in_(list(DOMESTIC_LEAGUES)),
               MatchPayload.endpoint == "heatmaps", MatchPayload.availability == "available"))
    for payload in rows:
        data = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(data, dict):
            continue
        if isinstance(data.get("grid"), dict):
            grid = data["grid"]
        for row in data.get("players") or []:
            pid = (row.get("player") or {}).get("id") if isinstance(row, dict) else None
            if not pid or not isinstance(row.get("cells"), list):
                continue
            acc = cells.setdefault(pid, {})
            for cell in row["cells"]:
                if isinstance(cell, list) and len(cell) == 3:
                    x, y, a = cell
                    acc[(int(x), int(y))] = acc.get((int(x), int(y)), 0) + a
    L, W = grid.get("length", 16), grid.get("width", 12)
    out = {}
    for pid, acc in cells.items():
        total = sum(acc.values())
        if total < 50:  # trop peu d'actions pour décrire des zones
            continue

        def share(keep):
            return sum(a for (x, y), a in acc.items() if keep(x, y)) / total

        out[pid] = {
            "zone_def": share(lambda x, y: x < L / 3),
            "zone_mid": share(lambda x, y: L / 3 <= x < 2 * L / 3),
            "zone_off": share(lambda x, y: x >= 2 * L / 3),
            "zone_box": share(lambda x, y: x >= L * 0.84 and W * 0.2 <= y < W * 0.8),
            "zone_left": share(lambda x, y: y >= 2 * W / 3),
            "zone_axis": share(lambda x, y: W / 3 <= y < 2 * W / 3),
            "zone_right": share(lambda x, y: y < W / 3),
            "zone_wide": share(lambda x, y: y < W * 0.2 or y >= W * 0.8),
        }
        # dispersion : 1 = actions réparties partout, 0 = concentrées dans une seule zone
        import math

        thirds = [out[pid][k] for k in ("zone_def", "zone_mid", "zone_off")]
        lanes = [out[pid][k] for k in ("zone_left", "zone_axis", "zone_right")]
        mix = [t * la for t in thirds for la in lanes]
        out[pid]["zone_spread"] = -sum(m * math.log(m) for m in mix if m > 0) / math.log(9)
    return out


def build_dataset(session, season: str = DEFAULT_SEASON, before: str | None = None) -> Dataset:
    """`before` (AAAA-MM-JJ) : état de la saison avant cette date, sans les zones (historique)."""
    from app.player_stats import get_top_5_player_season_stats
    from app.squads import load_collection
    from app.team_stats import get_top_5_team_season_stats

    from app.squads import synced_configs

    configs = synced_configs(session, [{**cfg, "key": key} for key, cfg in DOMESTIC_LEAGUES.items()], season)
    collection = load_collection(session, configs, season) or {"players": [], "teams": []}
    roster = {p["id"]: p for p in collection["players"]}
    league_keys = [c["key"] for c in configs]
    ranking = get_top_5_player_season_stats(session, league_keys, season, None, before) or {}
    teams = get_top_5_team_season_stats(session, league_keys, season, before) or {}

    players: dict[str, Player] = {}
    for row in ranking.get("players", []):
        info = roster.get(row["player_id"], {})
        profile = info.get("profile") or {}
        stats = curate(PLAYER_THEMES, row.get("groups", []))
        stats.pop("minutes_played", None)
        league_key = row.get("current_league_key") or row.get("league_key")
        players[row["player_id"]] = Player(
            id=row["player_id"],
            name=row["player_name"],
            team=row.get("team_name"),
            league=LEAGUE_NAMES.get(league_key),
            league_key=league_key,
            tier=LEAGUE_TIERS.get(league_key, "top5"),
            position=info.get("position_category"),
            position_detail=info.get("position_label"),
            age=_age(profile.get("date_of_birth")),
            market_value_eur=profile.get("market_value_eur"),
            nationality=profile.get("nationality"),
            foot=profile.get("preferred_foot"),
            height_cm=profile.get("height_cm"),
            contract_until=profile.get("contract_until"),
            matches=row.get("matches_played") or 0,
            minutes=row.get("minutes_played") or 0,
            playing_time_pct=row.get("playing_time_pct") or 0.0,
            stats=stats,
            image_url=row.get("image_url"),
            team_image_url=row.get("team_image_url"),
            team_id=row.get("team_id"),
            secondary_detail=info.get("secondary_label"),
        )

    # contexte d'équipe : possession moyenne, pour ajuster les stats défensives
    possession = {}
    for row in teams.get("teams", []):
        value = (curate(TEAM_THEMES, row.get("groups", [])).get("possession_pct") or {}).get("value")
        if value:
            possession[row["team_id"]] = value
    for p in players.values():
        p.team_possession = possession.get(p.team_id)
        if p.team_possession and 20 <= p.team_possession <= 80:
            factor = 50 / (100 - p.team_possession)
            for key in POSSESSION_ADJUSTED:
                s = p.stats.get(key)
                if s and s.get("value") is not None:
                    s["adjusted"] = s["value"] * factor

    import bisect

    # Référence : les joueurs du même poste précis ayant au moins 20 % des minutes de leur club
    # (ailiers face aux ailiers, latéraux face aux latéraux…). Un joueur sans poste précis est
    # comparé à tout son grand poste. Les joueurs sous les 20 % sont situés par rapport à cette
    # référence, sans la modifier.
    # Chaque niveau de ligue (top 5, tremplins, D2) a sa propre référence : les centiles du top 5
    # ne sont pas modifiés par l'ajout d'autres ligues.
    for group, tier in {(p.group, p.tier) for p in players.values() if p.group}:
        everyone = [p for p in players.values() if p.group == group and p.tier == tier]
        same_tier = [p for p in players.values() if p.in_cohort and p.tier == tier]
        if group in ("Défenseur", "Milieu", "Attaquant"):  # poste précis inconnu : tout le grand poste
            cohort = [p for p in same_tier if p.position == group]
        else:
            cohort = [p for p in same_tier if p.group == group]
        keys = {k for p in cohort for k in p.stats}
        for key in keys:
            values = {p.id: rank_value(p, key) for p in cohort if rank_value(p, key) is not None}
            ordered = sorted(values.values())
            if not ordered:
                continue
            for p in everyone:
                v = rank_value(p, key)
                if v is None:
                    continue
                below = bisect.bisect_left(ordered, v)
                equal = bisect.bisect_right(ordered, v) - below
                pct = (below + equal / 2) / len(ordered) * 100
                p.percentiles[key] = round(100 - pct if key in LOWER_IS_BETTER else pct, 1)

    for pid, zones in ({} if before else player_zones(session, season)).items():
        if pid in players:
            players[pid].zones = zones

    clubs: dict[str, Club] = {}
    for row in teams.get("teams", []):
        if not row.get("matches_with_scores"):
            continue  # pas encore de match importé
        clubs[row["team_id"]] = Club(
            id=row["team_id"],
            name=row["team_name"],
            league=LEAGUE_NAMES.get(row["league_key"], row["league_key"]),
            league_key=row["league_key"],
            tier=LEAGUE_TIERS.get(row["league_key"], "top5"),
            matches=row.get("matches_with_scores") or 0,
            summary={k: row.get(k) or 0 for k in TEAM_SUMMARY},
            stats=curate(TEAM_THEMES, row.get("groups", [])),
            image_url=row.get("image_url"),
        )
    # valeur de l'effectif : chaque joueur de l'effectif compte pour son club actuel
    for info in roster.values():
        club = clubs.get(info.get("current_team_id") or info.get("team_id") or "")
        value = (info.get("profile") or {}).get("market_value_eur")
        if club is None or not value:
            continue
        club.squad_value = (club.squad_value or 0) + value
        if club.top_value is None or value > club.top_value["value"]:
            club.top_value = {"id": info["id"], "name": info["name"], "value": value}

    keys = set(TEAM_SUMMARY) | {k for c in clubs.values() for k in c.stats}
    for tier in {c.tier for c in clubs.values()}:
        same_tier = [c for c in clubs.values() if c.tier == tier]
        for key in keys:
            values = {c.id: v for c in same_tier if (v := club_value(c, key)) is not None}
            for cid, pct in _percentiles(values, key in LOWER_IS_BETTER).items():
                clubs[cid].percentiles[key] = pct

    ratings: dict[tuple[str, str], dict] = {}
    if before is None:  # un état passé des données n'a pas besoin des notes de match
        from app.analysis.match_ratings import ratings_for

        try:
            ratings = ratings_for(session, season, {p.id: p.group for p in players.values()})
        except Exception:
            import logging

            logging.getLogger(__name__).exception("Match ratings failed")

    return Dataset(season, players, clubs, time.time(), ratings)


_lock = threading.Lock()
_refreshing = threading.Lock()
_reload_requested = threading.Event()
_dataset: Dataset | None = None
# Appelées (sans argument) dès qu'un nouveau jeu de données remplace l'ancien.
after_reload: list = []


def reload_soon() -> None:
    """Les tables dbt viennent d'être reconstruites : recalcul au prochain accès."""
    _reload_requested.set()


def _load() -> Dataset:
    from app.db import get_database_url, get_session_factory, initialize_schema

    url = get_database_url()
    initialize_schema(url)
    with get_session_factory(url)() as session:
        return build_dataset(session)


def _refresh() -> None:
    global _dataset
    _reload_requested.clear()
    try:
        fresh = _load()
        with _lock:
            _dataset = fresh
        for hook in after_reload:
            hook()
    except Exception:
        import logging

        logging.getLogger(__name__).exception("Dataset refresh failed")
    finally:
        _refreshing.release()


def get_dataset() -> Dataset:
    """Données d'analyse en mémoire. Au premier appel, on attend le chargement ; ensuite,
    un jeu périmé (plus de 15 min) reste servi pendant qu'un nouveau se calcule en tâche de
    fond : aucune page n'attend le recalcul."""
    global _dataset
    with _lock:
        if _dataset is None:
            _dataset = _load()
            return _dataset
        stale = _reload_requested.is_set() or time.time() - _dataset.loaded_at > RELOAD_SECONDS
        current = _dataset
    if stale and _refreshing.acquire(blocking=False):
        threading.Thread(target=_refresh, name="dataset-refresh", daemon=True).start()
    return current


def search(items, name: str, limit: int = 5):
    """Recherche par nom, insensible aux accents : exact > début > mot > contient."""
    q = fold(name)
    if not q:
        return []
    scored = []
    for item in items:
        n = fold(item.name)
        if n == q:
            s = 0
        elif n.startswith(q):
            s = 1
        elif any(w.startswith(q) for w in n.split()):
            s = 2
        elif q in n:
            s = 3
        elif len(q) >= 2 and " " not in q and q == "".join(w[0] for w in n.replace("-", " ").split()):
            s = 3
        elif all(any(w.startswith(t) for w in n.split()) for t in q.split()):
            s = 4
        else:
            continue
        scored.append((s, -getattr(item, "minutes", getattr(item, "matches", 0)), item))
    scored.sort(key=lambda x: (x[0], x[1]))
    return [x[2] for x in scored[:limit]]


# Attributs de profil classables comme des stats (clé -> libellé, valeur, unité, plus grand = mieux)
ATTRIBUTES = {
    "_valeur": ("Valeur marchande", lambda p: p.market_value_eur, "€", True),
    "_age": ("Âge", lambda p: p.age, "ans", False),
    "_taille": ("Taille", lambda p: p.height_cm, "cm", True),
    "_minutes": ("Minutes jouées", lambda p: p.minutes, "min", True),
    "_temps_de_jeu": ("Temps de jeu", lambda p: p.playing_time_pct, "% des minutes du club", True),
}


def passes_profile(p: Player, f: dict) -> bool:
    """Filtres de profil issus de la question (pied, nationalité, poste précis, taille, contrat,
    valeur, âge, minutes, seuils sur une stat)."""
    if not f:
        return True
    if f.get("pied") and p.foot != f["pied"]:
        return False
    if f.get("nationalite") and p.nationality not in f["nationalite"]:
        return False
    if f.get("poste_detail") and p.position_detail not in f["poste_detail"]:
        return False
    if f.get("taille_min") and (not p.height_cm or p.height_cm < f["taille_min"]):
        return False
    if f.get("taille_max") and (not p.height_cm or p.height_cm > f["taille_max"]):
        return False
    if f.get("contrat_fin") and not (p.contract_until or "").startswith(str(f["contrat_fin"])):
        return False
    if f.get("valeur_min_eur") and (not p.market_value_eur or p.market_value_eur < f["valeur_min_eur"]):
        return False
    if f.get("valeur_max_eur") and (not p.market_value_eur or p.market_value_eur > f["valeur_max_eur"]):
        return False
    if f.get("age_max") is not None and (p.age is None or p.age > f["age_max"]):
        return False
    if f.get("age_min") is not None and (p.age is None or p.age < f["age_min"]):
        return False
    if f.get("minutes_min") and p.minutes < f["minutes_min"]:
        return False
    if f.get("titulaire") and p.playing_time_pct < 60:
        return False
    for key, minimum, mode in f.get("seuils", []):
        s = p.stats.get(key)
        if not s:
            return False
        v = s["season_total"] if mode == "saison" and s["unit"] == "per_90" else s["value"]
        if v is None or v < minimum:
            return False
    return True


def passes(p: Player, league: str | None = None, max_age: int | None = None,
           min_age: int | None = None, max_value_eur: int | None = None,
           team: str | None = None, position: str | None = None, **_) -> bool:
    if league and fold(league) not in fold(p.league):
        return False
    if team and fold(team) not in fold(p.team):
        return False
    if position and p.position != position:
        return False
    if max_age is not None and (p.age is None or p.age > max_age):
        return False
    if min_age is not None and (p.age is None or p.age < min_age):
        return False
    if max_value_eur is not None and (p.market_value_eur is None or p.market_value_eur > max_value_eur):
        return False
    return True
