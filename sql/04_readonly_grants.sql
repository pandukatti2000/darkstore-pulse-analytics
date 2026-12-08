-- =====================================================================
-- File:      04_readonly_grants.sql
-- Purpose:   (Re)grant darkstore_readonly SELECT on core and mart only.
-- Approach:  Idempotent; does nothing if the role does not exist yet.
--            scripts/run_sql.py runs it after --all-cleaning (sql/02 drops
--            schema core, which drops its grants) and after --all-analyses
--            (new mart views need a grant).
-- Caveats:   PG-specific: DO block, GRANT ... ON ALL TABLES IN SCHEMA.
--            MySQL: GRANT SELECT ON darkstore_pulse.* TO 'darkstore_readonly'@'%';
-- =====================================================================
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'darkstore_readonly') THEN
        REVOKE ALL ON SCHEMA public FROM darkstore_readonly;
        IF EXISTS (SELECT 1 FROM pg_namespace WHERE nspname = 'raw') THEN   -- raw is not deployed to Neon
            REVOKE ALL ON SCHEMA raw FROM darkstore_readonly;
        END IF;
        GRANT USAGE ON SCHEMA core, mart TO darkstore_readonly;
        GRANT SELECT ON ALL TABLES IN SCHEMA core, mart TO darkstore_readonly;  -- includes views
        RAISE NOTICE 'darkstore_readonly: SELECT granted on core and mart';
    ELSE
        RAISE NOTICE 'darkstore_readonly does not exist yet; run sql/03_readonly_role.sql';
    END IF;
END
$$;
