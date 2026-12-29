-- L'agrégation est toujours l'une des trois connues du backend
select * from {{ ref('player_season_stats') }}
where split_part(first_text, chr(1), 2) not in ('sum', 'average', 'fraction')
