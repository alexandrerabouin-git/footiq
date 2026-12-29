-- Une ligne par joueur et par match, issue de l'endpoint « player_stats ».
-- has_activity : au moins une valeur non nulle (ou un booléen vrai) dans ses stats,
-- règle de app/appearances.py::has_player_activity.
-- appearance_minutes : règle de app/appearances.py::get_match_minutes (première stat
-- « minutes_played », ou libellée « Minutes played », ramenée à 0 au minimum).
with payloads as (
    select m.match_id, m.season, m.league_key, m.match_date, m.time_utc, m.match_seq,
           p.payload -> 'data' as data
    from {{ source('raw', 'match_payloads') }} p
    join {{ ref('stg_matches') }} m on m.match_id = p.match_id
    where p.endpoint = 'player_stats'
      and p.availability = 'available'
      and jsonb_typeof(p.payload -> 'data') = 'array'
)
select
    pl.match_id, pl.season, pl.league_key, pl.match_date, pl.time_utc, pl.match_seq,
    r.row ->> 'team_id' as team_id,
    r.row -> 'player' ->> 'id' as player_id,
    r.row -> 'stats' as stats,
    exists (
        select 1
        from jsonb_array_elements(r.row -> 'stats') g
        cross join lateral jsonb_each(case when jsonb_typeof(g -> 'stats') = 'object'
                                           then g -> 'stats' else '{}'::jsonb end) s(label, item)
        cross join lateral (values (item -> 'stat' -> 'value'), (item -> 'stat' -> 'total')) v(x)
        where jsonb_typeof(g) = 'object'
          and jsonb_typeof(item) = 'object'
          and jsonb_typeof(item -> 'stat') = 'object'
          and ((jsonb_typeof(x) = 'boolean' and x = 'true'::jsonb)
               or (jsonb_typeof(x) = 'number' and (x #>> '{}')::float8 <> 0))
    ) as has_activity,
    coalesce((
        select greatest((s.item -> 'stat' ->> 'value')::float8, 0)
        from jsonb_array_elements(r.row -> 'stats') with ordinality g(value, ord)
        cross join lateral jsonb_each(case when jsonb_typeof(g.value -> 'stats') = 'object'
                                           then g.value -> 'stats' else '{}'::jsonb end)
                   with ordinality s(label, item, ord)
        where jsonb_typeof(s.item) = 'object'
          and (s.item ->> 'key' = 'minutes_played' or s.label = 'Minutes played')
          and jsonb_typeof(s.item -> 'stat' -> 'value') = 'number'
        order by g.ord, s.ord
        limit 1
    ), 0) as appearance_minutes
from payloads pl
cross join lateral jsonb_array_elements(pl.data) r(row)
where jsonb_typeof(r.row) = 'object'
  and jsonb_typeof(r.row -> 'player') = 'object'
  and jsonb_typeof(r.row -> 'player' -> 'id') = 'string'
  and jsonb_typeof(r.row -> 'stats') = 'array'
