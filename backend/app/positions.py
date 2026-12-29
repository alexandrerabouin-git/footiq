from collections import Counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Match, MatchPayload


POSITION_CATEGORY_BY_LABEL = {
    "Gardien": "Gardien",
    "Défenseur": "Défenseur",
    "Défenseur central": "Défenseur",
    "Défenseur latéral": "Défenseur",
    "Piston": "Défenseur",
    "Milieu": "Milieu",
    "Milieu latéral": "Milieu",
    "Milieu offensif": "Milieu",
    "Attaquant": "Attaquant",
    "Ailier": "Attaquant",
    "Avant-centre": "Attaquant",
}


# Roles split by side, with their displayed name.
SIDED_ROLES = {
    "Défenseur latéral": "Latéral",
    "Piston": "Piston",
    "Ailier": "Ailier",
    "Milieu latéral": "Milieu",
}

SECONDARY_SHARE = 0.3
SECONDARY_STARTS = 2


def _display_role(role: str, side: str | None) -> str:
    """Displayed name of a role held as a starter."""
    if role == "Milieu":
        return "Milieu central"
    return f"{SIDED_ROLES[role]} {side}" if role in SIDED_ROLES and side else role


def _split_wide_midfielders(line: list[dict], roles: dict[str, str]) -> dict[str, str]:
    """The outer players of a flat midfield of four or more are not central."""
    if len(line) < 4:
        return roles
    ordered = sorted(line, key=lambda player: player["pitch_y"])
    wide = {ordered[0]["player_id"], ordered[-1]["player_id"]}
    return {
        player_id: "Milieu latéral" if role == "Milieu" and player_id in wide else role
        for player_id, role in roles.items()
    }


def _add_secondary(
    positions: dict[str, dict[str, str | None]],
    starts: dict[str, list[tuple[str, str]]],
) -> None:
    """Add a second position held in at least 30% of the starts, and twice."""
    for player_id, position in positions.items():
        position["secondary_label"] = None
        position["secondary_category"] = None
        history = starts.get(player_id, [])
        others = Counter(
            item for item in history if item[0] != position["position_label"]
        )
        if not others:
            continue
        best = max(others.values())
        if best < SECONDARY_STARTS or best < SECONDARY_SHARE * len(history):
            continue
        label, category = next(
            item for item in reversed(history) if others[item] == best
        )
        position["secondary_label"] = label
        position["secondary_category"] = category


def _line_sides(line: list[dict], roles: dict[str, str]) -> dict[str, str]:
    """Side of the wide players of a line; teams attack with their right at y=1."""
    return {
        player["player_id"]: "droit" if player["pitch_y"] > 0.5 else "gauche"
        for player in line
        if roles.get(player["player_id"]) in SIDED_ROLES and player["pitch_y"] != 0.5
    }


def _add_sides(
    positions: dict[str, dict[str, str | None]],
    side_votes: dict[tuple[str, str], list[str]],
) -> None:
    """Complete wide roles with the most frequent side, the latest one if tied."""
    for player_id, position in positions.items():
        role = position["position_label"]
        votes = side_votes.get((player_id, role))
        if role not in SIDED_ROLES or not votes:
            continue
        counts = Counter(votes)
        best = max(counts.values())
        side = next(side for side in reversed(votes) if counts[side] == best)
        position["position_label"] = _display_role(role, side)


def _parse_formation_line_sizes(formation: object) -> list[int]:
    if not isinstance(formation, str):
        return []
    try:
        line_sizes = [int(size) for size in formation.split("-")]
    except ValueError:
        return []

    if (
        len(line_sizes) < 2
        or any(size <= 0 for size in line_sizes[:-1])
        or line_sizes[-1] < 0
        or sum(line_sizes) != 10
    ):
        return []
    return line_sizes


