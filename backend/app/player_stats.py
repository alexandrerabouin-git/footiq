from sqlalchemy import or_, select, text
from sqlalchemy.exc import OperationalError, ProgrammingError
from sqlalchemy.orm import Session

from app.appearances import get_latest_player_appearances, has_player_activity
from app.clubs import get_current_clubs
from app.labels import strip_per_match_suffix
from app.config import CUP_LEAGUES
from app.models import Match, MatchPayload, Player, Team, TeamPlayer

# Stats ignorées : la note de match, retirée par PitchAPI le 21/12/2026 (données jugées peu fiables)
DROPPED_STATS = frozenset({"rating_title"})


def get_player_season_stats(
    session: Session, player_id: str, season: str
) -> dict | None:
    player = session.get(Player, player_id)
    if player is None:
        return None

    # Only the matches of the player's clubs can mention the player.
    team_ids = set(
        session.scalars(
            select(TeamPlayer.team_id).where(
                TeamPlayer.player_id == player_id, TeamPlayer.season == season
            )
        )
    )
    team_ids.update(
        get_latest_player_appearances(session, season)
        .get(player_id, {})
        .get("team_ids", ())
    )
    match_rows = session.execute(
        select(Match.id, MatchPayload.endpoint, MatchPayload.payload)
        .join(Match, Match.id == MatchPayload.match_id)
        .where(
            Match.season == season,
            or_(
                Match.home_team_id.in_(team_ids), Match.away_team_id.in_(team_ids)
            ),
            Match.league_key.not_in(CUP_LEAGUES),
            Match.status == "finished",
            MatchPayload.endpoint.in_(
                (
                    "player_stats",
                    "advanced_player_stats",
                    "heatmaps",
                    "lineups",
                )
            ),
            MatchPayload.availability == "available",
        )
    ).all()
    appearances: set[str] = set()
    starts: set[str] = set()
    grouped_stats: dict[str, dict] = {}
    minutes_by_match: dict[str, float] = {}
    heatmap_cells: dict[tuple[int, int], int] = {}
    heatmap_actions = 0
    heatmap_match_ids: set[str] = set()
    heatmap_grid: dict[str, object] | None = None
    average_stat_keys = {
        "pass_accuracy",
        "claim_rate",
        "launch_pct",
        "distribution_accuracy",
        "conversion_rate",
        "xg_per_shot",
    }
    advanced_groups = {
        "possession_value": "Valeur de possession",
        "passing": "Passes avancées",
        "carrying": "Conduite de balle",
        "creation": "Création",
        "defending": "Défense avancée",
        "goalkeeping": "Gardien (avancé)",
    }

    def is_number(value: object) -> bool:
        return isinstance(value, (int, float)) and not isinstance(value, bool)

    def record_minutes(match_id: str, minutes: object, primary: bool = False) -> None:
        if not is_number(minutes) or minutes <= 0:
            return
        if primary or match_id not in minutes_by_match:
            minutes_by_match[match_id] = float(minutes)

    def add_stat(
        group_key: str,
        group_label: str,
        stat_key: str,
        stat_label: str,
        value: int | float,
        aggregation: str = "sum",
        total: int | float | None = None,
        weight: int | float = 1,
    ) -> None:
        group_data = grouped_stats.setdefault(
            group_key, {"label": group_label, "stats": {}}
        )
        aggregate = group_data["stats"].setdefault(
            stat_key,
            {
                "key": stat_key,
                "label": strip_per_match_suffix(stat_label),
                "sum": 0.0,
                "total": 0.0,
                "count": 0.0,
                "aggregation": aggregation,
            },
        )
        if aggregation == "fraction":
            aggregate["aggregation"] = aggregation
            aggregate["sum"] += value
            aggregate["total"] += total or 0
        elif aggregation == "average":
            aggregate["aggregation"] = aggregation
            aggregate["sum"] += value * weight
            aggregate["count"] += weight
        else:
            aggregate["sum"] += value

    for match_id, endpoint, payload in match_rows:
        data = payload.get("data") if isinstance(payload, dict) else None
        if endpoint == "player_stats":
            if not isinstance(data, list):
                continue
            player_row = next(
                (
                    row
                    for row in data
                    if isinstance(row, dict)
                    and isinstance(row.get("player"), dict)
                    and row["player"].get("id") == player_id
                ),
                None,
            )
            if player_row is None:
                continue

            stats = player_row.get("stats")
            if has_player_activity(stats):
                appearances.add(match_id)
            if not isinstance(stats, list):
                continue

            for group in stats:
                if not isinstance(group, dict):
                    continue
                group_key = group.get("key")
                group_stats = group.get("stats")
                if not isinstance(group_key, str) or not isinstance(group_stats, dict):
                    continue

                for label, item in group_stats.items():
                    if not isinstance(item, dict) or not isinstance(label, str):
                        continue
                    stat_key = item.get("key")
                    details = item.get("stat")
                    if (
                        stat_key in DROPPED_STATS
                        or not isinstance(stat_key, str)
                        or not isinstance(details, dict)
                    ):
                        continue
                    value = details.get("value")
                    total = details.get("total")
                    stat_type = details.get("type")
                    if not is_number(value):
                        continue
                    if stat_key == "minutes_played":
                        record_minutes(match_id, value, primary=True)

                    is_fraction = (
                        isinstance(stat_type, str)
                        and "fraction" in stat_type.lower()
                        and is_number(total)
                    )
                    aggregation = (
                        "fraction"
                        if is_fraction
                        else "average"
                        if stat_key in average_stat_keys or stat_key.startswith("avg_")
                        else "sum"
                    )
                    add_stat(
                        group_key,
                        group.get("title")
                        if isinstance(group.get("title"), str)
                        else group_key,
                        stat_key,
                        label,
                        value,
                        aggregation,
                        total if is_fraction else None,
                    )

        elif endpoint == "advanced_player_stats" and isinstance(data, dict):
            players = data.get("players")
            if not isinstance(players, list):
                continue
            player_row = next(
                (
                    row
                    for row in players
                    if isinstance(row, dict)
                    and isinstance(row.get("player"), dict)
                    and row["player"].get("id") == player_id
                ),
                None,
            )
            if player_row is None:
                continue

            minutes = player_row.get("minutes_played")
            actions = player_row.get("actions")
            if is_number(minutes):
                record_minutes(match_id, minutes)
                if minutes > 0:
                    appearances.add(match_id)
            if is_number(actions):
                if actions > 0:
                    appearances.add(match_id)
                add_stat(
                    "advanced_actions",
                    "Actions",
                    "actions",
                    "actions",
                    actions,
                )

            average_weights = {
                ("passing", "pass_accuracy"): "passes",
                ("goalkeeping", "claim_rate"): "claims",
                ("goalkeeping", "launch_pct"): "distributions",
                ("goalkeeping", "avg_pass_length"): "distributions",
                ("goalkeeping", "distribution_accuracy"): "distributions",
            }
            for advanced_key, group_label in advanced_groups.items():
                values = player_row.get(advanced_key)
                if not isinstance(values, dict):
                    continue
                for stat_key, value in values.items():
                    if stat_key == "sca_breakdown" and isinstance(value, dict):
                        for breakdown_key, breakdown_value in value.items():
                            if is_number(breakdown_value):
                                add_stat(
                                    "advanced_creation_breakdown",
                                    "Décomposition des actions créées",
                                    breakdown_key,
                                    breakdown_key,
                                    breakdown_value,
                                )
                        continue
                    if not isinstance(stat_key, str) or not is_number(value):
                        continue
                    weight_key = average_weights.get((advanced_key, stat_key))
                    weight_value = values.get(weight_key) if weight_key else None
                    weight = (
                        weight_value
                        if is_number(weight_value) and weight_value > 0
                        else 1
                    )
                    aggregation = (
                        "average"
                        if (advanced_key, stat_key) in average_weights
                        or stat_key.startswith("avg_")
                        else "sum"
                    )
                    add_stat(
                        f"advanced_{advanced_key}",
                        group_label,
                        stat_key,
                        stat_key,
                        value,
                        aggregation,
                        weight=weight,
                    )

        elif endpoint == "heatmaps" and isinstance(data, dict):
            players = data.get("players")
            if not isinstance(players, list):
                continue
            player_row = next(
                (
                    row
                    for row in players
                    if isinstance(row, dict)
                    and isinstance(row.get("player"), dict)
                    and row["player"].get("id") == player_id
                ),
                None,
            )
            if player_row is None:
                continue
            heatmap_match_ids.add(match_id)
            grid = data.get("grid")
            if isinstance(grid, dict):
                heatmap_grid = grid
            cells = player_row.get("cells")
            match_cell_actions = 0
            if isinstance(cells, list):
                for cell in cells:
                    if (
                        not isinstance(cell, list)
                        or len(cell) != 3
                        or not all(is_number(value) for value in cell)
                    ):
                        continue
                    x, y, actions = cell
                    x_cell, y_cell = int(x), int(y)
                    cell_actions = int(actions)
                    heatmap_cells[(x_cell, y_cell)] = (
                        heatmap_cells.get((x_cell, y_cell), 0) + cell_actions
                    )
                    match_cell_actions += cell_actions
            row_actions = player_row.get("actions")
            heatmap_actions += (
                int(row_actions) if is_number(row_actions) else match_cell_actions
            )

        elif isinstance(data, dict):
            for side_name in ("home", "away"):
                side = data.get(side_name)
                if not isinstance(side, dict) or side.get("confirmed") is not True:
                    continue
                starters = side.get("starters")
                if isinstance(starters, list) and any(
                    isinstance(starter, dict)
                    and starter.get("player_id") == player_id
                    for starter in starters
                ):
                    starts.add(match_id)

    total_minutes = sum(minutes_by_match.values())
    groups = []
    primary_metric_values: dict[str, float] = {}
    advanced_metric_values: dict[str, float] = {}
    primary_totals: dict[str, float | None] = {}
    advanced_totals: dict[str, float | None] = {}
    for group_key, group_data in grouped_stats.items():
        stats_output = []
        for aggregate in group_data["stats"].values():
            aggregation = aggregate["aggregation"]
            stat_key = aggregate["key"]
            if stat_key == "minutes_played":
                value = aggregate["sum"]
                unit = "total"
            elif aggregation == "average":
                value = (
                    aggregate["sum"] / aggregate["count"]
                    if aggregate["count"]
                    else 0
                )
                unit = (
                    "percent"
                    if stat_key.endswith(("_pct", "_accuracy", "_rate"))
                    or stat_key
                    in {"pass_accuracy", "claim_rate", "launch_pct"}
                    else "average"
                )
            elif total_minutes > 0:
                value = aggregate["sum"] * 90 / total_minutes
                unit = "per_90"
            else:
                continue
            rounded_value = round(value, 2)
            season_total = round(aggregate["sum"], 2) if unit == "per_90" else None
            if aggregation == "fraction":
                total = round(aggregate["total"] * 90 / total_minutes, 2)
                percentage = (
                    round(100 * aggregate["sum"] / aggregate["total"], 2)
                    if aggregate["total"]
                    else None
                )
                unit = "per_90"
            else:
                total = None
                percentage = None
            stats_output.append(
                {
                    "key": stat_key,
                    "label": aggregate["label"],
                    "aggregation": aggregation,
                    "unit": unit,
                    "value": rounded_value,
                    "total": total,
                    "percentage": percentage,
                    "season_total": season_total,
                }
            )
            if group_key == "top_stats":
                primary_metric_values[aggregate["key"]] = rounded_value
                primary_totals[aggregate["key"]] = season_total
            elif group_key.startswith("advanced_"):
                advanced_metric_values.setdefault(aggregate["key"], rounded_value)
                advanced_totals.setdefault(aggregate["key"], season_total)
        groups.append(
            {
                "key": group_key,
                "label": group_data["label"],
                "stats": stats_output,
            }
        )

    heatmap_minutes = sum(
        minutes_by_match.get(match_id, 0) for match_id in heatmap_match_ids
    )
    heatmap = (
        {
            "length": heatmap_grid.get("length", 16) if heatmap_grid else 16,
            "width": heatmap_grid.get("width", 12) if heatmap_grid else 12,
            "frame": heatmap_grid.get("frame", "acting_ltr")
            if heatmap_grid
            else "acting_ltr",
            "actions": round(heatmap_actions * 90 / heatmap_minutes, 2),
            "matches": len(heatmap_match_ids),
            "cells": [
                {
                    "x": x,
                    "y": y,
                    "actions": round(actions * 90 / heatmap_minutes, 2),
                }
                for (x, y), actions in sorted(heatmap_cells.items())
            ],
        }
        if heatmap_match_ids and heatmap_minutes > 0
        else None
    )
    return {
        "player_id": player_id,
        "player_name": player.name,
        "season": season,
        "matches_played": len(appearances),
        "starts": len(starts),
        "minutes_played": primary_metric_values.get(
            "minutes_played", round(total_minutes, 2)
        ),
        "goals": primary_metric_values.get("goals", advanced_metric_values.get("goals", 0)),
        "assists": primary_metric_values.get(
            "assists", advanced_metric_values.get("assists", 0)
        ),
        "goals_total": primary_totals.get("goals", advanced_totals.get("goals", 0)),
        "assists_total": primary_totals.get(
            "assists", advanced_totals.get("assists", 0)
        ),
        "groups": groups,
        "heatmap": heatmap,
    }


