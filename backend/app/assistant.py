"""Assistant de scouting : un LLM gratuit qui interroge les données FootIQ par des outils.

Le modèle ne connaît pas la base : il appelle des outils (recherche multicritère, fiche joueur,
fiche club, classement par stat) exécutés ici, sur les données déjà chargées en mémoire, puis
rédige sa réponse à partir de leurs résultats. Aucun chiffre ne vient du modèle lui-même.

Fournisseurs gratuits, essayés dans l'ordre (voir PROVIDERS) : Groq, NVIDIA NIM, Cloudflare
Workers AI et OpenRouter (modèles « :free »), chaque modèle ayant son propre quota. Un fournisseur sans clé est ignoré. Un modèle saturé (429) ou en panne est mis de
côté (une heure si c'est son quota du jour) et le suivant prend le relais, au milieu d'une
réponse si besoin : tous parlent le format OpenAI.
"""

import difflib
import json
import logging
import re
import hashlib
import hmac
import threading
import time
from datetime import date
from dataclasses import dataclass, field

import httpx
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.exc import SQLAlchemyError

from app.analysis.catalog import LOWER_IS_BETTER
from app.analysis.data import fold, get_dataset
from app.analysis.report import PLAYER_LABELS, club_report, player_report
from app.analysis.roles import definitions_for
from app.analysis.scouting import GROUPS, _qualities, scout
from app.config import DEFAULT_SEASON, DOMESTIC_LEAGUES, TIERS, get_settings

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/assistant", tags=["assistant"])

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
NVIDIA_URL = "https://integrate.api.nvidia.com/v1/chat/completions"
CLOUDFLARE_URL = "https://api.cloudflare.com/client/v4/accounts/{account}/ai/v1/chat/completions"
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"


@dataclass(frozen=True)
class Provider:
    label: str
    url: str
    key: str  # réglage contenant la clé d'API
    model: str
    extra: dict = field(default_factory=dict)  # paramètres propres au fournisseur
    required: bool = False  # sait imposer un appel d'outil (tool_choice « required »)

    def ready(self, settings) -> bool:
        if not getattr(settings, self.key, ""):
            return False
        return "{account}" not in self.url or bool(getattr(settings, "cloudflare_account_id", ""))

    def endpoint(self, settings) -> str:
        if "{account}" not in self.url:
            return self.url
        return self.url.format(account=settings.cloudflare_account_id)


# Ordre établi par mesures (8-9 décembre 2026) : banc d'essai de 3 appels par modèle, puis
# 3 questions complètes par fournisseur (fiche joueur, comparaison de clubs, question hors base).
#   Groq gpt-oss-120b   1,1 s · 56 tok/s · réponses complètes en 5-10 s (quota 8 000 tokens/min)
#   NVIDIA Nemotron 3.5 Super  1,8 s · 74 tok/s · 13-19 s, très bonne qualité, rapport comparé
#   Cloudflare gpt-oss-120b    3,5 s · 39 tok/s · 6-28 s, réponses plus brèves
#   Groq gpt-oss-20b    2,8 s · 183 tok/s · 2-24 s
#   NVIDIA Nemotron 3 Ultra    fiable au banc d'essai, délai dépassé le lendemain : charge variable
#   OpenRouter Nemotron (3.5 Super, 3 Ultra) : bonne qualité mais 17-98 s, dernier recours
# Écartés : NVIDIA Kimi K3.1 Pro (503), GLM-5.3 Flash et MiniMax M3.1 (délais dépassés),
# Mistral Large 4 (3 tok/s), OpenRouter Gemma 4 (429 permanent), z.ai (lent, saturé).
# Quotas gratuits : Groq 1 000 requêtes, 200 000 tokens/jour et 8 000 tokens/min par modèle ·
# NVIDIA ~40 requêtes/min par modèle, sans plafond journalier publié · Cloudflare 10 000
# « neurons »/jour · OpenRouter 50 requêtes/jour pour tout le compte.
PROVIDERS = [
    Provider("Groq", GROQ_URL, "groq_api_key", "openai/gpt-oss-120b",
             {"reasoning_effort": "low"}, required=True),
    Provider("NVIDIA", NVIDIA_URL, "nvidia_api_key", "nvidia/nemotron-3.5-super-vl-120b-a12b"),
    Provider("Cloudflare", CLOUDFLARE_URL, "cloudflare_api_token", "@cf/openai/gpt-oss-120b"),
    Provider("Groq", GROQ_URL, "groq_api_key", "openai/gpt-oss-20b",
             {"reasoning_effort": "low"}, required=True),
    Provider("NVIDIA", NVIDIA_URL, "nvidia_api_key", "nvidia/nemotron-3-ultra-550b-a55b"),
    Provider("OpenRouter", OPENROUTER_URL, "openrouter_api_key", "nvidia/nemotron-3.5-super-vl:free"),
    Provider("OpenRouter", OPENROUTER_URL, "openrouter_api_key",
             "nvidia/nemotron-3-ultra-550b-a55b:free"),
]
REQUEST_TIMEOUT = 45  # un fournisseur bloqué ne doit pas figer la réponse
# Messages d'un quota journalier épuisé : inutile de réessayer avant longtemps.
_DAILY = re.compile(r"per[ _-]?day|daily|tokens per day|\bTPD\b|\bRPD\b|neurons|free-models-per-day", re.I)
MAX_TOOL_ROUNDS = 5
CACHE_SECONDS = 6 * 3600  # réponses réutilisées pour une question identique (données hebdomadaires)
_answers: dict[str, tuple[float, dict]] = {}  # question normalisée -> (instant, réponse)
# Réponses négatives jamais mises en cache : un échec ponctuel ne doit pas être resservi 6 heures.
_NEGATIVE = re.compile(r"pas (présent|disponible|dans la base|trouv)|introuvable|aucun(e)? (donnée|information|résultat)"
                       r"|indisponible", re.I)
_cooldown: dict[str, float] = {}  # modèle -> instant où il redevient utilisable
_lock = threading.Lock()


# ---------------------------------------------------------------- outils


class ToolError(Exception):
    """Erreur renvoyée au modèle, qui peut corriger son appel."""


FOOT = {"left": "gauche", "right": "droit", "both": "les deux"}


def _money(value: int | None) -> str | None:
    return None if value is None else f"{value / 1_000_000:.1f} M€".replace(".", ",")


