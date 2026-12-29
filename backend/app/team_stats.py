import re

from sqlalchemy import or_, select, text
from sqlalchemy.exc import OperationalError, ProgrammingError
from sqlalchemy.orm import Session

from app.labels import strip_per_match_suffix
from app.models import LeagueTeam, Match, MatchPayload, Team


def get_team_season_stats(
    session: Session, team_id: str, league_key: str, season: str, before: str | None = None
) -> dict | None:
    team = session.get(Team, team_id)
    if team is None:
        return None

    match_rows = session.execute(
        select(
            Match.id,
            Match.home_team_id,
            Match.away_team_id,
            Match.score_home,
            Match.score_away,
        )
        .where(
            Match.league_key == league_key,
            Match.season == season,
            Match.status == "finished",
            Match.match_date < (before or "9999"),
            or_(Match.home_team_id == team_id, Match.away_team_id == team_id),
        )
        .order_by(Match.match_date, Match.id)
    ).all()
    team_side_by_match = {}
    wins = 0
    draws = 0
    losses = 0
    goals_for = 0
    goals_against = 0
    matches_with_scores = 0

    for match_id, home_team_id, _, score_home, score_away in match_rows:
        team_side_by_match[match_id] = (
            "home" if home_team_id == team_id else "away"
        )
        if score_home is None or score_away is None:
            continue
        goals_scored, goals_conceded = (
            (score_home, score_away)
            if home_team_id == team_id
            else (score_away, score_home)
        )
        goals_for += goals_scored
        goals_against += goals_conceded
        matches_with_scores += 1
        if goals_scored > goals_conceded:
            wins += 1
        elif goals_scored == goals_conceded:
            draws += 1
        else:
            losses += 1

    grouped_stats: dict[str, dict] = {}

    def is_number(value: object) -> bool:
        return isinstance(value, (int, float)) and not isinstance(value, bool)

    def add_average_stat(
        group_key: str,
        group_label: str,
        stat_key: str,
        stat_label: str,
        value: int | float,
        percentage: int | float | None = None,
    ) -> None:
        group = grouped_stats.setdefault(
            group_key,
            {"label": group_label, "stats": {}},
        )
        aggregate = group["stats"].setdefault(
            stat_key,
            {
                "key": stat_key,
                "label": strip_per_match_suffix(stat_label),
                "sum": 0.0,
                "count": 0,
                "percentage_sum": 0.0,
                "percentage_count": 0,
            },
        )
        aggregate["sum"] += value
        aggregate["count"] += 1
        if is_number(percentage):
            aggregate["percentage_sum"] += percentage
            aggregate["percentage_count"] += 1

    def parse_match_stat(value: object) -> tuple[float | None, float | None]:
        if is_number(value):
            return float(value), None
        if not isinstance(value, str):
            return None, None
        matches = re.findall(r"-?\d+(?:[.,]\d+)?", value)
        if not matches:
            return None, None
        parsed = [float(item.replace(",", ".")) for item in matches]
        percentage = parsed[-1] if "%" in value and len(parsed) > 1 else None
        return parsed[0], percentage

    group_key_by_name = {
        "Defence": "defence",
        "Discipline": "discipline",
        "Duels": "duels",
        "Expected goals (xG)": "expected_goals",
        "Passes": "passing",
        "Shots": "shooting",
    }
    advanced_group_labels = {
        "tempo": "Tempo",
        "passing": "Passes avancées",
        "carrying": "Conduite de balle",
        "creation": "Création avancée",
        "defending": "Défense avancée",
        "territory": "Territoire",
        "possession_value": "Valeur de possession",
    }

    if team_side_by_match:
        payload_rows = session.execute(
            select(Match.id, MatchPayload.endpoint, MatchPayload.payload)
            .join(Match, Match.id == MatchPayload.match_id)
            .where(
                Match.id.in_(team_side_by_match),
                MatchPayload.endpoint.in_(("team_stats", "advanced_team_stats")),
                MatchPayload.availability == "available",
            )
            .order_by(Match.match_date, Match.id, MatchPayload.endpoint)
        ).all()

        for match_id, endpoint, payload in payload_rows:
            data = payload.get("data") if isinstance(payload, dict) else None
            side = team_side_by_match[match_id]
            if endpoint == "team_stats" and isinstance(data, dict):
                periods = data.get("periods")
                if not isinstance(periods, list):
                    continue
                for period in periods:
                    if not isinstance(period, dict) or period.get("period") != "All":
                        continue
                    groups = period.get("groups")
                    if not isinstance(groups, list):
                        continue
                    for group in groups:
                        if not isinstance(group, dict):
                            continue
                        group_name = group.get("group_name")
                        items = group.get("items")
                        if (
                            not isinstance(group_name, str)
                            or group_name == "Top stats"
                            or not isinstance(items, list)
                        ):
                            continue
                        group_slug = group_key_by_name.get(
                            group_name,
                            re.sub(r"[^a-z0-9]+", "_", group_name.lower()).strip("_"),
                        )
                        for item in items:
                            if not isinstance(item, dict):
                                continue
                            stat_key = item.get("key")
                            if not isinstance(stat_key, str):
                                continue
                            value, percentage = parse_match_stat(item.get(side))
                            if value is None:
                                continue
                            if stat_key in {"BallPossesion", "possession_pct"}:
                                percentage = value
                            add_average_stat(
                                f"team_match_{group_slug}",
                                group_name,
                                stat_key,
                                item.get("title")
                                if isinstance(item.get("title"), str)
                                else stat_key,
                                value,
                                percentage,
                            )

            elif endpoint == "advanced_team_stats" and isinstance(data, dict):
                teams = data.get("teams")
                if not isinstance(teams, list):
                    continue
                team_row = next(
                    (
                        row
                        for row in teams
                        if isinstance(row, dict)
                        and isinstance(row.get("team"), dict)
                        and row["team"].get("id") == team_id
                    ),
                    None,
                )
                if team_row is None:
                    continue
                actions = team_row.get("actions")
                if is_number(actions):
                    add_average_stat(
                        "team_advanced_actions",
                        "Actions",
                        "actions",
                        "Actions",
                        actions,
                    )
                for source_group_key, group_label in advanced_group_labels.items():
                    values = team_row.get(source_group_key)
                    if not isinstance(values, dict):
                        continue
                    for stat_key, value in values.items():
                        if stat_key == "sca_breakdown" and isinstance(value, dict):
                            for breakdown_key, breakdown_value in value.items():
                                if is_number(breakdown_value):
                                    add_average_stat(
                                        "team_advanced_creation_breakdown",
                                        "Décomposition des actions créées",
                                        breakdown_key,
                                        breakdown_key,
                                        breakdown_value,
                                    )
                            continue
                        if not isinstance(stat_key, str) or not is_number(value):
                            continue
                        add_average_stat(
                            f"team_advanced_{source_group_key}",
                            group_label,
                            stat_key,
                            stat_key,
                            value,
                        )

    groups = []
    for group_key, group_data in grouped_stats.items():
        stats = []
        for aggregate in group_data["stats"].values():
            count = aggregate["count"]
            percentage_count = aggregate["percentage_count"]
            stats.append(
                {
                    "key": aggregate["key"],
                    "label": aggregate["label"],
                    "aggregation": "average",
                    "value": round(aggregate["sum"] / count, 2),
                    "total": None,
                    "season_total": round(aggregate["sum"], 2),
                    "percentage": (
                        round(aggregate["percentage_sum"] / percentage_count, 2)
                        if percentage_count
                        else None
                    ),
                }
            )
        groups.append(
            {"key": group_key, "label": group_data["label"], "stats": stats}
        )

    return {
        "team_id": team_id,
        "team_name": team.name,
        "image_url": team.image_url,
        "league_key": league_key,
        "season": season,
        "matches_played": len(match_rows),
        "matches_with_scores": matches_with_scores,
        "wins": wins,
        "draws": draws,
        "losses": losses,
        "points": wins * 3 + draws,
        "goals_for": goals_for,
        "goals_against": goals_against,
        "groups": groups,
    }