def tier_playing_time(appearance: dict, tier_minutes: float) -> dict:
    """Minutes and playing time counted on the same matches as the per-90 stats.

    The appearance covers every domestic league; a player who joined (or left) the tier
    during the season keeps only the share of his minutes played in it. Otherwise one
    substitute appearance (17 min, 1 goal) passed the playing-time filter at 5 goals/90.
    """
    all_minutes = appearance.get("minutes_played") or 0
    pct = appearance.get("playing_time_pct")
    minutes = min(round(tier_minutes), all_minutes) if all_minutes else round(tier_minutes)
    if pct is not None and all_minutes:
        pct = round(pct * minutes / all_minutes, 1)
    return {"minutes_played": minutes, "playing_time_pct": pct}


MARTS_QUERY = text(
    """
    with stats as (
        select player_id, group_key, stat_key,
               min(first_key) as first_key, min(first_text) as first_text,
               sum(value_sum) as value_sum, sum(total_sum) as total_sum,
               sum(weight_sum) as weight_sum
        from analytics.player_season_stats
        where season = :season and league_key = any(:leagues)
        group by 1, 2, 3
    ),
    groups as (
        select player_id, group_key,
               min(group_first_key) as first_key, min(group_first_text) as first_text
        from analytics.player_season_stats
        where season = :season and league_key = any(:leagues)
        group by 1, 2
    ),
    group_stats as (
        select s.player_id, s.group_key, g.first_key as group_key_order,
               split_part(g.first_text, chr(1), 2) as group_label,
               jsonb_agg(jsonb_build_array(
                   s.stat_key, split_part(s.first_text, chr(1), 3),
                   split_part(s.first_text, chr(1), 2),
                   s.value_sum, s.total_sum, s.weight_sum) order by s.first_key) as stats
        from stats s
        join groups g using (player_id, group_key)
        group by 1, 2, 3, 4
    ),
    by_player as (
        select player_id,
               jsonb_agg(jsonb_build_array(group_key, group_label, stats)
                         order by group_key_order) as groups
        from group_stats
        group by 1
    ),
    seasons as (
        select player_id, sum(appearances)::int as appearances,
               sum(total_minutes)::float8 as total_minutes
        from analytics.player_season
        where season = :season and league_key = any(:leagues)
        group by 1
    ),
    latest as (
        select distinct on (player_id) player_id, league_key, latest_team_id
        from analytics.player_season
        where season = :season and league_key = any(:leagues)
        order by player_id, latest_seq desc
    )
    select s.player_id, s.appearances, s.total_minutes, l.league_key, l.latest_team_id,
           coalesce(b.groups, '[]'::jsonb) as groups
    from seasons s
    join latest l using (player_id)
    left join by_player b using (player_id)
    where s.appearances > 0
    """
)


