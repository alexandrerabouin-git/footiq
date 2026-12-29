-- Une ligne par apparition d'un joueur (actif, avec un club) : base des minutes,
-- du club actuel et du temps de jeu (app/appearances.py::get_latest_player_appearances).
select season, match_seq, match_id, match_date, league_key, player_id, team_id,
       appearance_minutes as minutes
from {{ ref('stg_player_match_rows') }}
where has_activity and coalesce(team_id, '') <> ''
