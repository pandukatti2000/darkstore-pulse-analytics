-- =====================================================================
-- File:      28_store_zones.sql
-- Business question: Which part of Bengaluru is each store in, so results
--            can be compared by zone ("North vs South Bengaluru")?
-- Approach:  The data has coordinates per store but no zone, so the zone is
--            COMPUTED from the store's position relative to the city centre
--            (MG Road, 12.9757 N, 77.6056 E), one rule for every store:
--              1. km_north / km_east = offset from the centre in km
--                 (1 degree latitude = 111 km; longitude is scaled by
--                 cos(latitude): an equirectangular approximation, accurate
--                 to well under 1% at city scale).
--              2. km_from_centre <= 4  ->  'Central'.
--              3. Otherwise the compass bearing from the centre (0 = north,
--                 90 = east) is cut into eight 45-degree slices centred on
--                 the directions: North, North-East, East, South-East, South,
--                 South-West, West, North-West.
-- Output:    view mart.store_zones: one row per store (12 rows);
--            store_id, store_name, locality, zone, is_north, is_south, is_east,
--            is_west, km_from_centre, bearing_deg.
--            is_<side> marks the broad area: "South Bengaluru" = South, South-East
--            and South-West (is_south), and likewise for the other sides, so a
--            diagonal zone counts on both of its sides. Central is on no side.
--            Join it to any per-store view on store_id or store_name.
-- Caveats:   With 12 stores some zones are empty (no store lies to the West or
--            North-East); a question about them should say so, not guess.
--            The 4 km radius and the slice edges are judgement calls; change
--            them here only. Electronic City (bearing ~158) sits just past the
--            South-East/South edge at 157.5 degrees.
--            PG-specific: ATAN2/DEGREES/RADIANS exist in MySQL too; the ::numeric
--            casts would become CAST(... AS DECIMAL) and the BOOLEAN columns TINYINT.
-- =====================================================================

CREATE OR REPLACE VIEW mart.store_zones AS
WITH offsets AS (
    SELECT store_id, store_name, locality,
           (latitude - 12.9757) * 111.0                              AS km_north,
           (longitude - 77.6056) * 111.0 * COS(RADIANS(12.9757))     AS km_east
    FROM core.stores
),
polar AS (
    SELECT store_id, store_name, locality,
           SQRT(km_north * km_north + km_east * km_east)             AS km_from_centre,
           -- ATAN2(east, north) gives -180..180 with 0 = north; shift to 0..360
           CASE WHEN DEGREES(ATAN2(km_east, km_north)) < 0
                THEN DEGREES(ATAN2(km_east, km_north)) + 360
                ELSE DEGREES(ATAN2(km_east, km_north)) END           AS bearing_deg
    FROM offsets
)
SELECT store_id,
       store_name,
       locality,
       CASE WHEN km_from_centre <= 4    THEN 'Central'
            WHEN bearing_deg <  22.5    THEN 'North'
            WHEN bearing_deg <  67.5    THEN 'North-East'
            WHEN bearing_deg < 112.5    THEN 'East'
            WHEN bearing_deg < 157.5    THEN 'South-East'
            WHEN bearing_deg < 202.5    THEN 'South'
            WHEN bearing_deg < 247.5    THEN 'South-West'
            WHEN bearing_deg < 292.5    THEN 'West'
            WHEN bearing_deg < 337.5    THEN 'North-West'
            ELSE 'North' END                                         AS zone,
       -- broad sides: the 135-degree arc around each direction (the zone plus its two diagonals)
       km_from_centre > 4 AND (bearing_deg >= 292.5 OR bearing_deg < 67.5)  AS is_north,
       km_from_centre > 4 AND bearing_deg >= 112.5 AND bearing_deg < 247.5  AS is_south,
       km_from_centre > 4 AND bearing_deg >=  22.5 AND bearing_deg < 157.5  AS is_east,
       km_from_centre > 4 AND bearing_deg >= 202.5 AND bearing_deg < 337.5  AS is_west,
       ROUND(km_from_centre::numeric, 1)                             AS km_from_centre,
       ROUND(bearing_deg::numeric, 0)                                AS bearing_deg
FROM polar;
