-- A database user for Grafana. It can read the numbers of the jobs, but not the reports,
-- and it can change nothing. This file may run many times.
\set ON_ERROR_STOP on
SELECT to_regclass('tries') IS NULL AS is_new \gset
\if :is_new
    \warn 'Problem: the database is still empty. Start the backend or the worker once, then try again.'
    SELECT 1 / 0;
\endif
SELECT NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'monitoring') AS is_missing \gset
\if :is_missing
    CREATE ROLE monitoring;
\endif
ALTER ROLE monitoring LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE CONNECTION LIMIT 5
    PASSWORD :'password';
ALTER ROLE monitoring SET default_transaction_read_only = on;
ALTER ROLE monitoring SET statement_timeout = '5s';
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM monitoring;
GRANT SELECT ON tries TO monitoring;
-- Not "report" and "error": they can hold text from a log.
GRANT SELECT (id, repository, run_id, run_attempt, status, tries, created_at, started_at,
    finished_at) ON jobs TO monitoring;
