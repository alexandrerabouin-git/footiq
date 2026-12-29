-- Un seul bilan par joueur, championnat et saison
select season, league_key, player_id, count(*) from {{ ref('player_season') }}
group by 1, 2, 3 having count(*) > 1
