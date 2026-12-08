-- =====================================================================
-- File:      00_create_schemas.sql
-- Purpose:   Create the three layers of the warehouse.
--              raw  : verbatim copies of the generated CSVs (all TEXT, dirty)
--              core : typed, cleaned, constrained tables (built in 10_* files)
--              mart : views that the dashboard reads (built in 9x_* files)
-- Approach:  Classic ELT layering: load first, then clean inside the database so
--            every cleaning decision is visible as SQL.
-- Caveats:   Re-running drops and recreates all three schemas (CASCADE).
-- =====================================================================

DROP SCHEMA IF EXISTS mart CASCADE;
DROP SCHEMA IF EXISTS core CASCADE;
DROP SCHEMA IF EXISTS raw  CASCADE;

CREATE SCHEMA raw;
CREATE SCHEMA core;
CREATE SCHEMA mart;
