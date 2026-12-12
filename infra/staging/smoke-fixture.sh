#!/usr/bin/env bash
# Run at the repository root in a disposable CI environment.
set -euo pipefail

export IX_STAGING_PROJECT="ix-stage-fixture-${GITHUB_RUN_ID:?run in a disposable CI job}"
# Reserve the standard web ports for the CI host.
export IX_STAGING_HTTP_BIND=127.0.0.1:18081
export IX_STAGING_HTTPS_BIND=127.0.0.1:18443
compose=(docker compose --project-name "$IX_STAGING_PROJECT" --env-file /dev/null
  -f docker-compose.yml -f docker-compose.staging.yml)
scratch="$(mktemp -d)"
cleanup() {
  local status=$?
  if (( status )); then
    "${compose[@]}" ps -a || true
    "${compose[@]}" logs --tail=50 || true
  fi
  "${compose[@]}" down --volumes || true
  rm -rf "$scratch"
}
trap cleanup EXIT

# Reproduce the permissions of a checkout made under umask 077.
chmod -R go-rwx backend/app backend/migrations backend/scripts backend/alembic.ini
bash infra/staging/start.sh /dev/null
"${compose[@]}" exec -T backend sh -ec '
  test "$(id -u)" = 10001
  test -r /app/alembic.ini
  test -r /app/migrations/env.py
'

for attempt in {1..20}; do
  if "${compose[@]}" exec -T stripe-ingress cat /data/caddy/pki/authorities/local/root.crt > "$scratch/ca.pem" 2>/dev/null; then
    break
  fi
  sleep 1
done
edge=(curl --silent --show-error --max-time 10 --cacert "$scratch/ca.pem")
private=(curl --silent --show-error --max-time 10)
edge_origin=https://localhost:18443
webhook="$edge_origin/api/runtime/webhooks/stripe"
api=http://127.0.0.1:8000/api/runtime

expect_http() {
  local expected="$1" actual
  shift
  actual=$("$@" --output "$scratch/body.json" --write-out '%{http_code}')
  if [[ "$actual" != "$expected" ]]; then
    printf 'Expected HTTP %s, got %s\n' "$expected" "$actual" >&2
    return 1
  fi
}

wait_ready() {
  curl --fail --silent --show-error --retry 20 --retry-all-errors --retry-delay 1 \
    --max-time 5 http://127.0.0.1:8000/ready >/dev/null
}

submit_fixture() {
  local expected="$1" payment="$2" signature
  # Use the existing local-only signing helper with a disposable CI secret.
  "${compose[@]}" exec -T -e INTEGRATEX_MODE=local backend python - "$payment" > "$scratch/fixture" <<'PY'
import sys
from scripts.local_fixture import signed

delivery = signed(sys.argv[1])
print(delivery["headers"]["Stripe-Signature"])
print(delivery["content"].decode())
PY
  { IFS= read -r signature; cat; } < "$scratch/fixture" > "$scratch/payload-with-newline"
  # The signed payload has no final newline.
  head -c -1 "$scratch/payload-with-newline" > "$scratch/payload"
  expect_http "$expected" "${edge[@]}" --header "Stripe-Signature: $signature" \
    --header 'Content-Type: application/json' --data-binary "@$scratch/payload" "$webhook"
}