def _pick(text: str | None, choices: dict[str, str], what: str) -> str | None:
    """Clé dont le libellé correspond au texte (sans accents ni casse), sinon ToolError."""
    if not text:
        return None
    wanted = fold(text)
    for key, label in choices.items():
        if wanted in (fold(key), fold(label)):
            return key
    close = [key for key, label in choices.items() if wanted in fold(label) or fold(label) in wanted]
    if len(close) == 1:
        return close[0]
    guess = difflib.get_close_matches(wanted, [fold(v) for v in choices.values()], n=1, cutoff=0.75)
    if guess:
        return next(k for k, v in choices.items() if fold(v) == guess[0])
    raise ToolError(f"{what} introuvable : « {text} ». Valeurs possibles : {', '.join(choices.values())}")


def _player_line(r: dict) -> dict:
    line = {
        "id": r["id"], "nom": r["name"], "club": r["team"], "ligue": r["league"],
        "niveau": TIERS[r["tier"]]["short"],
        "poste": r["position_detail"], "age": r["age"], "valeur": _money(r["market_value_eur"]),
        "contrat": (r["contract_until"] or "")[:4] or None,
        "minutes": r["minutes"], "temps_de_jeu_pct": r["playing_time_pct"],
        "role": f"{r['role']} (correspondance {r['role_score']}/100)" if r["role"] else None,
        "role_2": r["second_role"],
        "centiles": {q["label"]: q["pct"] for q in r["qualities"]},
    }
    if r.get("match") is not None:
        line["correspondance"] = r["match"]
    if r.get("similarity") is not None:
        line["similarite"] = r["similarity"]
    return {k: v for k, v in line.items() if v is not None}


def chercher_joueurs(poste: str | None = None, role: str | None = None, role_secondaire: bool = False,
                     qualites: list | None = None, ressemble_a: str | None = None,
                     niveaux: list | str | None = None, championnats: list | str | None = None,
                     age_min: int | None = None, age_max: int | None = None,
                     valeur_min_meur: float | None = None, valeur_max_meur: float | None = None,
                     contrat_max: int | None = None, pied: str | None = None,
                     nationalite: str | None = None, taille_min: int | None = None,
                     temps_de_jeu_min: float = 20, tri: str = "correspondance", limit: int = 10) -> dict:
    ds = get_dataset()
    group = _pick(poste, {g: g for g in GROUPS}, "Poste")
    reference = _resolve(ressemble_a, "player")[0] if ressemble_a else None
    if reference and not group:
        group = reference.group
    if role and not group:
        raise ToolError("Indique le poste pour chercher un rôle.")
    role_key = _pick(role, {n: n for n, _, _ in definitions_for(group)}, "Rôle") if role else None
    wanted: dict[str, float] = {}
    if qualites:
        if not group:
            raise ToolError("Indique le poste pour chercher des qualités.")
        available = {q["key"]: q["label"] for q in _qualities(group)}
        for item in qualites if isinstance(qualites, list) else [qualites]:
            text, minimum = (item.get("qualite"), item.get("centile_min", 70)) if isinstance(item, dict) \
                else (str(item).rsplit(":", 1) + ["70"])[:2]
            wanted[_pick(str(text), available, "Qualité")] = float(minimum)
    split = lambda v: [x.strip() for x in v.split(",")] if isinstance(v, str) else list(v or [])  # noqa: E731
    tiers = [_pick(t, {k: k for k in TIERS if k != "coupe"}, "Niveau") for t in split(niveaux)]
    leagues = [_pick(name, {k: c["name"] for k, c in DOMESTIC_LEAGUES.items()}, "Championnat")
               for name in split(championnats)]
    nationalities = {p.nationality: p.nationality for p in ds.players.values() if p.nationality}
    foot = {"gauche": "left", "droit": "right", "les deux": "both"}.get(fold(pied or ""), pied or None)
    sorts = {"correspondance": "match", "valeur_croissante": "value_asc", "valeur_decroissante": "value_desc",
             "age_croissant": "age_asc", "minutes": "minutes_desc"}
    found = scout(ref=reference.id if reference else None, group=group, role=role_key, role_secondary=role_secondaire,
                  qualities=wanted, tiers=tiers, leagues=leagues, age_min=age_min, age_max=age_max,
                  value_min=None if valeur_min_meur is None else int(valeur_min_meur * 1e6),
                  value_max=None if valeur_max_meur is None else int(valeur_max_meur * 1e6),
                  contract_max=contrat_max, foot=foot if foot in ("left", "right", "both") else None,
                  nationality=_pick(nationalite, nationalities, "Nationalité (en anglais)"),
                  height_min=taille_min, min_playing=temps_de_jeu_min, sort=sorts.get(tri, "match"),
                  limit=max(1, min(int(limit or 10), 15)))
    result = {"total": found["total"], "joueurs": [_player_line(r) for r in found["results"]]}
    if reference:
        result["reference"] = {"id": reference.id, "nom": reference.name}
    return result


# Surnoms et noms français des clubs, vers leur nom dans la base
CLUB_ALIASES = {
    "barca": "Barcelona", "barcelone": "Barcelona", "fc barcelone": "Barcelona",
    "atletico": "Atlético Madrid", "atleti": "Atlético Madrid", "atletico de madrid": "Atlético Madrid",
    "seville": "Sevilla", "valence": "Valencia", "betis": "Real Betis", "bilbao": "Athletic Club",
    "athletic bilbao": "Athletic Club", "la corogne": "Deportivo A Coruña", "majorque": "Mallorca",
    "psg": "Paris Saint-Germain", "paris sg": "Paris Saint-Germain", "om": "Marseille",
    "olympique de marseille": "Marseille", "ol": "Lyon", "olympique lyonnais": "Lyon",
    "asse": "Saint-Étienne", "sainte": "Saint-Étienne", "losc": "Lille", "rcl": "Lens",
    "man city": "Manchester City", "city": "Manchester City", "man united": "Manchester United",
    "man utd": "Manchester United", "united": "Manchester United", "spurs": "Tottenham Hotspur",
    "wolves": "Wolverhampton Wanderers", "west ham": "West Ham United", "west brom": "West Bromwich Albion",
    "qpr": "Queens Park Rangers", "forest": "Nottingham Forest",
    "inter milan": "Inter", "internazionale": "Inter", "ac milan": "Milan", "juve": "Juventus",
    "naples": "Napoli", "as rome": "Roma", "rome": "Roma", "turin": "Torino", "verone": "Hellas Verona",
    "bayern": "Bayern München", "bayern munich": "Bayern München", "munich": "Bayern München",
    "bvb": "Borussia Dortmund", "gladbach": "Borussia Mönchengladbach", "cologne": "1. FC Köln",
    "francfort": "Eintracht Frankfurt", "leipzig": "RB Leipzig", "brême": "Werder Bremen",
    "breme": "Werder Bremen", "hambourg": "Hamburger SV", "hertha": "Hertha BSC",
    "sporting": "Sporting CP", "sporting lisbonne": "Sporting CP", "porto": "FC Porto",
    "bruges": "Club Brugge", "standard": "Standard Liège", "galata": "Galatasaray",
    "fener": "Fenerbahçe", "copenhague": "FC København", "bale": "Basel", "geneve": "Servette",
    "psv": "PSV Eindhoven", "az": "AZ Alkmaar", "rapid vienne": "Rapid Wien", "austria vienne": "Austria Wien",
}
_FILLER = {"fc", "cf", "ac", "as", "sc", "afc", "club", "de", "du", "des", "la", "le", "les", "l", "the", "of"}


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", fold(text))


