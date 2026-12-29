-- Répartition des actions de chaque joueur sur le terrain, cumulée sur la saison
-- (app/analysis/data.py::player_zones). Repère : l'équipe attaque vers x croissant ;
-- y élevé = couloir gauche. Grille 16 × 12 (celle de PitchAPI).
{% set L = 16 %}{% set W = 12 %}
with cells as (
    select m.season, r.row -> 'player' ->> 'id' as player_id,
           trunc((c.cell ->> 0)::float8)::int as x, trunc((c.cell ->> 1)::float8)::int as y,
           (c.cell ->> 2)::float8 as actions
    from {{ source('raw', 'match_payloads') }} p
    join {{ ref('stg_matches') }} m on m.match_id = p.match_id
    cross join lateral jsonb_array_elements(
        case when jsonb_typeof(p.payload -> 'data' -> 'players') = 'array'
             then p.payload -> 'data' -> 'players' else '[]'::jsonb end) r(row)
    cross join lateral jsonb_array_elements(
        case when jsonb_typeof(r.row -> 'cells') = 'array' then r.row -> 'cells'
             else '[]'::jsonb end) c(cell)
    where p.endpoint = 'heatmaps' and p.availability = 'available'
      and jsonb_typeof(p.payload -> 'data') = 'object'
      and jsonb_typeof(r.row) = 'object'
      and coalesce(r.row -> 'player' ->> 'id', '') <> ''
      and jsonb_typeof(c.cell) = 'array' and jsonb_array_length(c.cell) = 3
),
shares as (
    select season, player_id, sum(actions) as total,
           sum(actions) filter (where x < {{ L }} / 3.0) as def,
           sum(actions) filter (where x >= {{ L }} / 3.0 and x < 2 * {{ L }} / 3.0) as mid,
           sum(actions) filter (where x >= 2 * {{ L }} / 3.0) as off,
           sum(actions) filter (where x >= {{ L }} * 0.84 and y >= {{ W }} * 0.2 and y < {{ W }} * 0.8) as box,
           sum(actions) filter (where y >= 2 * {{ W }} / 3.0) as lft,
           sum(actions) filter (where y >= {{ W }} / 3.0 and y < 2 * {{ W }} / 3.0) as axis,
           sum(actions) filter (where y < {{ W }} / 3.0) as rgt,
           sum(actions) filter (where y < {{ W }} * 0.2 or y >= {{ W }} * 0.8) as wide
    from cells
    group by 1, 2
)
select season, player_id, total,
       coalesce(def, 0) / total as zone_def, coalesce(mid, 0) / total as zone_mid,
       coalesce(off, 0) / total as zone_off, coalesce(box, 0) / total as zone_box,
       coalesce(lft, 0) / total as zone_left, coalesce(axis, 0) / total as zone_axis,
       coalesce(rgt, 0) / total as zone_right, coalesce(wide, 0) / total as zone_wide
from shares
where total >= 50
