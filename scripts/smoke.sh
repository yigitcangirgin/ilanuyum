#!/usr/bin/env bash
# Brings up the whole Compose stack and checks that a job posting is processed by the worker.
set -euo pipefail

BASE=${BASE:-http://localhost:8000}
EMAIL="smoke-$(date +%s)@example.com"
PASSWORD="smoke-password-123"

cleanup() {
  status=$?
  if [ "$status" -ne 0 ]; then
    docker compose ps
    docker compose logs --no-color --tail 80 api worker
  fi
  docker compose down -v
  exit "$status"
}
trap cleanup EXIT

docker compose up -d --build --wait

json() { python3 -c "import json, sys; print(json.load(sys.stdin)$1)"; }

curl -fsS -X POST "$BASE/auth/register" -H 'Content-Type: application/json' \
  -d "{\"email\": \"$EMAIL\", \"password\": \"$PASSWORD\"}" > /dev/null
TOKEN=$(curl -fsS -X POST "$BASE/auth/login" -d "username=$EMAIL&password=$PASSWORD" | json "['access_token']")
AUTH="Authorization: Bearer $TOKEN"

APP_ID=$(curl -fsS -X POST "$BASE/applications" -H "$AUTH" -H 'Content-Type: application/json' \
  -d '{"company": "Acme", "position": "Backend Developer", "job_description": "Junior Python developer with FastAPI, PostgreSQL and Docker."}' \
  | json "['id']")

for _ in $(seq 1 20); do
  SKILLS=$(curl -fsS "$BASE/applications/$APP_ID" -H "$AUTH" | json ".get('skills')")
  if [ "$SKILLS" != "None" ]; then
    break
  fi
  sleep 1
done
echo "skills: $SKILLS"
[ "$SKILLS" = "['Docker', 'FastAPI', 'PostgreSQL', 'Python']" ]

WORKER_LOGS=$(docker compose logs --no-color worker)
grep -q "extract_application_skills.*succeeded" <<< "$WORKER_LOGS"
echo "worker processed the job"

TOP_COUNT=$(curl -fsS "$BASE/applications/skills/stats" -H "$AUTH" | json "[0]['count']")
[ "$TOP_COUNT" = "1" ]
echo "smoke test passed"