def _player_data_from_marts(
    session: Session, league_keys: list[str], season: str
) -> dict[str, dict] | None:
    """Season aggregates computed by dbt (schema « analytics »), limited to ``league_keys``,
    in the shape built by the legacy loop below. None when the tables do not exist yet."""
    try:
        with session.begin_nested():
            rows = session.execute(
                MARTS_QUERY, {"season": season, "leagues": list(league_keys)}
            ).all()
    except (ProgrammingError, OperationalError):
        return None
    player_data: dict[str, dict] = {}
    for player_id, appearances, minutes, league_key, team_id, groups in rows:
        player_data[player_id] = {
            "appearances": appearances,
            "total_minutes": float(minutes),
            "latest": (None, {"league_key": league_key, "team_id": team_id}),
            "groups": {
                group_key: {
                    "label": group_label,
                    "stats": {
                        key: {"key": key, "label": label, "aggregation": aggregation,
                              "sum": value_sum, "total": total_sum, "count": weight_sum}
                        for key, label, aggregation, value_sum, total_sum, weight_sum in stats
                    },
                }
                for group_key, group_label, stats in groups
            },
        }
    return player_data


def get_top_5_player_season_stats(
    session: Session,
    league_keys: list[str],
    season: str,
    stat_keys: frozenset[str] | None = None,
    before: str | None = None,
    use_marts: bool = True,
) -> dict:
    """Season stats of every player, limited to ``stat_keys`` when given.

    Reads the dbt tables (fast, light) when they exist. ``before`` (YYYY-MM-DD) keeps only
    earlier matches (past state of the data): computed from the raw payloads."""
    if use_marts and before is None:
        player_data = _player_data_from_marts(session, league_keys, season)
        if player_data is not None:
            return _season_output(session, season, stat_keys, player_data)
    return _season_output(
        session, season, stat_keys,
        _player_data_from_payloads(session, league_keys, season, before),
    )


