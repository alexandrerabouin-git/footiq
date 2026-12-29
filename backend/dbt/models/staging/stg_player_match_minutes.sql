-- Minutes et présence d'un joueur sur chaque match.
-- Minutes : celles de « player_stats » si le joueur y est actif (valeur > 0),
-- sinon celles de « advanced_player_stats ». Présence : actif dans player_stats,
-- ou plus de 0 minute dans les stats avancées.
with primary_minutes as (
    select distinct on (match_id, player_id)
           match_id, player_id, value as minutes
    from {{ ref('stg_player_stat_values') }}
    where endpoint = 'player_stats' and stat_key = 'minutes_played' and value > 0
    order by match_id, player_id, order_key desc
),
active as (
    select distinct match_id, season, league_key, match_date, time_utc, match_seq, player_id, team_id
    from {{ ref('stg_player_match_rows') }}
    where has_activity
),
advanced as (
    select m.match_id, m.season, m.league_key, m.match_date, m.time_utc, m.match_seq,
           r.row -> 'player' ->> 'id' as player_id,
           case when jsonb_typeof(r.row -> 'minutes_played') = 'number'
                then (r.row ->> 'minutes_played')::float8 end as minutes
    from {{ source('raw', 'match_payloads') }} p
    join {{ ref('stg_matches') }} m on m.match_id = p.match_id
    cross join lateral jsonb_array_elements(
        case when jsonb_typeof(p.payload -> 'data' -> 'players') = 'array'
             then p.payload -> 'data' -> 'players' else '[]'::jsonb end) r(row)
    where p.endpoint = 'advanced_player_stats'
      and p.availability = 'available'
      and jsonb_typeof(p.payload -> 'data') = 'object'
      and jsonb_typeof(r.row) = 'object'
      and jsonb_typeof(r.row -> 'player' -> 'id') = 'string'
),
keys as (
    select match_id, season, league_key, match_date, time_utc, match_seq, player_id from active
    union
    select match_id, season, league_key, match_date, time_utc, match_seq, player_id
    from advanced where minutes > 0
)
select
    k.match_id, k.season, k.league_key, k.match_date, k.time_utc, k.match_seq, k.player_id,
    a.team_id,
    a.player_id is not null as active_in_player_stats,
    coalesce(pm.minutes, case when adv.minutes > 0 then adv.minutes end) as minutes
from keys k
left join active a on a.match_id = k.match_id and a.player_id = k.player_id
left join primary_minutes pm on pm.match_id = k.match_id and pm.player_id = k.player_id
left join advanced adv on adv.match_id = k.match_id and adv.player_id = k.player_id
