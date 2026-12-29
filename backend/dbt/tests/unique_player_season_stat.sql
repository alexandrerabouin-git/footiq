-- Une seule ligne par joueur, championnat, groupe et stat
select season, league_key, player_id, group_key, stat_key, count(*)
from {{ ref('player_season_stats') }}
group by 1, 2, 3, 4, 5 having count(*) > 1
