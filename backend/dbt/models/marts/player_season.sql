-- Un joueur par saison et par championnat : matchs joués, minutes (base du « par 90
-- min ») et dernier match dans ce championnat (club, rang chronologique).
with latest as (
    select distinct on (season, league_key, player_id)
           season, league_key, player_id, match_seq, team_id, active_in_player_stats
    from {{ ref('stg_player_match_minutes') }}
    order by season, league_key, player_id, match_seq desc
)
select
    m.season, m.league_key, m.player_id,
    count(distinct m.match_id) as appearances,
    coalesce(sum(m.minutes), 0) as total_minutes,
    l.match_seq as latest_seq,
    case when l.active_in_player_stats then l.team_id end as latest_team_id
from {{ ref('stg_player_match_minutes') }} m
join latest l using (season, league_key, player_id)
group by m.season, m.league_key, m.player_id, l.match_seq, l.team_id, l.active_in_player_stats