def _formation_line_roles(
    line: list[dict], line_index: int, line_sizes: list[int]
) -> dict[str, str]:
    lateral_order = sorted(line, key=lambda player: player["pitch_y"])
    last_line_index = max(
        index for index, size in enumerate(line_sizes) if size > 0
    )
    has_forward_line = line_sizes[-1] > 0

    if line_index == 0:
        if len(line) == 5:
            edge_label = "Piston"
        elif len(line) == 4:
            edge_label = "Défenseur latéral"
        else:
            return {player["player_id"]: "Défenseur central" for player in line}
        return {
            player["player_id"]: (
                edge_label
                if index in (0, len(lateral_order) - 1)
                else "Défenseur central"
            )
            for index, player in enumerate(lateral_order)
        }

    if line_index == last_line_index and has_forward_line:
        if len(line) < 3:
            return {player["player_id"]: "Avant-centre" for player in line}
        return {
            player["player_id"]: (
                "Ailier"
                if index in (0, len(lateral_order) - 1)
                else "Avant-centre"
            )
            for index, player in enumerate(lateral_order)
        }

    if (
        line_sizes[0] == 5
        and line_index == last_line_index - 1
        and len(line) == 3
        and line_sizes[-1] == 1
    ):
        return {player["player_id"]: "Milieu offensif" for player in line}

    if (
        line_index == last_line_index - 1
        and len(line) == 4
        and line_sizes[-1] == 1
        and (
            (line_sizes[0] == 4 and line_sizes[line_index - 1] == 1)
            or (line_sizes[0] == 5 and line_index == 1)
        )
    ):
        return {player["player_id"]: "Milieu" for player in line}

    if (
        line_index == last_line_index - 1
        and len(line) in (3, 4)
        and line_sizes[-1] == 1
    ):
        return {
            player["player_id"]: (
                "Ailier"
                if index in (0, len(lateral_order) - 1)
                else (
                    "Milieu offensif"
                    if len(line) == 3 or index in (1, len(lateral_order) - 2)
                    else "Milieu"
                )
            )
            for index, player in enumerate(lateral_order)
        }

    if line_sizes[0] == 3 and line_index > 0 and not line_index == last_line_index:
        is_wingback_line = len(line) >= 4 and (
            line_index == 1 or line_sizes[line_index - 1] == 1
        )
        if is_wingback_line:
            inner_label = (
                "Milieu offensif"
                if line_index > 1 and line_sizes[line_index - 1] == 1 and len(line) >= 5
                else "Milieu"
            )
            return {
                player["player_id"]: (
                    "Piston"
                    if index in (0, len(lateral_order) - 1)
                    else inner_label
                )
                for index, player in enumerate(lateral_order)
            }

    if (
        line_index == last_line_index - 1
        and has_forward_line
        and len(line) <= 2
    ):
        label = "Milieu offensif"
    else:
        label = "Milieu"
    return {player["player_id"]: label for player in line}


def _resolve_position_votes(
    starter_votes: dict[str, Counter[str]],
    substitute_votes: dict[str, Counter[str]],
    role_history: dict[str, list[str]],
) -> dict[str, dict[str, str | None]]:
    """Keep the most frequent role; a tie goes to the one played most recently."""
    positions = {}
    for player_id in starter_votes.keys() | substitute_votes.keys():
        votes = starter_votes.get(player_id) or substitute_votes[player_id]
        category_votes: Counter[str] = Counter()
        for label, score in votes.items():
            category = POSITION_CATEGORY_BY_LABEL.get(label)
            if category is not None:
                category_votes[category] += score

        if not category_votes:
            continue
        recent_roles = list(reversed(role_history.get(player_id, [])))
        best_category_score = max(category_votes.values())
        best_categories = [
            category
            for category, score in category_votes.items()
            if score == best_category_score
        ]
        category = next(
            (
                POSITION_CATEGORY_BY_LABEL[role]
                for role in recent_roles
                if POSITION_CATEGORY_BY_LABEL.get(role) in best_categories
            ),
            best_categories[0],
        )

        category_role_votes = {
            label: score
            for label, score in votes.items()
            if POSITION_CATEGORY_BY_LABEL.get(label) == category
        }
        best_role_score = max(category_role_votes.values())
        best_roles = [
            label
            for label, score in category_role_votes.items()
            if score == best_role_score
        ]
        position_label = next(
            (role for role in recent_roles if role in best_roles), best_roles[0]
        )
        positions[player_id] = {
            "position_label": position_label,
            "position_category": category,
        }
    return positions


