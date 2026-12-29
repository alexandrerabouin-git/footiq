-- Matchs dont la réponse « player_stats » est disponible : base du temps de jeu
-- disponible de chaque club (app/appearances.py).
select m.match_id, m.season, m.match_seq, m.home_team_id, m.away_team_id
from {{ source('raw', 'match_payloads') }} p
join {{ ref('stg_matches') }} m on m.match_id = p.match_id
where p.endpoint = 'player_stats'
  and p.availability = 'available'
  and jsonb_typeof(p.payload -> 'data') = 'array'