def _name_score(query: list[str], name: str) -> float:
    """0 si un mot cherché manque dans le nom ; sinon plus c'est proche, plus c'est haut.
    Un mot correspond s'il commence un mot du nom ou s'il en est très proche (faute de frappe)."""
    words = _tokens(name)
    total = 0.0
    for q in query:
        best = 0.0
        for w in words:
            if w.startswith(q):
                best = max(best, 1.0)
            elif len(q) >= 4:
                best = max(best, difflib.SequenceMatcher(None, q, w).ratio())
        if best < 0.8:
            return 0.0
        total += best
    return total / len(query) + (0.5 if " ".join(query) == " ".join(words) else 0)


def _search(text: str) -> tuple[list, list]:
    ds = get_dataset()
    alias = CLUB_ALIASES.get(" ".join(_tokens(text)))
    query = [t for t in _tokens(alias or text) if t not in _FILLER] or _tokens(alias or text)
    if not query:
        return [], []
    clubs = sorted(((s, c) for c in ds.clubs.values() if (s := _name_score(query, c.name))),
                   key=lambda x: -x[0])
    if alias:  # surnom de club reconnu : pas de joueurs aux noms approchants
        return [], [c for _, c in clubs[:4]]
    players = sorted(((s, p) for p in ds.players.values() if (s := _name_score(query, p.name))),
                     key=lambda x: (-x[0], -x[1].minutes))
    return [p for _, p in players[:6]], [c for _, c in clubs[:4]]


# Surnoms qui sont aussi de simples noms de ville : pas assez sûrs pour dire qu'une question
# parle de football (« capitale de l'Italie : Rome ? »).
_CITY_ALIASES = {"rome", "turin", "munich", "naples", "valence", "bale", "geneve", "seville", "cologne",
                 "francfort", "hambourg", "breme", "brême", "copenhague", "bruges", "majorque", "city",
                 "united", "forest", "standard", "sporting"}


def _mentions(text: str) -> list[str]:
    """Clubs et joueurs de la base cités dans une question (nom complet ou surnom de club)."""
    ds = get_dataset()
    flat = " " + " ".join(_tokens(text)) + " "
    found = [name for alias, name in CLUB_ALIASES.items()
             if alias not in _CITY_ALIASES and f" {' '.join(_tokens(alias))} " in flat]
    for club in ds.clubs.values():
        tokens = " ".join(t for t in _tokens(club.name) if t not in _FILLER)
        if len(tokens) >= 4 and f" {tokens} " in flat:
            found.append(club.name)
    for p in ds.players.values():
        name = " ".join(_tokens(p.name))
        if " " in name and len(name) >= 8 and f" {name} " in flat:
            found.append(p.name)
    return list(dict.fromkeys(found))[:5]


def trouver(nom: str) -> dict:
    """Joueurs et clubs correspondant au nom : surnoms (Barça, PSG…), accents, fautes de frappe.
    Plusieurs noms séparés par « et », « , » ou « vs » sont cherchés un par un."""
    parts = [x for x in re.split(r"\s+(?:et|vs|contre|and)\s+|[,/&]", nom or "", flags=re.I) if x.strip()]
    if not parts:
        raise ToolError("Donne un nom.")
    players, clubs = [], []
    for part in parts:
        found_players, found_clubs = _search(part)
        players += [p for p in found_players if p not in players]
        clubs += [c for c in found_clubs if c not in clubs]
    result = {
        "joueurs": [{"id": p.id, "nom": p.name, "club": p.team, "ligue": p.league,
                     "poste": p.position_detail or p.position, "age": p.age} for p in players[:8]],
        "clubs": [{"id": c.id, "nom": c.name, "ligue": c.league} for c in clubs[:6]],
    }
    if not players and not clubs:
        ds = get_dataset()
        names = [c.name for c in ds.clubs.values()] + [p.name for p in ds.players.values() if p.in_cohort]
        close = difflib.get_close_matches(nom, names, n=5, cutoff=0.5)
        result["message"] = ("Aucun résultat. Réessaie avec le nom officiel ou une partie du nom"
                             + (f" ; noms proches : {', '.join(close)}" if close else "") + ".")
    return result


def _resolve(ref: str | None, kind: str):
    """Joueur ou club désigné par son id ou par son nom (surnoms, accents, fautes tolérés).

    Renvoie (entité, homonymes possibles). Si deux joueurs aussi probables portent ce nom
    (deux « Vitinha »), ToolError liste les candidats avec leur id pour que le modèle choisisse."""
    if not ref or not str(ref).strip():
        raise ToolError("Donne un nom ou un id.")
    ref = str(ref).strip()
    ds = get_dataset()
    pool = ds.players if kind == "player" else ds.clubs
    if ref in pool:
        return pool[ref], []
    players, clubs = _search(ref)
    found = players if kind == "player" else clubs
    if not found:
        what = "Joueur" if kind == "player" else "Club"
        raise ToolError(f"{what} introuvable : « {ref} ». Essaie trouver avec une partie du nom.")
    query = [t for t in _tokens(ref) if t not in _FILLER] or _tokens(ref)
    first, others = found[0], found[1:]
    if others:
        same = _name_score(query, others[0].name) >= _name_score(query, first.name)
        # Joueurs : à nom égal, celui qui joue nettement plus (+50 %) est le plus probable ;
        # l'autre est signalé dans la fiche (« homonymes »).
        clear = kind == "player" and first.minutes >= 1.5 * max(others[0].minutes, 1)
        if same and not clear:
            listed = ", ".join(f"{e.name} ({getattr(e, 'team', None) or e.league}, id {e.id})"
                               for e in found[:4])
            raise ToolError(f"Plusieurs correspondances pour « {ref} » : {listed}. Reprends avec l'id.")
    return first, others[:3]


def _homonyms(others: list) -> dict:
    if not others:
        return {}
    return {"homonymes": [f"{e.name} ({getattr(e, 'team', None) or e.league}, id {e.id})" for e in others]}


