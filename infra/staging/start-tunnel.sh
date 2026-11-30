#!/usr/bin/env bash
set -euo pipefail

case "${1:---check}" in
  --check|--start) ;;
  *) printf 'Usage: %s [--check|--start]\n' "$0" >&2; exit 2 ;;
esac

fail() {
  printf '%s\n' "$1" >&2
  exit 1
}

command -v docker >/dev/null || fail 'Install and open Docker Desktop (or start your local Docker Engine).'
docker compose version --short
docker_host=${DOCKER_HOST:-$(docker context inspect --format '{{.Endpoints.docker.Host}}')}
[[ "$docker_host" == unix://* ]] || fail 'Select your local Docker context before running staging.'
docker info --format 'Docker Engine {{.ServerVersion}}' || fail 'Start the local Docker Engine.'

tailscale_bin=$(command -v tailscale || true)
if [[ -z "$tailscale_bin" && -x /Applications/Tailscale.app/Contents/MacOS/Tailscale ]]; then
  tailscale_bin=/Applications/Tailscale.app/Contents/MacOS/Tailscale
fi
[[ -n "$tailscale_bin" ]] || fail 'Install and sign in to the Tailscale client on this host.'
"$tailscale_bin" status >/dev/null || fail 'Connect this host to your Tailscale network.'
printf 'Local Docker and Tailscale are ready.\n'
[[ "${1:---check}" == --start ]] || exit 0

cd "$(dirname "${BASH_SOURCE[0]}")/../.."
secrets_file=${IX_STAGING_ENV_FILE:-"$HOME/.config/integratex/staging.env"}
[[ -f "$secrets_file" ]] || fail 'Create the private staging environment file described in docs/STAGING.md.'
compose=(docker compose --project-name integratex-staging --env-file "$secrets_file"
  -f docker-compose.yml -f docker-compose.staging.yml -f docker-compose.staging-tunnel.yml)

"${compose[@]}" config --quiet
"${compose[@]}" up --build -d --wait --wait-timeout 120 backend worker dispatcher frontend stripe-ingress
"${compose[@]}" exec -T backend alembic check
curl --fail --silent --show-error --retry 20 --retry-connrefused --retry-delay 1 \
  --max-time 5 http://127.0.0.1:8000/ready >/dev/null
port=$("${compose[@]}" port stripe-ingress 80)
[[ "$port" == '127.0.0.1:8080' ]] || fail 'Stripe ingress must bind to 127.0.0.1:8080.'

status=$(curl --silent --show-error --output /dev/null --max-time 5 --write-out '%{http_code}' \
  http://127.0.0.1:8080/ready)
[[ "$status" == 404 ]] || fail 'Stripe ingress must block access to readiness.'
status=$(curl --silent --show-error --output /dev/null --max-time 5 --write-out '%{http_code}' \
  --header 'Content-Type: application/json' --header 'Stripe-Signature: invalid' --data '{}' \
  http://127.0.0.1:8080/api/runtime/webhooks/stripe)
[[ "$status" == 400 ]] || fail 'Stripe ingress must reject the invalid signature.'
printf 'Staging is ready on loopback. Follow docs/STAGING.md to publish the Stripe HTTPS endpoint.\n'
