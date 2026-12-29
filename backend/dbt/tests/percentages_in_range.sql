-- Les moyennes en pourcentage (précision de passe…) restent entre 0 et 100
select player_id, league_key, stat_key, value_sum / weight_sum as value
from {{ ref('player_season_stats') }}
where split_part(first_text, chr(1), 2) = 'average'
  and (stat_key like '%\_pct' or stat_key like '%\_accuracy' or stat_key like '%\_rate')
  and weight_sum > 0
  and (value_sum / weight_sum < 0 or value_sum / weight_sum > 100)