def get_lineup_positions(
    session: Session,
    league_keys: list[str],
    season: str,
    match_roles: dict[tuple[str, str], tuple[str, bool, str]] | None = None,
) -> dict[str, dict[str, str | None]]:
    """Main position of each player. If `match_roles` is given, it is also filled with the
    role held in each match: (match_id, player_id) -> (role, started, displayed name). A
    starter's role comes from the formation (with his side); a substitute only has a broad
    category."""
    substitute_labels = {
        0: "Gardien",
        1: "Défenseur",
        2: "Milieu",
        3: "Attaquant",
    }
    starter_votes: dict[str, Counter[str]] = {}
    substitute_votes: dict[str, Counter[str]] = {}
    side_votes: dict[tuple[str, str], list[str]] = {}
    starts: dict[str, list[tuple[str, str]]] = {}
    starter_history: dict[str, list[str]] = {}
    substitute_history: dict[str, list[str]] = {}
    lineup_rows = session.execute(
        select(Match.match_date, Match.id, MatchPayload.payload)
        .join(Match, Match.id == MatchPayload.match_id)
        .where(
            Match.league_key.in_(league_keys),
            Match.season == season,
            MatchPayload.endpoint == "lineups",
            MatchPayload.availability == "available",
        )
        .order_by(Match.match_date, Match.id)
    ).all()

    def add_vote(
        votes: dict[str, Counter[str]],
        history: dict[str, list[str]],
        player_id: str,
        label: str,
    ) -> None:
        votes.setdefault(player_id, Counter())[label] += 1
        history.setdefault(player_id, []).append(label)

    for _, match_id, payload in lineup_rows:
        data = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(data, dict):
            continue

        for side_name in ("home", "away"):
            side = data.get(side_name)
            if not isinstance(side, dict):
                continue

            if side.get("confirmed") is True:
                line_sizes = _parse_formation_line_sizes(side.get("formation"))

                starters = side.get("starters")
                positioned_starters = []
                if isinstance(starters, list):
                    for starter in starters:
                        if not isinstance(starter, dict) or not starter.get("player_id"):
                            continue
                        try:
                            pitch_x = float(starter["pitch_x"])
                            pitch_y = float(starter["pitch_y"])
                        except (KeyError, TypeError, ValueError):
                            continue
                        if not 0 <= pitch_x <= 1 or not 0 <= pitch_y <= 1:
                            continue
                        positioned_starters.append(
                            {
                                "player_id": starter["player_id"],
                                "pitch_x": pitch_x,
                                "pitch_y": pitch_y,
                            }
                        )

                if (
                    len(positioned_starters) == 11
                    and line_sizes
                ):
                    goalkeeper = min(
                        positioned_starters,
                        key=lambda player: (
                            player["pitch_x"],
                            abs(player["pitch_y"] - 0.5),
                        ),
                    )
                    add_vote(
                        starter_votes,
                        starter_history,
                        goalkeeper["player_id"],
                        "Gardien",
                    )
                    if match_roles is not None:
                        match_roles[(match_id, goalkeeper["player_id"])] = (
                            "Gardien", True, "Gardien"
                        )
                    outfield_players = sorted(
                        (
                            player
                            for player in positioned_starters
                            if player is not goalkeeper
                        ),
                        key=lambda player: player["pitch_x"],
                    )

                    formation_lines = []
                    offset = 0
                    previous_line_x = None
                    valid_formation_lines = True
                    for line_index, line_size in enumerate(line_sizes):
                        if line_size == 0:
                            continue
                        line = outfield_players[offset : offset + line_size]
                        line_x_values = [player["pitch_x"] for player in line]
                        if (
                            len(line) != line_size
                            or max(line_x_values) - min(line_x_values) > 0.12
                        ):
                            valid_formation_lines = False
                            break
                        line_x = sum(line_x_values) / line_size
                        if (
                            previous_line_x is not None
                            and line_x <= previous_line_x
                        ):
                            valid_formation_lines = False
                            break
                        formation_lines.append((line_index, line))
                        previous_line_x = line_x
                        offset += line_size

                    for line_index, line in (
                        formation_lines if valid_formation_lines else []
                    ):
                        roles = _split_wide_midfielders(
                            line,
                            _formation_line_roles(line, line_index, line_sizes),
                        )
                        sides = _line_sides(line, roles)
                        for player_id, label in roles.items():
                            if match_roles is not None:
                                match_roles[(match_id, player_id)] = (
                                    label, True, _display_role(label, sides.get(player_id))
                                )
                            if player_id in sides:
                                side_votes.setdefault((player_id, label), []).append(
                                    sides[player_id]
                                )
                            starts.setdefault(player_id, []).append(
                                (
                                    _display_role(label, sides.get(player_id)),
                                    POSITION_CATEGORY_BY_LABEL[label],
                                )
                            )
                            add_vote(
                                starter_votes,
                                starter_history,
                                player_id,
                                label,
                            )

            if side.get("confirmed") is not True:
                continue
            substitutes = side.get("subs")
            if not isinstance(substitutes, list):
                continue
            for substitute in substitutes:
                if not isinstance(substitute, dict) or not substitute.get("player_id"):
                    continue
                try:
                    category = int(substitute.get("position_id"))
                except (TypeError, ValueError):
                    continue
                label = substitute_labels.get(category)
                if label is not None:
                    if match_roles is not None:
                        match_roles.setdefault(
                            (match_id, substitute["player_id"]), (label, False, label)
                        )
                    add_vote(
                        substitute_votes,
                        substitute_history,
                        substitute["player_id"],
                        label,
                    )

    role_history = {
        player_id: (
            starter_history[player_id]
            if player_id in starter_votes
            else substitute_history[player_id]
        )
        for player_id in starter_votes.keys() | substitute_votes.keys()
    }
    positions = _resolve_position_votes(starter_votes, substitute_votes, role_history)
    _add_sides(positions, side_votes)
    for player_id, position in positions.items():
        # "Milieu" alone is kept for players who have never started.
        if position["position_label"] == "Milieu" and player_id in starter_votes:
            position["position_label"] = _display_role("Milieu", None)
    _add_secondary(positions, starts)
    return positions
