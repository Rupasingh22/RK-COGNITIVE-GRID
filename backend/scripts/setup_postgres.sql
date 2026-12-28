-- =============================================================================
-- RK-COGNITIVE-GRID — Safe, Idempotent PostgreSQL Setup Script
-- =============================================================================
-- Run locally in psql as postgres superuser:
--   psql -U postgres -h 127.0.0.1 -p 5432 -f D:\new-project\RK-COGNITIVE-GRID\backend\scripts\setup_postgres.sql
--
-- Creates ONLY if missing (never drops, alters, or overwrites existing objects):
--   1. Dedicated non-superuser role: rk_grid_app
--   2. Development database:         rk_cognitive_grid
--   3. Test database:                rk_cognitive_grid_test
--   4. Enables pgvector extension ONLY inside those two databases.
--
-- Does NOT touch any existing databases or roles (e.g., RK-NEURAL-OS).
-- =============================================================================

-- 1. Create dedicated non-superuser role if missing (without storing password here)
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rk_grid_app') THEN
        CREATE ROLE rk_grid_app WITH
            LOGIN
            NOSUPERUSER
            NOCREATEDB
            NOCREATEROLE
            NOREPLICATION;
        RAISE NOTICE 'Created role rk_grid_app. Set its password locally with: \password rk_grid_app';
    ELSE
        RAISE NOTICE 'Role rk_grid_app already exists — left unchanged.';
    END IF;
END
$$;

-- 2. Create development & test databases only if they do not already exist
SELECT 'CREATE DATABASE rk_cognitive_grid OWNER rk_grid_app'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'rk_cognitive_grid')\gexec

SELECT 'CREATE DATABASE rk_cognitive_grid_test OWNER rk_grid_app'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'rk_cognitive_grid_test')\gexec

-- 3. Enable pgvector ONLY in RK-COGNITIVE-GRID databases
\c rk_cognitive_grid
CREATE EXTENSION IF NOT EXISTS vector;
GRANT ALL PRIVILEGES ON DATABASE rk_cognitive_grid TO rk_grid_app;
GRANT ALL ON SCHEMA public TO rk_grid_app;

\c rk_cognitive_grid_test
CREATE EXTENSION IF NOT EXISTS vector;
GRANT ALL PRIVILEGES ON DATABASE rk_cognitive_grid_test TO rk_grid_app;
GRANT ALL ON SCHEMA public TO rk_grid_app;
