-- Minutes positives et au plus 130 par match joué (prolongations comprises)
select * from {{ ref('player_season') }}
where total_minutes < 0 or total_minutes > appearances * 130
