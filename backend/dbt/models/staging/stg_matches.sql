-- Matchs terminés des championnats nationaux, avec la clé d'ordre chronologique
-- utilisée partout : (date, heure, id).
select
    id as match_id,
    season,
    league_key,
    coalesce(match_date, '') as match_date,
    coalesce(time_utc, '') as time_utc,
    home_team_id,
    away_team_id,
    -- rang chronologique du match, pour une clé d'ordre compacte (voir stg_player_stat_values).
    -- COLLATE "C" : même ordre que les comparaisons de chaînes en Python.
    row_number() over (
        order by coalesce(match_date, '') collate "C", coalesce(time_utc, '') collate "C",
                 id collate "C"
    ) as match_seq
from {{ source('raw', 'matches') }}
where status = 'finished'
  and {{ domestic_filter('league_key') }}
