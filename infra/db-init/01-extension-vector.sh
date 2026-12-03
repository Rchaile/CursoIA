#!/usr/bin/env bash
# Se ejecuta solo al inicializar un volumen pgdata vacío (docker-entrypoint-initdb.d).
# Es .sh (no .sql) porque .gitignore excluye *.sql para no versionar dumps.
# La migración inicial de Alembic NO debe crear la extensión otra vez (ver docker-compose.yml).
set -euo pipefail
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -c "CREATE EXTENSION IF NOT EXISTS vector;"
