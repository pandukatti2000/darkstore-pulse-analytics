-- =====================================================================
-- File:      03_readonly_role.sql
-- Purpose:   Create the login role used by the "Ask DarkStore" assistant.
--            It can only SELECT from the core and mart schemas.
-- Run ONCE, in psql, as the postgres superuser (psql meta-commands below):
--     psql -U postgres -d darkstore_pulse -f sql/03_readonly_role.sql
-- The last line prompts you for the new role's password (typed, not echoed,
-- never stored in a file). Then put it in .env as READONLY_DATABASE_URL.
-- Safety layers (defence in depth):
--   1. Privileges: only USAGE on core/mart + SELECT on their tables/views
--      (sql/04_readonly_grants.sql). No access to raw, no CREATE anywhere.
--   2. Role settings: read-only transactions, 5 s statement timeout,
--      idle-transaction timeout, max 5 connections.
--   3. The assistant's sqlglot validator (assistant/sql_guard.py) rejects
--      anything that is not a single SELECT on core/mart, and adds a LIMIT.
-- PG-specific: roles/ALTER ROLE SET. MySQL: CREATE USER ... ; GRANT SELECT ON db.* ;
--              MAX_EXECUTION_TIME hint / max_execution_time variable.
-- =====================================================================

CREATE ROLE darkstore_readonly WITH
    LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS
    CONNECTION LIMIT 5;

-- Defaults applied to every session of this role.
ALTER ROLE darkstore_readonly SET default_transaction_read_only = on;
ALTER ROLE darkstore_readonly SET statement_timeout = '5s';
ALTER ROLE darkstore_readonly SET idle_in_transaction_session_timeout = '30s';
ALTER ROLE darkstore_readonly SET search_path = mart, core;

GRANT CONNECT ON DATABASE darkstore_pulse TO darkstore_readonly;

-- Schema/table grants live in their own idempotent file, because rebuilding
-- core (sql/02) drops the schema and its grants; run_sql.py re-applies it.
\ir 04_readonly_grants.sql

-- Prompts for the password (psql meta-command; input is not echoed).
\password darkstore_readonly
