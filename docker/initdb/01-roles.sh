#!/usr/bin/env bash
# Creates the loan and eval databases (dev + test), one owner role (migrations)
# and one app role (runtime) per side. Runs once, on first container start.
set -euo pipefail

psql_super() { psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" "$@"; }

psql_super --dbname postgres <<SQL
CREATE ROLE loan_owner LOGIN PASSWORD 'loan_owner_dev';
CREATE ROLE loan_app   LOGIN PASSWORD 'loan_app_dev';
CREATE ROLE eval_owner LOGIN PASSWORD 'eval_owner_dev';
CREATE ROLE eval_app   LOGIN PASSWORD 'eval_app_dev';
SQL

# create_database <database> <owner role> <app role>
create_database() {
  local db="$1" owner="$2" app="$3"
  psql_super --dbname postgres <<SQL
CREATE DATABASE $db OWNER $owner;
REVOKE CONNECT, TEMPORARY ON DATABASE $db FROM PUBLIC;
GRANT CONNECT ON DATABASE $db TO $owner, $app;
SQL
  psql_super --dbname "$db" <<SQL
ALTER SCHEMA public OWNER TO $owner;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO $app;
ALTER DEFAULT PRIVILEGES FOR ROLE $owner IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO $app;
ALTER DEFAULT PRIVILEGES FOR ROLE $owner IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO $app;
SQL
}

for suffix in "" "_test"; do
  create_database "kartavya_loan$suffix" loan_owner loan_app
  create_database "kartavya_eval$suffix" eval_owner eval_app
done
