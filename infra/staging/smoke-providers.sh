#!/usr/bin/env bash
set -euo pipefail
umask 077

for setting in STRIPE_API_KEY IX_STRIPE_SANDBOX_ACCOUNT IX_HUBSPOT_TOKEN IX_HUBSPOT_TEST_CONTACT \
  IX_HUBSPOT_PAYMENT_PROPERTY IX_SLACK_TOKEN IX_SLACK_TEST_CHANNEL; do
  if [[ -z ${!setting:-} ]]; then
    printf 'Missing provider-sandbox setting %s\n' "$setting" >&2
    exit 1
  fi
done
case $STRIPE_API_KEY in
  sk_test_*|rk_test_*) ;;
  *) printf 'A Stripe sandbox API key is required\n' >&2; exit 1 ;;
esac

work=$(mktemp -d)
compose=(docker compose --project-name "ix-provider-${GITHUB_RUN_ID:?run in GitHub Actions}" --env-file /dev/null)
stack_started=false
cleanup() {
  if [[ $stack_started == true ]]; then
    "${compose[@]}" down --volumes >/dev/null 2>&1 || true
  fi
  rm -rf -- "$work"
}
trap cleanup EXIT

archive=stripe_1.55.15_linux_x86_64.tar.gz
curl --fail --silent --show-error --location --retry 2 --max-time 30 \
  "https://github.com/stripe/stripe-cli/releases/download/v1.55.15/$archive" -o "$work/$archive"
(cd "$work" && printf '%s  %s\n' c9210819dfd19b5e077a0617af7a6eaffd8fb7295477f764d84eeee39f4e7e45 "$archive" | sha256sum --check)
tar -xzf "$work/$archive" -C "$work" stripe
chmod 0755 "$work/stripe"

export STRIPE_DEVICE_NAME=integratex-ci
if ! IX_STRIPE_WEBHOOK_SECRET=$(timeout 30 "$work/stripe" --color off listen --print-secret 2>"$work/stripe.log") \
  || [[ ! $IX_STRIPE_WEBHOOK_SECRET =~ ^whsec_[a-zA-Z0-9]+$ ]]; then
  printf 'Stripe CLI could not obtain a signing secret for the test listener\n' >&2
  exit 1
fi
printf '::add-mask::%s\n' "$IX_STRIPE_WEBHOOK_SECRET"
export IX_STRIPE_WEBHOOK_SECRET
export INTEGRATEX_MODE=local IX_CONNECTOR_MODE=provider IX_STRIPE_TENANT=ix_provider_ci
export IX_TOKEN_ISSUER=ix-provider-ci IX_TOKEN_AUDIENCE=ix-provider-ci
IX_LOCAL_SIGNING_KEY=$(openssl rand -hex 32)
export IX_LOCAL_SIGNING_KEY
printf '::add-mask::%s\n' "$IX_LOCAL_SIGNING_KEY"

stack_started=true
if ! "${compose[@]}" up --build -d --wait --wait-timeout 120 backend worker dispatcher >"$work/compose.log" 2>&1 \
  || ! "${compose[@]}" exec -T backend alembic check >"$work/migrations.log" 2>&1 \
  || ! "${compose[@]}" cp "$work/stripe" backend:/tmp/ix-stripe >"$work/copy.log" 2>&1; then
  printf 'The disposable Compose stack, migrations, or Stripe CLI setup failed\n' >&2
  exit 1
fi

printf '%s\n' "$STRIPE_API_KEY" | "${compose[@]}" exec -T \
  -e IX_STRIPE_SANDBOX_ACCOUNT -e IX_STRIPE_SANDBOX_CURRENCY -e STRIPE_DEVICE_NAME backend \
  python -m scripts.provider_smoke >"$work/receipt.json"
{
  printf '## IntegrateX provider sandbox receipt\n\n'
  printf 'Commit `%s`. The API and test infrastructure ran on this disposable CI runner.\n\n' "$GITHUB_SHA"
  printf '```json\n'
  cat "$work/receipt.json"
  printf '```\n'
} >> "$GITHUB_STEP_SUMMARY"