def _stat_text(s: dict) -> str:
    value = s.get("adjusted") if s.get("adjusted") is not None else s.get("value")
    unit = {"per_90": "/90", "percent": " %", "average": ""}.get(s.get("unit") or "", "")
    text = "—" if value is None else f"{round(value, 2)}{unit}"
    if s.get("season_total") is not None and s.get("unit") == "per_90":
        text += f" ({round(s['season_total'])} au total)"
    if s.get("percentile") is not None:
        text += f", {round(s['percentile'])}e centile"
    return text


def fiche_joueur(nom: str | None = None, id: str | None = None) -> dict:
    player, others = _resolve(nom or id, "player")
    r = player_report(player.id)
    # Résumé : seules les phrases qui apportent du contexte (possession, peu de minutes).
    context = [line for line in r["summary"] if line.startswith(("Contexte", "Attention"))]
    return {k: v for k, v in {
        "id": r["id"], "nom": r["name"], "club": r["team"], "ligue": r["league"],
        "niveau": r["tier_label"], "poste": r["position_detail"] or r["position"],
        "autre_poste": r["secondary_detail"], "age": r["age"], "nationalite": r["nationality"],
        "pied": FOOT.get(r["foot"] or ""), "taille": r["height_cm"], "valeur": _money(r["market_value_eur"]),
        "contrat": r["contract_until"], "matchs": r["matches"], "titularisations": r["starts"],
        "minutes": r["minutes"], "temps_de_jeu_pct": round(r["playing_time_pct"]),
        "buts": r["goals"], "passes_decisives": r["assists"],
        "contexte": context,
        "roles": [f"{a['name']} (correspondance {a['score']}/100) : {a['why']}" for a in r["archetypes"][:3]],
        "stats_cles": {s["label"]: _stat_text(s) for s in r["key_stats"]},
        "forces": [f"{s['label']} : {_stat_text(s)}" for s in r["strengths"]],
        "faiblesses": [f"{s['label']} : {_stat_text(s)}" for s in r["weaknesses"]],
        "profils_proches": [f"{s['name']} ({s.get('team')})" for s in r["similar"][:3]],
        "centiles_face_a": f"{r['cohort_size']} {r['cohort_label']} {r['tier_of']}",
        **_homonyms(others),
    }.items() if v not in (None, [], {})}


def rapport_joueur(nom: str | None = None, comparer_avec: str | None = None, id: str | None = None) -> dict:
    """Fiche du joueur pour rédiger le rapport ; les graphiques sont affichés par l'interface."""
    fiche = fiche_joueur(nom or id)
    if comparer_avec:
        ds = get_dataset()
        other, _ = _resolve(comparer_avec, "player")
        mine = ds.players[fiche["id"]]
        if other.group != mine.group:
            raise ToolError(f"Comparaison impossible : {other.name} ne joue pas au même poste "
                            f"({other.group} contre {mine.group}).")
        theirs = fiche_joueur(other.id)
        fiche["comparaison"] = {k: theirs.get(k) for k in (
            "id", "nom", "club", "ligue", "niveau", "age", "valeur", "minutes", "roles", "stats_cles")}
    fiche["graphiques"] = "affichés sous ta réponse"
    return fiche


def fiche_club(nom: str | None = None, id: str | None = None) -> dict:
    club, others = _resolve(nom or id, "club")
    r = club_report(club.id)
    return {
        "id": r["id"], "nom": r["name"], "ligue": r["league"], "niveau": r["tier_label"],
        "classement": f"{r['rank']}e sur {r['league_size']}", "resume": r["summary"],
        "identite_de_jeu": [a["name"] + " : " + a["why"] for a in r["archetypes"]],
        "style": [f"{s['label']} : {s['percentile']}e centile" + (f" ({s['text']})" if s["text"] else "")
                  for s in r["style"]],
        "forces": [f"{s['label']} : {_stat_text(s)}" for s in r["strengths"]],
        "faiblesses": [f"{s['label']} : {_stat_text(s)}" for s in r["weaknesses"]],
        "joueurs_cles": [f"{p['name']} ({p['position_detail'] or p['position']}, {p['age']} ans, "
                         f"{p['role'] or 'rôle non établi'}, {p['playing_time_pct']} %)"
                         for p in r["key_players"][:6]],
        "meneurs": [f"{x['label']} : {x['name']} ({x['value']}{' ' + x['unit'] if x.get('unit') else ''})"
                    for x in r["leaders"]],
        "clubs_proches": [f"{c['name']} ({c['league']})" for c in r["similar"][:3]],
        **_homonyms(others),
    }


def rapport_club(nom: str | None = None, comparer_avec: str | None = None, id: str | None = None) -> dict:
    """Fiche du club pour rédiger le rapport ; les graphiques sont affichés par l'interface."""
    fiche = fiche_club(nom or id)
    if comparer_avec:
        theirs = fiche_club(comparer_avec)
        fiche["comparaison"] = {k: theirs.get(k) for k in (
            "id", "nom", "ligue", "niveau", "classement", "resume", "identite_de_jeu", "style", "forces",
            "faiblesses")}
    fiche["graphiques"] = "affichés sous ta réponse"
    return fiche


def hors_sujet(raison: str = "") -> dict:
    """Sortie prévue pour les questions sans réponse dans la base : le serveur répond à la place."""
    return {"hors_sujet": True}


def classement(stat: str, mode: str = "par_90", niveau: str | None = None, championnat: str | None = None,
               poste: str | None = None, age_max: int | None = None, limit: int = 10) -> dict:
    """Meilleurs joueurs sur une stat, parmi les joueurs réguliers (au moins 20 % du temps de jeu)."""
    labels = {k: v for k, v in PLAYER_LABELS.items() if k != "minutes_played"}
    key = _pick(stat, labels, "Stat")
    tier = _pick(niveau, {k: k for k in TIERS if k != "coupe"}, "Niveau")
    league = _pick(championnat, {k: c["name"] for k, c in DOMESTIC_LEAGUES.items()}, "Championnat")
    group = _pick(poste, {g: g for g in GROUPS}, "Poste")
    field = "season_total" if mode == "total" else "value"
    rows = []
    for p in get_dataset().players.values():
        value = (p.stats.get(key) or {}).get(field)
        if value is None or not p.in_cohort or (tier and p.tier != tier) \
                or (league and p.league_key != league) or (group and p.group != group) \
                or (age_max and (p.age is None or p.age > age_max)):
            continue
        rows.append((value, p))
    rows.sort(key=lambda x: x[0], reverse=key not in LOWER_IS_BETTER)
    return {"stat": labels[key], "mode": "total saison" if field == "season_total" else "par 90 minutes",
            "joueurs": [{"id": p.id, "nom": p.name, "club": p.team, "ligue": p.league,
                         "poste": p.position_detail or p.position, "age": p.age, "stat": round(v, 2),
                         "minutes": p.minutes}
                        for v, p in rows[:max(1, min(int(limit or 10), 25))]]}