def _player_data_from_payloads(
    session: Session, league_keys: list[str], season: str, before: str | None
) -> dict[str, dict]:
    """Legacy computation from the raw JSON payloads (kept for ``before``)."""
    match_rows = session.execute(
        select(
            Match.id,
            Match.league_key,
            Match.match_date,
            Match.time_utc,
            MatchPayload.endpoint,
            MatchPayload.payload,
        )
        .join(Match, Match.id == MatchPayload.match_id)
        .where(
            Match.league_key.in_(league_keys),
            Match.season == season,
            Match.status == "finished",
            Match.match_date < (before or "9999"),
            MatchPayload.endpoint.in_(("player_stats", "advanced_player_stats")),
            MatchPayload.availability == "available",
        )
        .order_by(Match.match_date, Match.time_utc, Match.id, MatchPayload.endpoint)
    ).all()
    player_data: dict[str, dict] = {}
    average_stat_keys = {
        "pass_accuracy",
        "claim_rate",
        "launch_pct",
        "distribution_accuracy",
        "avg_pass_length",
        "conversion_rate",
        "xg_per_shot",
        "minutes_played",
    }
    advanced_average_weights = {
        ("passing", "pass_accuracy"): "passes",
        ("goalkeeping", "claim_rate"): "claims",
        ("goalkeeping", "launch_pct"): "distributions",
        ("goalkeeping", "avg_pass_length"): "distributions",
        ("goalkeeping", "distribution_accuracy"): "distributions",
    }

    def is_number(value: object) -> bool:
        return isinstance(value, (int, float)) and not isinstance(value, bool)

    def get_player_data(player_id: str) -> dict:
        return player_data.setdefault(
            player_id,
            {
                "appearances": set(),
                "minutes_by_match": {},
                "latest": None,
                "groups": {},
            },
        )

    def record_minutes(
        row: dict, match_id: str, minutes: object, primary: bool = False
    ) -> None:
        if not is_number(minutes) or minutes <= 0:
            return
        minutes_by_match = row["minutes_by_match"]
        if primary or match_id not in minutes_by_match:
            minutes_by_match[match_id] = float(minutes)

    def add_stat(
        row: dict,
        group_key: str,
        group_label: str,
        stat_key: str,
        stat_label: str,
        value: int | float,
        aggregation: str,
        total: int | float | None = None,
        weight: int | float = 1,
    ) -> None:
        group = row["groups"].setdefault(
            group_key,
            {"label": group_label, "stats": {}},
        )
        aggregate = group["stats"].setdefault(
            stat_key,
            {
                "key": stat_key,
                "label": strip_per_match_suffix(stat_label),
                "sum": 0.0,
                "total": 0.0,
                "count": 0.0,
                "aggregation": aggregation,
            },
        )
        if aggregation == "fraction":
            aggregate["sum"] += value
            aggregate["total"] += total or 0
        elif aggregation == "average":
            aggregate["sum"] += value * weight
            aggregate["count"] += weight
        else:
            aggregate["sum"] += value

    for match_id, league_key, match_date, time_utc, endpoint, payload in match_rows:
        data = payload.get("data") if isinstance(payload, dict) else None
        if endpoint == "player_stats" and isinstance(data, list):
            for player_row in data:
                if not isinstance(player_row, dict):
                    continue
                player = player_row.get("player")
                player_id = player.get("id") if isinstance(player, dict) else None
                stats = player_row.get("stats")
                if not isinstance(player_id, str) or not has_player_activity(stats):
                    continue

                row = get_player_data(player_id)
                row["appearances"].add(match_id)
                appearance_key = (
                    match_date or "",
                    time_utc or "",
                    match_id,
                )
                if row["latest"] is None or appearance_key >= row["latest"][0]:
                    row["latest"] = (
                        appearance_key,
                        {
                            "league_key": league_key,
                            "team_id": player_row.get("team_id"),
                        },
                    )

                for group in stats:
                    if not isinstance(group, dict):
                        continue
                    group_key = group.get("key")
                    group_stats = group.get("stats")
                    if not isinstance(group_key, str) or not isinstance(group_stats, dict):
                        continue
                    group_label = (
                        group.get("title")
                        if isinstance(group.get("title"), str)
                        else group_key
                    )
                    for label, item in group_stats.items():
                        if not isinstance(label, str) or not isinstance(item, dict):
                            continue
                        stat_key = item.get("key")
                        details = item.get("stat")
                        if (
                            stat_key in DROPPED_STATS
                            or not isinstance(stat_key, str)
                            or not isinstance(details, dict)
                        ):
                            continue
                        value = details.get("value")
                        total = details.get("total")
                        stat_type = details.get("type")
                        if not is_number(value):
                            continue
                        if stat_key == "minutes_played":
                            record_minutes(row, match_id, value, primary=True)
                        is_fraction = (
                            isinstance(stat_type, str)
                            and "fraction" in stat_type.lower()
                            and is_number(total)
                        )
                        aggregation = (
                            "fraction"
                            if is_fraction
                            else "average"
                            if stat_key in average_stat_keys or stat_key.startswith("avg_")
                            else "sum"
                        )
                        add_stat(
                            row,
                            group_key,
                            group_label,
                            stat_key,
                            label,
                            value,
                            aggregation,
                            total if is_fraction else None,
                        )

        elif endpoint == "advanced_player_stats" and isinstance(data, dict):
            players = data.get("players")
            if not isinstance(players, list):
                continue
            for player_row in players:
                if not isinstance(player_row, dict):
                    continue
                player = player_row.get("player")
                player_id = player.get("id") if isinstance(player, dict) else None
                if not isinstance(player_id, str):
                    continue
                row = get_player_data(player_id)
                minutes = player_row.get("minutes_played")
                record_minutes(row, match_id, minutes)
                if is_number(minutes) and minutes > 0:
                    row["appearances"].add(match_id)
                    appearance_key = (
                        match_date or "",
                        time_utc or "",
                        match_id,
                    )
                    if row["latest"] is None or appearance_key >= row["latest"][0]:
                        row["latest"] = (
                            appearance_key,
                            {"league_key": league_key, "team_id": None},
                        )

                actions = player_row.get("actions")
                if is_number(actions):
                    add_stat(
                        row,
                        "advanced_actions",
                        "Actions",
                        "actions",
                        "Actions",
                        actions,
                        "sum",
                    )

                for group_key, group_label in (
                    ("possession_value", "Valeur de possession"),
                    ("passing", "Passes avancées"),
                    ("carrying", "Conduite de balle"),
                    ("creation", "Création"),
                    ("defending", "Défense avancée"),
                    ("goalkeeping", "Gardien (avancé)"),
                ):
                    values = player_row.get(group_key)
                    if not isinstance(values, dict):
                        continue
                    for stat_key, value in values.items():
                        if stat_key == "sca_breakdown" and isinstance(value, dict):
                            for breakdown_key, breakdown_value in value.items():
                                if is_number(breakdown_value):
                                    add_stat(
                                        row,
                                        "advanced_creation_breakdown",
                                        "Décomposition des actions créées",
                                        breakdown_key,
                                        breakdown_key,
                                        breakdown_value,
                                        "sum",
                                    )
                            continue
                        if not isinstance(stat_key, str) or not is_number(value):
                            continue
                        weight_key = advanced_average_weights.get(
                            (group_key, stat_key)
                        )
                        weight = values.get(weight_key) if weight_key else None
                        average = (
                            stat_key in average_stat_keys
                            or stat_key.endswith("_pct")
                            or stat_key.endswith("_accuracy")
                            or stat_key.startswith("avg_")
                        )
                        add_stat(
                            row,
                            f"advanced_{group_key}",
                            group_label,
                            stat_key,
                            stat_key,
                            value,
                            "average" if average else "sum",
                            weight=weight if is_number(weight) and weight > 0 else 1,
                        )

    for row in player_data.values():
        row["appearances"] = len(row["appearances"])
        row["total_minutes"] = sum(row.pop("minutes_by_match").values())
    return player_data


