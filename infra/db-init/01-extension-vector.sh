#!/usr/bin/env bash
# Se ejecuta solo al inicializar un volumen pgdata vacío (docker-entrypoint-initdb.d).
# Es .sh (no .sql) porque .gitignore excluye *.sql para no versionar dumps.
# ADR-008 (docs/13): initdb crea la extensión en volúmenes nuevos y la migración inicial
# de Alembic también ejecuta `CREATE EXTENSION IF NOT EXISTS vector` como red de seguridad
# idempotente (volúmenes ya inicializados o bases creadas sin este script).
set -euo pipefail
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -c "CREATE EXTENSION IF NOT EXISTS vector;"