TOOLS = {
    "trouver": trouver, "fiche_joueur": fiche_joueur, "rapport_joueur": rapport_joueur,
    "fiche_club": fiche_club, "rapport_club": rapport_club, "hors_sujet": hors_sujet,
    "chercher_joueurs": chercher_joueurs, "classement": classement,
}

_NOM = {"type": "string", "description": "nom ou id"}


def _tool(name: str, description: str, properties: dict, required: list[str] | None = None) -> dict:
    params = {"type": "object", "properties": properties}
    if required:
        params["required"] = required
    return {"type": "function", "function": {"name": name, "description": description, "parameters": params}}


_LEVEL = {"type": "string", "enum": ["top5", "tremplin", "d2"]}
TOOL_SCHEMAS = [
    _tool("trouver", "Joueurs et clubs dont le nom correspond.", {"nom": {"type": "string"}}, ["nom"]),
    _tool("fiche_joueur", "Fiche d'un joueur : contrat, valeur, temps de jeu, rôles, stats clés, forces, "
          "faiblesses.", {"nom": _NOM}, ["nom"]),
    _tool("fiche_club", "Fiche d'un club : classement, style, forces, faiblesses, joueurs clés.",
          {"nom": _NOM}, ["nom"]),
    _tool("rapport_joueur", "Rapport avec graphiques sur un joueur, en option comparé à un autre du même "
          "poste.", {"nom": _NOM, "comparer_avec": _NOM}, ["nom"]),
    _tool("rapport_club", "Rapport avec graphiques sur un club, en option comparé à un autre.",
          {"nom": _NOM, "comparer_avec": _NOM}, ["nom"]),
    _tool("chercher_joueurs", "Recherche de joueurs : poste, rôle, qualités, profil proche d'un joueur, "
          "filtres.", {
              "poste": {"type": "string", "enum": GROUPS},
              "role": {"type": "string", "description": "ex. Ailier dribbleur"},
              "role_secondaire": {"type": "boolean"},
              "qualites": {"type": "array", "items": {"type": "string"},
                           "description": "libellé:centile_min, ex. Dribbles réussis:80"},
              "ressemble_a": _NOM,
              "niveaux": {"type": "array", "items": _LEVEL},
              "championnats": {"type": "array", "items": {"type": "string"}},
              "age_min": {"type": "integer"}, "age_max": {"type": "integer"},
              "valeur_min_meur": {"type": "number"}, "valeur_max_meur": {"type": "number"},
              "contrat_max": {"type": "integer", "description": "année"},
              "pied": {"type": "string", "enum": ["gauche", "droit"]},
              "nationalite": {"type": "string", "description": "en anglais"},
              "taille_min": {"type": "integer"},
              "temps_de_jeu_min": {"type": "number"},
              "tri": {"type": "string", "enum": ["correspondance", "valeur_croissante",
                                                 "valeur_decroissante", "age_croissant", "minutes"]},
              "limit": {"type": "integer"},
          }),
    _tool("classement", "Meilleurs joueurs sur une stat (buts, xA, tacles…).", {
        "stat": {"type": "string"}, "mode": {"type": "string", "enum": ["par_90", "total"]},
        "niveau": _LEVEL, "championnat": {"type": "string"}, "poste": {"type": "string", "enum": GROUPS},
        "age_max": {"type": "integer"}, "limit": {"type": "integer"},
    }, ["stat"]),
    _tool("hors_sujet", "Question sans lien avec les joueurs, clubs ou stats FootIQ.", {}),
]


def run_tool(name: str, raw_args: str | None) -> tuple[dict, dict]:
    """Exécute un outil. Renvoie (résultat pour le modèle, arguments lus)."""
    try:
        args = json.loads(raw_args or "{}") or {}
    except json.JSONDecodeError:
        return {"erreur": "Arguments JSON invalides."}, {}
    tool = TOOLS.get(name)
    if tool is None:
        return {"erreur": f"Outil inconnu : {name}"}, args
    try:
        return tool(**args), args
    except ToolError as exc:
        return {"erreur": str(exc)}, args
    except (TypeError, ValueError) as exc:
        return {"erreur": f"Paramètre invalide : {exc}"}, args
    except SQLAlchemyError:
        logger.exception("Assistant tool %s failed", name)
        return {"erreur": "Base de données indisponible."}, args
    except Exception:  # noqa: BLE001 - une erreur d'outil ne doit pas casser la conversation
        logger.exception("Assistant tool %s failed", name)
        return {"erreur": "L'outil a échoué."}, args


def system_prompt() -> str:
    leagues = "; ".join(f"{t} = " + ", ".join(c["name"] for c in DOMESTIC_LEAGUES.values() if c["tier"] == t)
                        for t in ("top5", "tremplin", "d2"))
    return f"""Assistant de scouting FootIQ, saison {DEFAULT_SEASON} uniquement. Niveaux : {leagues}.
- RAG strict : chaque fait et chiffre vient des outils, jamais de ta mémoire (palmarès, transferts, entraîneurs, autres saisons…). Info absente des données lues : dis qu'elle n'est pas dans la base.
- Hors sujet (ex. capitale de la France) : appelle hors_sujet. Une question qui cite un joueur ou un club n'est jamais hors sujet.
- Ne décris un joueur ou un club qu'après avoir lu sa fiche ou son rapport ; ils acceptent directement le nom.
- Rapport, graphiques, analyse complète : rapport_joueur ou rapport_club (graphiques affichés sous ta réponse). Comparaison : un seul rapport avec comparer_avec. Plan : rôle et profil, forces, faiblesses, contexte (temps de jeu, contrat, valeur), verdict.
- « Comme X » : chercher_joueurs avec ressemble_a = X. Recherche : 10 à 15 joueurs, garde les meilleurs et justifie (rôle, centiles, âge, valeur, temps de jeu). Sous-coté = bon profil, valeur basse.
- Centile (0-100) = rang face au même poste et au même niveau : « 85e centile », jamais « 85 % » ; un centile de D2 ne vaut pas un centile du top 5. Score de rôle : « correspondance 84/100 ».
- N'ajoute jamais un filtre que la question ne demande pas (poste, âge, niveau, valeur).
- « Que vaut X ? » : son niveau (rôle, forces, faiblesses) et sa valeur marchande.
- Français, concis, noms en gras, listes à puces ; ni tableau ni emoji. Valeurs en M€."""


# ---------------------------------------------------------------- appel du modèle


class Unavailable(Exception):
    """Aucun fournisseur n'a pu répondre."""


