-- Victoires + nuls + défaites = matchs avec un score ; jamais plus que les matchs joués
select * from {{ ref('team_season') }}
where wins + draws + losses <> matches_with_scores
   or matches_with_scores > matches_played
