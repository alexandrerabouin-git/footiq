{{ config(pre_hook="set local work_mem = '256MB'") }}
-- Agrégats de saison par joueur, championnat et stat : somme, total (fractions),
-- poids (moyennes). Par championnat, pour que le backend additionne seulement ceux
-- d'un niveau (un joueur transféré du top 5 vers une ligue tremplin n'apporte au
-- classement du top 5 que ses matchs du top 5).
-- first_key / first_text : première apparition (clé d'ordre collée devant le texte sur
-- 16 chiffres, pour l'obtenir avec un simple min()) ; le backend en tire le premier
-- libellé, la première agrégation et l'ordre des groupes et des stats.
with stats as (
    select
        season, league_key, player_id, group_key, stat_key,
        min(order_key) as first_key,
        min(lpad(order_key::text, 16, '0') || chr(1) || aggregation || chr(1) || stat_label) as first_text,
        sum(case when aggregation = 'average' then value * weight else value end) as value_sum,
        coalesce(sum(case when aggregation = 'fraction' then total_raw end), 0) as total_sum,
        coalesce(sum(case when aggregation = 'average' then weight end), 0) as weight_sum
    from {{ ref('stg_player_stat_values') }}
    group by 1, 2, 3, 4, 5
),
groups as (
    select
        season, league_key, player_id, group_key,
        min(order_key) as group_first_key,
        min(lpad(order_key::text, 16, '0') || chr(1) || group_label) as group_first_text
    from {{ ref('stg_player_stat_values') }}
    group by 1, 2, 3, 4
)
select s.*, g.group_first_key, g.group_first_text
from stats s
join groups g using (season, league_key, player_id, group_key)