def _complete(messages: list[dict], with_tools: bool, force_tool: bool = False) -> tuple[dict, str, int]:
    """Un appel au premier modèle disponible. Renvoie (message, nom du modèle, tokens).

    Les quotas gratuits sont comptés par minute : si tous les modèles sont saturés, on attend
    que le premier se libère (45 s au plus) plutôt que d'échouer."""
    settings = get_settings()
    usable = [p for p in PROVIDERS if p.ready(settings)]
    if not usable:
        raise Unavailable("aucune clé d'API configurée")
    deadline = time.time() + 45
    errors: list[str] = []
    while True:
        for p in usable:
            if _cooldown.get(p.model, 0) > time.time():
                continue
            body = {"model": p.model, "messages": messages, "temperature": 0.3, "max_tokens": 1500,
                    **p.extra}
            if with_tools:
                # Seuls certains fournisseurs savent imposer un appel d'outil ; sinon « auto »
                choice = "required" if force_tool and p.required else "auto"
                body |= {"tools": TOOL_SCHEMAS, "tool_choice": choice}
            try:
                resp = httpx.post(p.endpoint(settings), json=body, timeout=REQUEST_TIMEOUT,
                                  headers={"Authorization": f"Bearer {getattr(settings, p.key)}"})
            except httpx.TimeoutException as exc:
                # Serveur surchargé : inutile de reperdre 45 s à la prochaine question.
                errors.append(f"{p.model} : {type(exc).__name__}")
                _cooldown[p.model] = time.time() + 300
                continue
            except httpx.HTTPError as exc:
                errors.append(f"{p.model} : {type(exc).__name__}")
                _cooldown[p.model] = time.time() + 30
                continue
            data = resp.json() if resp.status_code == 200 else None
            if data and data.get("choices"):
                usage = (data.get("usage") or {}).get("total_tokens", 0)
                return data["choices"][0]["message"], f"{p.label} · {p.model}", usage
            # Certains relais (OpenRouter) renvoient une erreur du fournisseur avec un code 200.
            errors.append(f"{p.model} : HTTP {resp.status_code}")
            logger.warning("Assistant: %s answered %s: %s", p.model, resp.status_code, resp.text[:200])
            _cooldown[p.model] = time.time() + (_pause(resp) if resp.status_code != 200 else 20)
        soonest = min(_cooldown.get(p.model, 0) for p in usable)
        if soonest > deadline:
            raise Unavailable("; ".join(errors[-3:]))
        time.sleep(max(0.5, soonest - time.time()))


def _pause(resp: httpx.Response) -> float:
    """Durée pendant laquelle un modèle est mis de côté après une erreur."""
    if resp.status_code == 429 and _DAILY.search(resp.text):
        return 3600.0  # quota du jour épuisé : on le laisse de côté une heure
    if resp.status_code == 429:
        try:
            return min(float(resp.headers.get("retry-after", 20)) + 0.5, 3600)
        except ValueError:
            return 20.0
    if resp.status_code >= 500:
        return 20.0
    return 5.0  # requête refusée par ce modèle : on essaie le suivant


def _flat(text: str) -> str:
    """Texte comparable : sans accents, espaces insécables ni tirets typographiques."""
    return re.sub(r"\s+", " ", re.sub("[‐-―]", "-", fold(text)))


_EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿️⃣]")


def _tidy(text: str) -> str:
    """Mise en forme commune à tous les modèles : tableaux Markdown changés en listes, emojis
    retirés (certains modèles en mettent malgré la consigne ; le chat les affiche mal)."""
    lines, header, out = text.splitlines(), None, []
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("|") and stripped.endswith("|"):
            cells = [c.strip() for c in stripped.strip("|").split("|")]
            if all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
                continue  # ligne de séparation du tableau
            if header is None:
                header = cells
                continue
            first, rest = cells[0], cells[1:]
            pairs = [f"{h} : {c}" if h else c for h, c in zip(header[1:], rest) if c]
            out.append(f"- {first} — " + " ; ".join(pairs) if first else "- " + " ; ".join(pairs))
            continue
        header = None
        out.append(line)
    return re.sub(r"[ \t]{2,}", " ", _EMOJI.sub("", "\n".join(out))).strip()


def _merge_reports(reports: list[dict]) -> list[dict]:
    """Deux rapports séparés sur deux entités comparables deviennent un seul rapport comparé."""
    if len(reports) != 2 or any(r["compare"] for r in reports) or reports[0]["kind"] != reports[1]["kind"]:
        return reports
    first, second = reports
    if first["kind"] == "player":
        players = get_dataset().players
        a, b = players.get(first["id"]), players.get(second["id"])
        if not a or not b or a.group != b.group:
            return reports
    return [{**first, "compare": second["id"]}]


def _strip_reasoning(text: str | None) -> str:
    return re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()


