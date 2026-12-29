-- Toutes les valeurs de stats d'un joueur sur un match, à plat : une ligne par
-- (match, joueur, groupe, stat). Reprend exactement les règles de
-- app/player_stats.py::get_top_5_player_season_stats :
--   * player_stats : seulement les joueurs actifs sur le match ;
--     agrégation « fraction » si le type contient « fraction » et qu'un total existe,
--     « average » pour les moyennes (pourcentages…), sinon « sum » ;
--     la note de match (rating_title) est écartée : PitchAPI l'a retirée le 21/12/2026 ;
--   * advanced_player_stats : actions, six familles de stats avancées et la
--     décomposition des actions de tir (sca_breakdown) ;
--     les moyennes sont pondérées (précision de passe par le nombre de passes…).
-- ord_* : ordre de première apparition, pour garder l'ordre des groupes et des stats.

{% set average_keys = ['pass_accuracy', 'claim_rate', 'launch_pct',
                       'distribution_accuracy', 'avg_pass_length', 'conversion_rate',
                       'xg_per_shot', 'minutes_played'] %}
{% set avg_list %}({% for k in average_keys %}'{{ k }}'{% if not loop.last %}, {% endif %}{% endfor %}){% endset %}

with basic as (
    select
        r.match_id, r.season, r.league_key, r.match_date, r.time_utc, r.match_seq,
        'player_stats' as endpoint,
        r.player_id,
        g.value ->> 'key' as group_key,
        case when jsonb_typeof(g.value -> 'title') = 'string'
             then g.value ->> 'title' else g.value ->> 'key' end as group_label,
        s.item ->> 'key' as stat_key,
        regexp_replace(s.label, '\s+(per match|par match)$', '', 'i') as stat_label,
        (s.item -> 'stat' ->> 'value')::float8 as value,
        case when {{ is_number("s.item -> 'stat' -> 'total'") }}
             then (s.item -> 'stat' ->> 'total')::float8 end as total_raw,
        lower(coalesce(s.item -> 'stat' ->> 'type', '')) as stat_type,
        jsonb_typeof(s.item -> 'stat' -> 'type') = 'string' as has_type,
        g.ord as ord_group,
        s.ord as ord_stat,
        0 as ord_sub
    from {{ ref('stg_player_match_rows') }} r
    cross join lateral jsonb_array_elements(r.stats) with ordinality g(value, ord)
    cross join lateral jsonb_each(g.value -> 'stats') with ordinality s(label, item, ord)
    where r.has_activity
      and jsonb_typeof(g.value) = 'object'
      and jsonb_typeof(g.value -> 'key') = 'string'
      and (s.item ->> 'key') is distinct from 'rating_title'
      and jsonb_typeof(g.value -> 'stats') = 'object'
      and jsonb_typeof(s.item) = 'object'
      and jsonb_typeof(s.item -> 'key') = 'string'
      and jsonb_typeof(s.item -> 'stat') = 'object'
      and {{ is_number("s.item -> 'stat' -> 'value'") }}
),

basic_typed as (
    select
        match_id, season, league_key, match_date, time_utc, match_seq, endpoint, player_id,
        group_key, group_label, stat_key, stat_label, value,
        case when has_type and stat_type like '%fraction%' and total_raw is not null
             then 'fraction'
             when stat_key in {{ avg_list }} or stat_key like 'avg\_%' then 'average'
             else 'sum' end as aggregation,
        total_raw,
        1.0::float8 as weight,
        ord_group, ord_stat, ord_sub
    from basic
),

adv_rows as (
    select m.match_id, m.season, m.league_key, m.match_date, m.time_utc, m.match_seq,
           r.row
    from {{ source('raw', 'match_payloads') }} p
    join {{ ref('stg_matches') }} m on m.match_id = p.match_id
    cross join lateral jsonb_array_elements(
        case when jsonb_typeof(p.payload -> 'data' -> 'players') = 'array'
             then p.payload -> 'data' -> 'players' else '[]'::jsonb end) r(row)
    where p.endpoint = 'advanced_player_stats'
      and p.availability = 'available'
      and jsonb_typeof(p.payload -> 'data') = 'object'
      and jsonb_typeof(r.row) = 'object'
      and jsonb_typeof(r.row -> 'player') = 'object'
      and jsonb_typeof(r.row -> 'player' -> 'id') = 'string'
),

