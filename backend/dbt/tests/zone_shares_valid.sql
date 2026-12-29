-- Les parts sont entre 0 et 1, et les trois tiers du terrain font 100 %
select * from {{ ref('player_zones') }}
where least(zone_def, zone_mid, zone_off, zone_box, zone_left, zone_axis, zone_right, zone_wide) < 0
   or greatest(zone_def, zone_mid, zone_off, zone_box, zone_left, zone_axis, zone_right, zone_wide) > 1
   or abs(zone_def + zone_mid + zone_off - 1) > 1e-6
   or abs(zone_left + zone_axis + zone_right - 1) > 1e-6