def answer(history: list[dict]) -> dict:
    messages = [{"role": "system", "content": system_prompt()}] + history
    cited: dict[str, dict] = {}  # entités vues dans les résultats d'outils, pour les liens
    used: set[str] = set()  # entités dont le modèle a ouvert la fiche ou pris comme référence
    reports: list[dict] = []  # rapports à afficher avec leurs graphiques
    steps: list[str] = []
    models: list[str] = []
    grounded = False  # au moins une consultation de la base dans ce tour
    read: set[str] = set()  # entités dont le modèle a lu les données (fiche, rapport, liste de stats)
    checked = False  # la réponse a déjà été renvoyée une fois au modèle pour vérification
    found: list[str] = []  # noms renvoyés par les outils dans ce tour (preuve que des données existent)
    denied = False  # une réponse « pas dans la base » malgré des données a déjà été renvoyée
    tokens = 0
    start = time.time()
    for round_ in range(MAX_TOOL_ROUNDS + 1):
        msg, model, spent = _complete(messages, with_tools=round_ < MAX_TOOL_ROUNDS,
                                      force_tool=round_ == 0)
        tokens += spent
        if model not in models:
            models.append(model)
        calls = msg.get("tool_calls") or []
        if not calls:
            # Garde-fou RAG : une réponse rédigée sans aucune consultation de la base vient des
            # connaissances du modèle, pas de FootIQ. On la remplace par un refus.
            if not grounded:
                return _refusal(models, tokens, start, steps)
            text = _tidy(_strip_reasoning(msg.get("content")))
            if not text:
                # Réponse vide (vu avec Nemotron en relais) : ce modèle est mis de côté et le
                # suivant reprend les mêmes données ; sinon, échec sans décompte ni cache.
                logger.warning("Assistant: empty answer from %s", model)
                _cooldown[model.split(" · ", 1)[-1]] = time.time() + 120
                if round_ < MAX_TOOL_ROUNDS:
                    continue
                raise Unavailable(f"réponse vide de {model}")
            links = _links(cited, used, text)
            # Garde-fou : il parle d'une entité seulement repérée par trouver, sans avoir lu ses
            # données ; ses chiffres viendraient de sa mémoire. On lui fait ouvrir la fiche.
            unread = [e["name"] for e in links if e["id"] not in read]
            if unread and not checked and round_ < MAX_TOOL_ROUNDS:
                checked = True
                steps.append("Vérification : données de " + ", ".join(unread) + " à lire")
                messages.append({"role": "assistant", "content": text})
                messages.append({"role": "user", "content": (
                    "Vérification automatique : ta réponse parle de " + ", ".join(unread)
                    + " sans que tu aies lu leurs données. Ouvre leur fiche ou leur rapport, "
                    "puis réécris toute ta réponse uniquement à partir des données lues.")})
                continue
            # Garde-fou : « pas dans la base » alors que les outils viennent de renvoyer des
            # résultats. Erreur ponctuelle des modèles : on lui remet les données sous les yeux.
            if found and not denied and _NEGATIVE.search(text) and round_ < MAX_TOOL_ROUNDS:
                denied = True
                logger.warning("Assistant: negative answer despite %d results, asking again", len(found))
                steps.append("Vérification : les données existent, nouvelle rédaction")
                messages.append({"role": "assistant", "content": text})
                messages.append({"role": "user", "content": (
                    "Vérification automatique : les outils ont bien renvoyé des résultats ("
                    + ", ".join(found[:5]) + "…). Réponds à la question à partir de ces données.")})
                continue
            logger.info("Assistant: %s, %d tool calls, %d tokens, %.1f s",
                        " > ".join(models), len(steps), tokens, time.time() - start)
            return {"answer": text, "links": links, "steps": steps,
                    "reports": _merge_reports(reports),
                    "model": " > ".join(models), "tokens": tokens,
                    "seconds": round(time.time() - start, 1)}
        messages.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": calls})
        if any(call["function"]["name"] == "hors_sujet" for call in calls):
            cited_names = _mentions(history[-1]["content"])
            if not cited_names:
                return _refusal(models, tokens, start, steps)
            # La question cite la base : refus bloqué, le modèle doit consulter les données.
            for call in calls:
                messages.append({"role": "tool", "tool_call_id": call["id"], "content": json.dumps(
                    {"erreur": "Pas hors sujet : la question cite " + ", ".join(cited_names)
                               + ", présents dans la base. Utilise trouver puis les fiches."},
                    ensure_ascii=False)})
            steps.append("Question liée à la base : " + ", ".join(cited_names))
            continue
        for call in calls:
            name = call["function"]["name"]
            raw_args = call["function"].get("arguments")
            if name == "classement":
                raw_args = _unasked_filters(raw_args, history[-1]["content"])
            result, args = run_tool(name, raw_args)
            grounded = grounded or name in TOOLS
            steps.append(_describe(name, args, result))
            # Entités réellement consultées : ids lus dans les résultats (les outils acceptent aussi
            # un nom), plus le joueur de référence d'une recherche « comme X ».
            used.update(str(row["id"]) for row in (result, result.get("comparaison") or {},
                                                   result.get("reference") or {}) if row.get("id"))
            if name in ("rapport_joueur", "rapport_club") and "erreur" not in result:
                report = {"kind": "player" if name == "rapport_joueur" else "club", "id": result["id"],
                          "compare": (result.get("comparaison") or {}).get("id")}
                if report not in reports:
                    reports.append(report)
            _collect(result, cited)
            if "erreur" not in result:
                found += [str(row.get("nom")) for row in (result, *result.get("joueurs", []),
                                                         *result.get("clubs", [])) if row.get("nom")]
            if name != "trouver" and "erreur" not in result:
                read.update(str(row.get("id")) for row in (
                    result, result.get("comparaison") or {}, *result.get("joueurs", [])) if row.get("id"))
            messages.append({"role": "tool", "tool_call_id": call["id"],
                             "content": json.dumps(result, ensure_ascii=False, separators=(",", ":"))})
    raise Unavailable("trop d'étapes")


REFUSAL = ("Je ne réponds qu'à partir des données FootIQ : joueurs, clubs et statistiques des "
           f"championnats suivis pour la saison {DEFAULT_SEASON}. Cette question sort de ce cadre. "
           "Essaie par exemple : « rapport avec graphiques sur Lens » ou « un ailier de moins de "
           "21 ans en D2 à moins de 2 M€ ».")


def _refusal(models: list[str], tokens: int, start: float, steps: list[str]) -> dict:
    logger.info("Assistant: question hors base refusée")
    return {"answer": REFUSAL, "links": [], "steps": steps, "reports": [], "out_of_scope": True,
            "model": " > ".join(models), "tokens": tokens, "seconds": round(time.time() - start, 1)}


_ASKS_POSITION = re.compile(r"gardien|d[ée]fenseu|lat[ée]ra|piston|arri[eè]re|milieu|meneur|relayeur|"
                            r"sentinelle|num[ée]ro ?(6|8|10)|ailier|attaquant|avant[- ]?centre|pointe", re.I)
_ASKS_AGE = re.compile(r"\d+\s*ans|[âa]ge|jeune|espoir|moins de \d+|u\d{2}", re.I)


def _unasked_filters(raw_args: str | None, question: str) -> str | None:
    """Retire d'un classement les filtres de poste ou d'âge que la question ne demande pas.

    Les modèles en ajoutent d'eux-mêmes (« meilleur passeur » devient « meilleur passeur parmi les
    milieux ») et la réponse devient fausse sans que rien ne le signale."""
    try:
        args = json.loads(raw_args or "{}") or {}
    except json.JSONDecodeError:
        return raw_args
    if args.get("poste") and not _ASKS_POSITION.search(question):
        args.pop("poste")
    if args.get("age_max") and not _ASKS_AGE.search(question):
        args.pop("age_max")
    return json.dumps(args, ensure_ascii=False)


def _describe(name: str, args: dict, result: dict) -> str:
    if "erreur" in result:
        return f"{name} : {result['erreur'][:80]}"
    if name == "trouver":
        return f"Recherche « {args.get('nom')} »"
    if name == "fiche_joueur":
        return f"Fiche de {result.get('nom')}"
    if name == "rapport_club":
        other = (result.get("comparaison") or {}).get("nom")
        return f"Rapport sur {result.get('nom')}" + (f", comparé à {other}" if other else "")
    if name == "rapport_joueur":
        other = (result.get("comparaison") or {}).get("nom")
        return f"Rapport sur {result.get('nom')}" + (f", comparé à {other}" if other else "")
    if name == "fiche_club":
        return f"Fiche de {result.get('nom')}"
    if name == "classement":
        filters = [f"{label} {args[k]}" for k, label in (("poste", "poste"), ("championnat", ""),
                                                          ("niveau", "niveau"), ("age_max", "âge max"))
                   if args.get(k)]
        return (f"Classement : {result.get('stat')} ({result.get('mode')})"
                + (" · " + ", ".join(f.strip() for f in filters) if filters else ""))
    return f"Recherche de joueurs : {result.get('total')} trouvés"


