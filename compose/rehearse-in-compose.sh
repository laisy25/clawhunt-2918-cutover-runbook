#!/usr/bin/env bash
# Full cutover rehearsal against the docker compose stack (sample service + PostgreSQL 16 + Redis 7).
# Runs on the runner/host: docker is available there, so the app container can be recreated with a
# new image tag at the deploy step, which is exactly what the runbook asks for.
set -euo pipefail

STAMP=$(date -u +%Y%m%dT%H%M%SZ)
TAG="prod-${STAMP}"
PREVIOUS="prod-2026-11-29-0001-rehearsal"
export IMAGE_TAG="$TAG"
export PREVIOUS_TAG="$PREVIOUS"
export DATABASE_URL="postgresql+psycopg://rehearsal:rehearsal@127.0.0.1:5433/prod"
export STAGE_DATABASE_URL="postgresql+psycopg://rehearsal:rehearsal@127.0.0.1:5433/stage"
export REDIS_URL="redis://127.0.0.1:6390/0"
export BASE_URL="http://127.0.0.1:8000"
export PGPASSWORD=rehearsal

mkdir -p evidence

echo "== validate the compose file =="
docker compose -f compose/docker-compose.yml config --quiet

echo "== stack up (build the sample service, start postgres 16 and redis 7) =="
docker compose -f compose/docker-compose.yml up -d --build

echo "== wait for postgres =="
for attempt in $(seq 1 90); do
  if docker compose -f compose/docker-compose.yml exec -T postgres pg_isready -U rehearsal -d stage >/dev/null 2>&1; then
    echo "postgres ready after ${attempt} attempt(s)"
    break
  fi
  sleep 2
done

echo "== wait for redis =="
for attempt in $(seq 1 60); do
  if docker compose -f compose/docker-compose.yml exec -T redis redis-cli ping | grep -q PONG; then
    echo "redis ready after ${attempt} attempt(s)"
    break
  fi
  sleep 2
done

echo "== record the server versions under test =="
docker compose -f compose/docker-compose.yml exec -T postgres psql -U rehearsal -d stage -c "SELECT version();" | tee evidence/postgres-version.txt
docker compose -f compose/docker-compose.yml exec -T redis redis-server --version | tee evidence/redis-version.txt

echo "== create the production database and extensions =="
docker compose -f compose/docker-compose.yml exec -T postgres psql -U rehearsal -d stage -c "CREATE DATABASE prod;" || true
for db in stage prod; do
  docker compose -f compose/docker-compose.yml exec -T postgres     psql -U rehearsal -d "$db" -c "CREATE EXTENSION IF NOT EXISTS pg_trgm; CREATE EXTENSION IF NOT EXISTS pgcrypto;"
done

echo "== schema to the pre-window revision (0001) on both databases =="
DATABASE_URL="$STAGE_DATABASE_URL" python -m alembic upgrade 0001
DATABASE_URL="$DATABASE_URL" python -m alembic upgrade 0001

echo "== fictional staged dataset =="
python -m scripts.seed_stage --url "$STAGE_DATABASE_URL"

echo "== timed runbook rehearsal (compose stack) =="
python -m scripts.rehearse --mode compose --compose-file compose/docker-compose.yml \
  --base-url http://127.0.0.1:8000 --observe-seconds 20 | tee evidence/rehearsal-in-compose.txt

echo "== compose logs =="
docker compose -f compose/docker-compose.yml logs --no-color > evidence/compose-logs.txt || true
echo "artifact tag: $TAG"
