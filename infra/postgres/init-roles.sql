-- Least-privilege PostgreSQL role template for AutoLead AI production.
-- Run as a PostgreSQL superuser during initial database provisioning.
-- Replace placeholder passwords before applying in production.

-- 1. Application runtime role (DML only; no DDL / superuser privileges)
DO $$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'autolead_app') THEN
    CREATE ROLE autolead_app WITH LOGIN PASSWORD 'CHANGE_ME_APP_PASSWORD';
  END IF;
END $$;

GRANT CONNECT ON DATABASE autolead_ai TO autolead_app;
GRANT USAGE ON SCHEMA public TO autolead_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO autolead_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO autolead_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO autolead_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO autolead_app;

-- 2. Read-only analytics role (for DealerCopilot constrained SQL queries)
DO $$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'autolead_readonly') THEN
    CREATE ROLE autolead_readonly WITH LOGIN PASSWORD 'CHANGE_ME_READONLY_PASSWORD';
  END IF;
END $$;

GRANT CONNECT ON DATABASE autolead_ai TO autolead_readonly;
GRANT USAGE ON SCHEMA public TO autolead_readonly;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO autolead_readonly;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT SELECT ON TABLES TO autolead_readonly;
