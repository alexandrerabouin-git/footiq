{{ config(pre_hook="set local work_mem = '128MB'") }}
-- Moyennes de saison par club, championnat et stat (une valeur par match), avec le
-- premier libellé rencontré et l'ordre d'apparition des groupes et des stats.
with ordered as (
    select *,
           match_seq * 1000000000
             + case when endpoint = 'team_stats' then 100000000 else 0 end
             + ord_group * 1000000 + ord_stat * 1000 + ord_sub as order_key
    from {{ ref('stg_team_stat_values') }}
),
stats as (
    select season, league_key, team_id, group_key, stat_key,
           min(order_key) as first_key,
           min(lpad(order_key::text, 16, '0') || chr(1) || stat_label) as first_text,
           sum(value) as value_sum, count(*) as value_count,
           coalesce(sum(pct), 0) as pct_sum, count(pct) as pct_count
    from ordered
    group by 1, 2, 3, 4, 5
),
groups as (
    select season, league_key, team_id, group_key,
           min(order_key) as first_key,
           min(lpad(order_key::text, 16, '0') || chr(1) || group_label) as first_text
    from ordered
    group by 1, 2, 3, 4
)
select s.season, s.league_key, s.team_id, s.group_key,
       split_part(g.first_text, chr(1), 2) as group_label,
       s.stat_key, split_part(s.first_text, chr(1), 2) as label,
       s.value_sum, s.value_count, s.pct_sum, s.pct_count,
       dense_rank() over (partition by s.season, s.league_key, s.team_id order by g.first_key) as group_order,
       row_number() over (partition by s.season, s.league_key, s.team_id, s.group_key order by s.first_key) as stat_order
from stats s
join groups g using (season, league_key, team_id, group_key)