def get_top_5_team_season_stats(
    session: Session, league_keys: list[str], season: str, before: str | None = None
) -> dict:
    """Stats de saison de chaque club ; `before` (AAAA-MM-JJ) ne garde que les matchs antérieurs."""
    team_links = session.execute(
        select(LeagueTeam.league_key, LeagueTeam.team_id)
        .where(
            LeagueTeam.league_key.in_(league_keys),
            LeagueTeam.season == season,
        )
        .order_by(LeagueTeam.league_key, LeagueTeam.team_id)
    ).all()
    if before is None:
        teams = _teams_from_marts(session, team_links, season)
        if teams is not None:
            return {"season": season, "teams": teams}
    teams = []
    for league_key, team_id in team_links:
        stats = get_team_season_stats(session, team_id, league_key, season, before)
        if stats is not None:
            teams.append(stats)
    return {"season": season, "teams": teams}


SUMMARY_FIELDS = ("matches_played", "matches_with_scores", "wins", "draws", "losses",
                  "goals_for", "goals_against")


def _teams_from_marts(session: Session, team_links, season: str) -> list[dict] | None:
    """Same output as get_team_season_stats for every club, from the dbt tables
    (schema « analytics »). None when dbt never ran."""
    try:
        with session.begin_nested():
            summaries = {
                (row.league_key, row.team_id): row
                for row in session.execute(
                    text("select * from analytics.team_season where season = :season"),
                    {"season": season},
                )
            }
            stat_rows = session.execute(
                text(
                    "select league_key, team_id, group_key, group_label, stat_key, label, "
                    "value_sum, value_count, pct_sum, pct_count "
                    "from analytics.team_season_stats where season = :season "
                    "order by league_key, team_id, group_order, stat_order"
                ),
                {"season": season},
            ).all()
    except (ProgrammingError, OperationalError):
        return None
    groups_by_team: dict[tuple, dict] = {}
    for (league_key, team_id, group_key, group_label, stat_key, label,
         value_sum, value_count, pct_sum, pct_count) in stat_rows:
        group = groups_by_team.setdefault((league_key, team_id), {}).setdefault(
            group_key, {"key": group_key, "label": group_label, "stats": []}
        )
        group["stats"].append({
            "key": stat_key,
            "label": label,
            "aggregation": "average",
            "value": round(value_sum / value_count, 2),
            "total": None,
            "season_total": round(value_sum, 2),
            "percentage": round(pct_sum / pct_count, 2) if pct_count else None,
        })
    team_ids = {team_id for _, team_id in team_links}
    teams_by_id = {
        team.id: team
        for team in session.scalars(select(Team).where(Team.id.in_(team_ids))).all()
    } if team_ids else {}
    teams = []
    for league_key, team_id in team_links:
        team = teams_by_id.get(team_id)
        if team is None:
            continue
        summary = summaries.get((league_key, team_id))
        values = {f: int(getattr(summary, f)) if summary else 0 for f in SUMMARY_FIELDS}
        teams.append({
            "team_id": team_id,
            "team_name": team.name,
            "image_url": team.image_url,
            "league_key": league_key,
            "season": season,
            **values,
            "points": values["wins"] * 3 + values["draws"],
            "groups": list(groups_by_team.get((league_key, team_id), {}).values()),
        })
    return teams