def _links(cited: dict, used: set[str], text: str) -> list[dict]:
    """Entités nommées dans la réponse. Entre homonymes (deux « Vitinha »), on garde celui que le
    modèle a réellement consulté, sinon le premier trouvé."""
    folded = _flat(text)
    by_name: dict[str, list[dict]] = {}
    for entity in cited.values():
        name = _flat(entity["name"])
        if name in folded:
            by_name.setdefault(name, []).append(entity)
    links = []
    for same in by_name.values():
        consulted = [e for e in same if e["id"] in used]
        links.append((consulted or same)[0])
    return links


def _collect(result: dict, cited: dict) -> None:
    ds = get_dataset()
    for row in (result, result.get("comparaison") or {}):
        p = ds.players.get(row.get("id"))
        c = ds.clubs.get(row.get("id"))
        if p:
            cited[p.id] = {"kind": "player", "id": p.id, "name": p.name, "detail": p.team,
                           "image_url": p.image_url}
        elif c:
            cited[c.id] = {"kind": "club", "id": c.id, "name": c.name, "detail": c.league,
                           "image_url": c.image_url}
    for row in result.get("joueurs", []):
        p = ds.players.get(row.get("id"))
        if p:
            cited[p.id] = {"kind": "player", "id": p.id, "name": p.name, "detail": p.team,
                           "image_url": p.image_url}
    for row in result.get("clubs", []):
        c = ds.clubs.get(row.get("id"))
        if c:
            cited[c.id] = {"kind": "club", "id": c.id, "name": c.name, "detail": c.league,
                           "image_url": c.image_url}


# ---------------------------------------------------------------- API


class ChatRequest(BaseModel):
    """Une question seule : pas d'historique, chaque question repart de zéro (pas de contexte
    d'une question précédente qui fausserait la suivante)."""
    question: str = Field(min_length=1, max_length=1500)
    fresh: bool = False  # ignorer le cache (bouton « Relancer »)


# ---------------------------------------------------------------- quota par visiteur

# Questions posées aujourd'hui, par visiteur (empreinte de l'adresse IP, jamais l'adresse
# elle-même). En mémoire : remis à zéro au redémarrage, ce qui suffit pour une démo.
_quota: dict[str, tuple[str, int]] = {}
_quota_lock = threading.Lock()


def _visitor(http: Request) -> str:
    """Empreinte du visiteur. Derrière Cloudflare et Caddy, l'adresse réelle est dans les
    en-têtes ; un en-tête falsifié ne donne au pire que quelques questions de plus."""
    ip = (http.headers.get("cf-connecting-ip")
          or (http.headers.get("x-forwarded-for") or "").split(",")[0].strip()
          or (http.client.host if http.client else ""))
    return hashlib.sha256(f"footiq:{ip}".encode()).hexdigest()[:24]


def _unlimited(http: Request) -> bool:
    settings = get_settings()
    bypass = settings.assistant_bypass_key
    return settings.assistant_daily_limit <= 0 or (
        bool(bypass) and hmac.compare_digest(http.headers.get("x-footiq-key", ""), bypass))


def _remaining(visitor: str) -> int:
    limit = get_settings().assistant_daily_limit
    day, used = _quota.get(visitor, ("", 0))
    return max(0, limit - (used if day == date.today().isoformat() else 0))


def _spend(visitor: str, amount: int) -> bool:
    """Ajoute `amount` aux questions du jour ; refuse (False) si la limite est déjà atteinte.
    Vérification et décompte se font sous le même verrou : deux requêtes simultanées ne
    passent pas toutes les deux."""
    today = date.today().isoformat()
    with _quota_lock:
        if amount > 0 and _remaining(visitor) < amount:
            return False
        day, used = _quota.get(visitor, (today, 0))
        _quota[visitor] = (today, max(0, (used if day == today else 0) + amount))
        if len(_quota) > 50_000:  # visiteurs des jours précédents
            for k in [k for k, (d, _) in _quota.items() if d != today]:
                _quota.pop(k, None)
        return True


@router.get("/status")
def status(http: Request):
    settings = get_settings()
    unlimited = _unlimited(http)
    return {"available": any(p.ready(settings) for p in PROVIDERS),
            "providers": sorted({p.label for p in PROVIDERS if p.ready(settings)}),
            "daily_limit": None if unlimited else settings.assistant_daily_limit,
            "remaining": None if unlimited else _remaining(_visitor(http))}


@router.post("/chat")
def chat(request: ChatRequest, http: Request):
    question = request.question.strip()
    if not question:
        raise HTTPException(status_code=422, detail="Pose une question.")
    # Question déjà traitée récemment : même réponse, sans appel au modèle (et sans décompte).
    key = _flat(question).strip(" ?!.")
    cached = None if request.fresh else _answers.get(key)
    if cached and time.time() - cached[0] < CACHE_SECONDS:
        return {**cached[1], "cached": True, "seconds": 0, "tokens": 0}
    visitor = None if _unlimited(http) else _visitor(http)
    if visitor and not _spend(visitor, 1):
        raise HTTPException(
            status_code=429,
            detail="Tu as utilisé ta question du jour : l'assistant tourne sur des "
                   "services gratuits, limités à une question par visiteur et par jour. "
                   "Reviens demain ! Les exemples proposés restent consultables s'ils "
                   "ont déjà été posés.")
    try:
        with _lock:  # une réponse à la fois : les quotas gratuits sont par minute
            result = answer([{"role": "user", "content": question}])
        if _NEGATIVE.search(result.get("answer", "")):
            _answers.pop(key, None)  # un échec ponctuel ne doit pas être resservi
        else:
            _answers[key] = (time.time(), result)
            while len(_answers) > 200:  # les plus anciennes sortent
                _answers.pop(next(iter(_answers)))
        if visitor:
            result = {**result, "remaining": _remaining(visitor)}
        return result
    except Unavailable as exc:
        if visitor:
            _spend(visitor, -1)  # pas de réponse : la question n'est pas décomptée
        logger.warning("Assistant unavailable: %s", exc)
        raise HTTPException(status_code=503, detail="L'assistant est momentanément indisponible "
                                                    "(quotas gratuits atteints). Réessaie dans une minute.")
    except Exception:
        if visitor:
            _spend(visitor, -1)
        raise