wait_for_approval() {
  local run_id="$1" database="${2:-integratex}" state
  [[ "$run_id" =~ ^run_[0-9a-f]{32}$ ]]
  for attempt in {1..40}; do
    state=$("${compose[@]}" exec -T postgres psql -U integratex -d "$database" -Atc \
      "SELECT r.status || ':' || a.status || ':' ||
       (SELECT count(*) FROM ix_orders WHERE run_id = r.id) || ':' ||
       (SELECT count(*) FROM ix_stub_effects WHERE run_id = r.id)
       FROM ix_runs r JOIN ix_approvals a ON a.run_id = r.id WHERE r.id = '$run_id'")
    if [[ "$state" == "waiting_approval:pending:1:0" ]]; then
      return 0
    fi
    sleep 1
  done
  printf 'Workflow did not persist one order and a pending approval before effects\n' >&2
  return 1
}

wait_ready
expect_http 400 "${edge[@]}" --header 'Stripe-Signature: invalid' --data-binary '{}' "$webhook"
jq -e '.detail == "Invalid Stripe event or signature"' "$scratch/body.json" >/dev/null
expect_http 404 "${edge[@]}" "$edge_origin/ready"
expect_http 404 "${edge[@]}" "$edge_origin/api/runtime/operations"
expect_http 404 "${edge[@]}" "$edge_origin/?runtime"
submit_fixture 202 staging_first
first_run=$(jq -er 'select(.status == "accepted").runId' "$scratch/body.json")
expect_http 404 "${edge[@]}" "$edge_origin/api/runtime/runs/$first_run"
expect_http 404 "${edge[@]}" -X POST "$edge_origin/api/runtime/runs/$first_run/decision/approved"
expect_http 401 "${private[@]}" "$api/runs/$first_run"
expect_http 401 "${private[@]}" -X POST "$api/runs/$first_run/decision/approved"
wait_for_approval "$first_run"

# The startup helper can recreate application containers during recovery.
"${compose[@]}" logs --no-color backend > "$scratch/intake.log"
"${compose[@]}" stop postgres redis
bash infra/staging/start.sh /dev/null
wait_ready
submit_fixture 200 staging_first
jq -e --arg run "$first_run" '. == {status: "duplicate", runId: $run}' "$scratch/body.json" >/dev/null
wait_for_approval "$first_run"
submit_fixture 202 staging_second
second_run=$(jq -er 'select(.status == "accepted").runId' "$scratch/body.json")
[[ "$first_run" != "$second_run" ]]
wait_for_approval "$second_run"

# Restore into a separate database inside the disposable fixture project.
# The API keeps using the original database throughout the drill.
"${compose[@]}" exec -T postgres pg_dump -U integratex -d integratex --format=custom --no-owner --no-privileges > "$scratch/staging.dump"
"${compose[@]}" exec -T postgres createdb -U integratex integratex_restore
"${compose[@]}" exec -T postgres pg_restore -U integratex -d integratex_restore \
  --no-owner --no-privileges --exit-on-error --single-transaction < "$scratch/staging.dump"
wait_for_approval "$first_run" integratex_restore
wait_for_approval "$second_run" integratex_restore

# This confirms run-level correlation without copying the logs or public payloads into the summary.
"${compose[@]}" logs --no-color worker > "$scratch/worker.log"
if ! grep -Fq "stripe_intake run_id=$first_run status=accepted" "$scratch/intake.log"; then
  printf 'Missing API intake log for accepted fixture\n' >&2
  exit 1
fi
if ! grep -Fq "workflow_event run_id=$second_run kind=step_succeeded step=order" "$scratch/worker.log"; then
  printf 'Missing worker order log for fixture after restart\n' >&2
  exit 1
fi

# Exercise the loopback listener used behind a host-terminated HTTPS tunnel.
compose+=(-f docker-compose.staging-tunnel.yml)
"${compose[@]}" config --quiet
"${compose[@]}" up -d --no-deps --wait --wait-timeout 30 stripe-ingress
ingress_id=$("${compose[@]}" ps -q stripe-ingress)
docker inspect --format '{{json .HostConfig.PortBindings}}' "$ingress_id" | jq --exit-status   '. == {"80/tcp": [{"HostIp": "127.0.0.1", "HostPort": "8080"}]}' >/dev/null
tunnel_origin=http://127.0.0.1:8080
edge=(curl --silent --show-error --retry 5 --retry-all-errors --retry-delay 1 --max-time 10
  --header 'Host: integratex-test.example.ts.net' --header 'X-Forwarded-Proto: https')
webhook="$tunnel_origin/api/runtime/webhooks/stripe"
expect_http 404 "${edge[@]}" "$tunnel_origin/?runtime"
expect_http 404 "${edge[@]}" "$tunnel_origin/api/runtime/runs/$first_run"
expect_http 404 "${edge[@]}" -X POST "$tunnel_origin/api/runtime/runs/$first_run/decision/approved"
expect_http 400 "${edge[@]}" --header 'Stripe-Signature: invalid' --data-binary '{}' "$webhook"
submit_fixture 200 staging_first
jq -e --arg run "$first_run" '. == {status: "duplicate", runId: $run}' "$scratch/body.json" >/dev/null

cat >> "${GITHUB_STEP_SUMMARY}" <<'SUMMARY'
## Staging profile verification on a disposable runner

- PostgreSQL migrations and worker / dispatcher readiness passed after building from owner-only backend source. The non-root API user could read the Alembic configuration and migration entry point.
- The HTTPS edge accepted signed fixture traffic and rejected an invalid signature. The test trusted Caddy's runner-local CA.
- The public edge hid receipts, approval, operations, and the console. The private API rejected unauthenticated receipt and approval requests.
- A pending run retained one order and zero connector effects after PostgreSQL and Redis were stopped and restarted with the startup helper. Replaying the signed fixture returned the original run. A new run reached approval after recovery.
- A PostgreSQL backup restored to a separate database. Both fixture runs retained one order each, pending approvals, and zero connector effects in the restored database.
- Intake and worker logs were correlated by run ID.
- Behind a tunnel, the loopback HTTP ingress kept the same allowlist and replay behavior. CI emulated the tunnel hop and checked Docker port bindings.

This run used Stripe-format signed fixtures and controlled connector stubs. It verified the staging configuration on a temporary runner.
SUMMARY
