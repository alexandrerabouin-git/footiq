"""Match PitchAPI clubs and players with those of another provider by name."""

import re
import unicodedata
from collections import defaultdict
from collections.abc import Callable
from difflib import SequenceMatcher

LETTERS = str.maketrans(
    {"ø": "o", "ł": "l", "đ": "d", "ı": "i", "ß": "ss", "æ": "ae", "ð": "d", "þ": "th"}
)
SUFFIXES = {"jr", "junior", "ii", "iii"}


def normalize(name: str) -> str:
    text = (name or "").lower().translate(LETTERS)
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", text.replace("'", "")).split())


def _tokens(name: str) -> set[str]:
    tokens = set(normalize(name).split())
    return tokens - SUFFIXES or tokens


def _same(a: str, b: str) -> bool:
    return normalize(a) == normalize(b)


def same_words(a: str, b: str) -> bool:
    return _tokens(a) == _tokens(b)


def _contained(a: str, b: str) -> bool:
    short, long = sorted((_tokens(a), _tokens(b)), key=len)
    return bool(short) and short <= long and max(map(len, short)) >= 4


def _initial_and_last(a: str, b: str) -> bool:
    x, y = normalize(a).split(), normalize(b).split()
    return len(x) > 1 and len(y) > 1 and x[-1] == y[-1] and x[0][0] == y[0][0]


def _similar(a: str, b: str) -> bool:
    return SequenceMatcher(None, normalize(a), normalize(b)).ratio() >= 0.85


# From the strictest rule to the loosest one.
RULES: tuple[Callable[[str, str], bool], ...] = (
    _same,
    same_words,
    _contained,
    _initial_and_last,
    _similar,
)


def match_squad(
    players: list[dict], candidates: list[dict], rules=RULES
) -> dict[str, dict]:
    """Pair players one to one; anything ambiguous is left unmatched."""
    matched: dict[str, dict] = {}
    players, candidates = list(players), list(candidates)
    for rule in rules:
        options: dict[str, list[dict]] = {}
        claims: dict[object, int] = defaultdict(int)
        for player in players:
            found = [item for item in candidates if rule(player["name"], item["name"])]
            options[player["id"]] = found
            for item in found:
                claims[item["id"]] += 1
        for player_id, found in options.items():
            if len(found) == 1 and claims[found[0]["id"]] == 1:
                matched[player_id] = found[0]
        used = {item["id"] for item in matched.values()}
        players = [player for player in players if player["id"] not in matched]
        candidates = [item for item in candidates if item["id"] not in used]
    return matched


def match_teams(
    squads: dict[str, list[str]], candidates: dict[int, list[str]]
) -> dict[str, int]:
    """Pair clubs of one league by the number of players they share."""
    names = {key: {normalize(name) for name in squad} for key, squad in squads.items()}
    others = {
        key: {normalize(name) for name in squad} for key, squad in candidates.items()
    }
    pairs = sorted(
        (
            (len(squad & other), team_id, candidate_id)
            for team_id, squad in names.items()
            for candidate_id, other in others.items()
        ),
        key=lambda pair: -pair[0],
    )
    result: dict[str, int] = {}
    for shared, team_id, candidate_id in pairs:
        if shared < 5 or team_id in result or candidate_id in result.values():
            continue
        result[team_id] = candidate_id
    return result
