#!/usr/bin/env bash
set -euo pipefail

if [[ $# -lt 1 || $# -gt 2 || ( $# -eq 2 && $2 != --tunnel ) ]]; then
  echo "Usage: bash infra/staging/start.sh /path/to/staging.env [--tunnel]" >&2
  exit 2
fi

env_file="$(cd -- "$(dirname -- "$1")" && pwd)/$(basename -- "$1")"
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.."

stage=(docker compose --project-name "${IX_STAGING_PROJECT:-integratex-staging}" --env-file "$env_file"
  -f docker-compose.yml -f docker-compose.staging.yml)
if [[ ${2:-} == --tunnel ]]; then
  stage+=(-f docker-compose.staging-tunnel.yml)
fi

"${stage[@]}" config --quiet
"${stage[@]}" up --build -d --wait --wait-timeout 120 backend worker dispatcher frontend
"${stage[@]}" exec -T backend alembic check
curl --fail --silent --show-error --retry 15 --retry-all-errors --retry-delay 2 --max-time 5 \
  --output /dev/null http://127.0.0.1:8000/ready
printf 'Private readiness passed at %s UTC\n' "$(date -u +%FT%TZ)"
"${stage[@]}" up -d --wait --wait-timeout 120 stripe-ingress
"${stage[@]}" ps
