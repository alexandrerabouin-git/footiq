-- Valeurs de stats d'un club sur un match, à plat : une ligne par (match, club, groupe, stat).
-- Règles de app/team_stats.py::get_team_season_stats :
--   * team_stats : période « All », groupes hors « Top stats » ; les valeurs texte
--     (« 12 (45%) ») donnent le premier nombre, et le dernier comme pourcentage si « % » ;
--   * advanced_team_stats : actions, sept familles avancées, décomposition sca_breakdown.
with team_payloads as (
    select m.match_id, m.season, m.league_key, m.match_seq, m.home_team_id, m.away_team_id,
           p.payload -> 'data' as data
    from {{ source('raw', 'match_payloads') }} p
    join {{ ref('stg_matches') }} m on m.match_id = p.match_id
    where p.endpoint = 'team_stats' and p.availability = 'available'
      and jsonb_typeof(p.payload -> 'data') = 'object'
      and jsonb_typeof(p.payload -> 'data' -> 'periods') = 'array'
),
items as (
    select tp.match_id, tp.season, tp.league_key, tp.match_seq,
           side.side, side.team_id,
           g.value ->> 'group_name' as group_name,
           g.ord as ord_group, i.ord as ord_stat,
           i.value as item
    from team_payloads tp
    cross join lateral (values ('home', tp.home_team_id), ('away', tp.away_team_id)) side(side, team_id)
    cross join lateral jsonb_array_elements(tp.data -> 'periods') pe(value)
    cross join lateral jsonb_array_elements(
        case when jsonb_typeof(pe.value -> 'groups') = 'array' then pe.value -> 'groups'
             else '[]'::jsonb end) with ordinality g(value, ord)
    cross join lateral jsonb_array_elements(
        case when jsonb_typeof(g.value -> 'items') = 'array' then g.value -> 'items'
             else '[]'::jsonb end) with ordinality i(value, ord)
    where jsonb_typeof(pe.value) = 'object'
      and pe.value ->> 'period' = 'All'
      and jsonb_typeof(g.value) = 'object'
      and jsonb_typeof(g.value -> 'group_name') = 'string'
      and g.value ->> 'group_name' <> 'Top stats'
      and jsonb_typeof(i.value) = 'object'
      and jsonb_typeof(i.value -> 'key') = 'string'
),
parsed as (
    select it.*,
           it.item ->> 'key' as stat_key,
           case jsonb_typeof(it.item -> it.side)
                when 'number' then (it.item ->> it.side)::float8
                when 'string' then replace(nums.first, ',', '.')::float8 end as value,
           case when jsonb_typeof(it.item -> it.side) = 'string'
                     and position('%' in it.item ->> it.side) > 0 and nums.n > 1
                then replace(nums.last, ',', '.')::float8 end as pct_raw
    from items it
    left join lateral (
        select (array_agg(m[1] order by o))[1] as first,
               (array_agg(m[1] order by o desc))[1] as last,
               count(*) as n
        from regexp_matches(it.item ->> it.side, '-?\d+(?:[.,]\d+)?', 'g') with ordinality r(m, o)
    ) nums on jsonb_typeof(it.item -> it.side) = 'string'
),
basic as (
    select match_id, season, league_key, match_seq, team_id,
           'team_stats' as endpoint,
           'team_match_' || case group_name
               when 'Defence' then 'defence' when 'Discipline' then 'discipline'
               when 'Duels' then 'duels' when 'Expected goals (xG)' then 'expected_goals'
               when 'Passes' then 'passing' when 'Shots' then 'shooting'
               else trim(both '_' from regexp_replace(lower(group_name), '[^a-z0-9]+', '_', 'g'))
           end as group_key,
           group_name as group_label,
           stat_key,
           regexp_replace(case when jsonb_typeof(item -> 'title') = 'string'
                               then item ->> 'title' else stat_key end,
                          '\s+(per match|par match)$', '', 'i') as stat_label,
           value,
           case when stat_key in ('BallPossesion', 'possession_pct') then value else pct_raw end as pct,
           ord_group, ord_stat, 0::bigint as ord_sub
    from parsed
    where value is not null
),
adv_rows as (
    select m.match_id, m.season, m.league_key, m.match_seq, r.row
    from {{ source('raw', 'match_payloads') }} p
    join {{ ref('stg_matches') }} m on m.match_id = p.match_id
    cross join lateral jsonb_array_elements(
        case when jsonb_typeof(p.payload -> 'data' -> 'teams') = 'array'
             then p.payload -> 'data' -> 'teams' else '[]'::jsonb end) r(row)
    where p.endpoint = 'advanced_team_stats' and p.availability = 'available'
      and jsonb_typeof(p.payload -> 'data') = 'object'
      and jsonb_typeof(r.row) = 'object'
      and jsonb_typeof(r.row -> 'team') = 'object'
      and r.row -> 'team' ->> 'id' in (m.home_team_id, m.away_team_id)
),
adv_groups(source_key, group_label, ord_group) as (
    values ('tempo', 'Tempo', 1), ('passing', 'Passes avancées', 2),
           ('carrying', 'Conduite de balle', 3), ('creation', 'Création avancée', 4),
           ('defending', 'Défense avancée', 5), ('territory', 'Territoire', 6),
           ('possession_value', 'Valeur de possession', 7)
),
adv_values as (
    select a.match_id, a.season, a.league_key, a.match_seq, a.row -> 'team' ->> 'id' as team_id,
           g.source_key, g.group_label, g.ord_group, s.key as stat_key, s.value as jvalue,
           s.ord as ord_stat
    from adv_rows a
    cross join adv_groups g
    cross join lateral jsonb_each(a.row -> g.source_key) with ordinality s(key, value, ord)
    where jsonb_typeof(a.row -> g.source_key) = 'object'
)
select match_id, season, league_key, match_seq, team_id, endpoint, group_key, group_label,
       stat_key, stat_label, value, pct, ord_group, ord_stat, ord_sub
from basic
union all
select match_id, season, league_key, match_seq, row -> 'team' ->> 'id', 'advanced_team_stats',
       'team_advanced_actions', 'Actions', 'actions', 'Actions', (row ->> 'actions')::float8,
       null, 0, 0, 0
from adv_rows where jsonb_typeof(row -> 'actions') = 'number'
union all
select match_id, season, league_key, match_seq, team_id, 'advanced_team_stats',
       'team_advanced_' || source_key, group_label, stat_key, stat_key,
       (jvalue #>> '{}')::float8, null, ord_group, ord_stat, 0
from adv_values where stat_key <> 'sca_breakdown' and jsonb_typeof(jvalue) = 'number'
union all
select v.match_id, v.season, v.league_key, v.match_seq, v.team_id, 'advanced_team_stats',
       'team_advanced_creation_breakdown', 'Décomposition des actions créées', b.key, b.key,
       (b.value #>> '{}')::float8, null, v.ord_group, v.ord_stat, b.ord
from adv_values v
cross join lateral jsonb_each(v.jvalue) with ordinality b(key, value, ord)
where v.stat_key = 'sca_breakdown' and jsonb_typeof(v.jvalue) = 'object'
  and jsonb_typeof(b.value) = 'number'