def _season_output(
    session: Session,
    season: str,
    stat_keys: frozenset[str] | None,
    player_data: dict[str, dict],
) -> dict:
    """Per-90 values, units and labels from the season aggregates of every player."""
    if not player_data:
        return {"season": season, "player_count": 0, "players": []}

    current_appearances = get_latest_player_appearances(session, season)
    players_by_id = {
        player.id: player
        for player in session.scalars(
            select(Player).where(Player.id.in_(player_data))
        ).all()
    }
    current_clubs = get_current_clubs(session, season, current_appearances)
    team_ids = {
        club["team_id"]
        for player_id, club in current_clubs.items()
        if player_id in player_data and club["team_id"]
    }
    teams_by_id = {
        team.id: team
        for team in session.scalars(select(Team).where(Team.id.in_(team_ids))).all()
    } if team_ids else {}

    players = []
    for player_id, row in player_data.items():
        appearances = row["appearances"]
        total_minutes = row["total_minutes"]
        player = players_by_id.get(player_id)
        if appearances == 0 or player is None:
            continue
        latest = row["latest"][1] if row["latest"] is not None else {}
        current_appearance = current_appearances.get(player_id, {})
        club = current_clubs.get(player_id) or {
            "team_id": latest.get("team_id"),
            "club_name": None,
            "league_key": latest.get("league_key"),
        }
        team_id = club["team_id"]
        if team_id is None:
            # Left for a club that is not tracked.
            continue
        current_league_key = club["league_key"]
        team = teams_by_id.get(team_id)
        groups = []
        for group_key, group_data in row["groups"].items():
            stats = []
            for aggregate in group_data["stats"].values():
                if stat_keys is not None and aggregate["key"] not in stat_keys:
                    continue
                if aggregate["aggregation"] == "fraction":
                    if total_minutes <= 0:
                        continue
                    value = aggregate["sum"] * 90 / total_minutes
                    total = aggregate["total"] * 90 / total_minutes
                    percentage = (
                        100 * aggregate["sum"] / aggregate["total"]
                        if aggregate["total"]
                        else None
                    )
                    label = f"{aggregate['label']} par 90 min"
                    unit = "per_90"
                elif aggregate["aggregation"] == "average":
                    count = aggregate["count"]
                    if not count:
                        continue
                    value = aggregate["sum"] / count
                    total = None
                    percentage = None
                    label = f"{aggregate['label']} — moyenne"
                    unit = (
                        "percent"
                        if aggregate["key"].endswith(("_pct", "_accuracy", "_rate"))
                        or aggregate["key"]
                        in {"pass_accuracy", "claim_rate", "launch_pct"}
                        else "average"
                    )
                else:
                    if total_minutes <= 0:
                        continue
                    value = aggregate["sum"] * 90 / total_minutes
                    total = None
                    percentage = None
                    label = f"{aggregate['label']} par 90 min"
                    unit = "per_90"
                stats.append(
                    {
                        "key": aggregate["key"],
                        "label": label,
                        "aggregation": "average",
                        "unit": unit,
                        "value": round(value, 2),
                        "total": round(total, 2) if total is not None else None,
                        "percentage": round(percentage, 2)
                        if percentage is not None
                        else None,
                        "season_total": round(aggregate["sum"], 2)
                        if unit == "per_90"
                        else None,
                    }
                )
            if stats:
                groups.append(
                    {"key": group_key, "label": group_data["label"], "stats": stats}
                )
        players.append(
            {
                "player_id": player_id,
                "player_name": player.name,
                "image_url": player.image_url,
                "league_key": latest.get("league_key"),
                "current_league_key": current_league_key,
                "team_id": team_id,
                "team_name": team.name if team is not None else club["club_name"],
                "team_image_url": team.image_url if team is not None else None,
                "matches_played": appearances,
                **tier_playing_time(current_appearance, total_minutes),
                "groups": groups,
            }
        )
    return {
        "season": season,
        "player_count": len(players),
        "players": sorted(players, key=lambda player: player["player_name"].lower()),
    }
