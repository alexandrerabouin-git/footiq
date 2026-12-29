-- Bilan de saison de chaque club dans chaque championnat : matchs, victoires, nuls,
-- défaites, buts (app/team_stats.py::get_team_season_stats).
with sides as (
    select m.season, m.league_key, m.match_id, m.home_team_id as team_id,
           r.score_home as scored, r.score_away as conceded
    from {{ ref('stg_matches') }} m
    join {{ source('raw', 'matches') }} r on r.id = m.match_id
    union all
    select m.season, m.league_key, m.match_id, m.away_team_id,
           r.score_away, r.score_home
    from {{ ref('stg_matches') }} m
    join {{ source('raw', 'matches') }} r on r.id = m.match_id
)
select season, league_key, team_id,
       count(*) as matches_played,
       count(*) filter (where scored is not null and conceded is not null) as matches_with_scores,
       count(*) filter (where scored > conceded) as wins,
       count(*) filter (where scored = conceded) as draws,
       count(*) filter (where scored < conceded) as losses,
       coalesce(sum(scored) filter (where conceded is not null), 0) as goals_for,
       coalesce(sum(conceded) filter (where scored is not null), 0) as goals_against
from sides
group by 1, 2, 3