adv_groups(group_key, group_label, ord_group, weight_map) as (
    values
        ('possession_value', 'Valeur de possession', 1, '{}'::jsonb),
        ('passing', 'Passes avancées', 2, '{"pass_accuracy": "passes"}'::jsonb),
        ('carrying', 'Conduite de balle', 3, '{}'::jsonb),
        ('creation', 'Création', 4, '{}'::jsonb),
        ('defending', 'Défense avancée', 5, '{}'::jsonb),
        ('goalkeeping', 'Gardien (avancé)', 6,
         '{"claim_rate": "claims", "launch_pct": "distributions",
           "avg_pass_length": "distributions", "distribution_accuracy": "distributions"}'::jsonb)
),

adv_actions as (
    select match_id, season, league_key, match_date, time_utc, match_seq,
           'advanced_player_stats' as endpoint,
           row -> 'player' ->> 'id' as player_id,
           'advanced_actions' as group_key, 'Actions' as group_label,
           'actions' as stat_key, 'Actions' as stat_label,
           (row ->> 'actions')::float8 as value,
           'sum' as aggregation, null::float8 as total_raw, 1.0::float8 as weight,
           0::bigint as ord_group, 0::bigint as ord_stat, 0 as ord_sub
    from adv_rows
    where {{ is_number("row -> 'actions'") }}
),

adv_values as (
    select a.match_id, a.season, a.league_key, a.match_date, a.time_utc, a.match_seq,
           a.row -> 'player' ->> 'id' as player_id,
           g.group_key, g.group_label, g.ord_group, g.weight_map,
           a.row -> g.group_key as obj,
           s.stat_key, s.value as jvalue, s.ord as ord_stat
    from adv_rows a
    cross join adv_groups g
    cross join lateral jsonb_each(a.row -> g.group_key) with ordinality s(stat_key, value, ord)
    where jsonb_typeof(a.row -> g.group_key) = 'object'
),

adv_stats as (
    select match_id, season, league_key, match_date, time_utc, match_seq,
           'advanced_player_stats' as endpoint, player_id,
           'advanced_' || group_key as group_key, group_label,
           stat_key, stat_key as stat_label,
           (jvalue #>> '{}')::float8 as value,
           case when stat_key in {{ avg_list }} or stat_key like '%\_pct'
                     or stat_key like '%\_accuracy' or stat_key like 'avg\_%'
                then 'average' else 'sum' end as aggregation,
           null::float8 as total_raw,
           case when weight_map ? stat_key
                     and jsonb_typeof(obj -> (weight_map ->> stat_key)) = 'number'
                     and (obj ->> (weight_map ->> stat_key))::float8 > 0
                then (obj ->> (weight_map ->> stat_key))::float8 else 1.0 end as weight,
           ord_group::bigint, ord_stat, 0 as ord_sub
    from adv_values
    where stat_key <> 'sca_breakdown' and jsonb_typeof(jvalue) = 'number'
),

adv_breakdown as (
    select v.match_id, v.season, v.league_key, v.match_date, v.time_utc, v.match_seq,
           'advanced_player_stats' as endpoint, v.player_id,
           'advanced_creation_breakdown' as group_key,
           'Décomposition des actions créées' as group_label,
           b.key as stat_key, b.key as stat_label,
           (b.value #>> '{}')::float8 as value,
           'sum' as aggregation, null::float8 as total_raw, 1.0::float8 as weight,
           v.ord_group::bigint, v.ord_stat, b.ord::int as ord_sub
    from adv_values v
    cross join lateral jsonb_each(v.jvalue) with ordinality b(key, value, ord)
    where v.stat_key = 'sca_breakdown' and jsonb_typeof(v.jvalue) = 'object'
      and jsonb_typeof(b.value) = 'number'
)

select
    match_id, season, league_key, match_seq, endpoint, player_id,
    group_key, group_label, stat_key, stat_label, value, aggregation, total_raw, weight,
    -- ordre de première apparition en un seul entier :
    -- match, puis endpoint (stats avancées avant player_stats, comme le tri Python),
    -- puis groupe, stat et sous-stat dans la réponse JSON
    match_seq * 1000000000
        + case when endpoint = 'player_stats' then 100000000 else 0 end
        + ord_group * 1000000 + ord_stat * 1000 + ord_sub as order_key
from (
    select * from basic_typed
    union all select * from adv_actions
    union all select * from adv_stats
    union all select * from adv_breakdown
) v
