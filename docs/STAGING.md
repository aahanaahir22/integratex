# Deploy and verify IntegrateX staging

Use an authorized Docker host with persistent disk. For direct HTTPS, use a Linux host with a DNS name and inbound TCP 80 and 443. An existing Mac or Linux computer can use the loopback tunnel option below. Use the DNS name and host approved for this project. Keep staging state and credentials separate from any existing Compose project. The [public demo](https://aahanaahir22.github.io/integratex/) is hosted independently.

The [staging overlay](../docker-compose.staging.yml) adds HTTPS for the signed Stripe webhook. The API and operator console use loopback ports 8000 and 5173. Use a trusted SSH connection to reach the console remotely. PostgreSQL and Redis use private container networking. Caddy persists its certificate state and serves only the Stripe POST route on the public hostname.

## Verify before a production rollout

This runbook uses Stripe sandbox events. The current webhook rejects live Stripe events. Keep the sandbox deployment and its provider credentials separate from a customer deployment.

- Run the [staging fixture workflow](../.github/workflows/workflow-receipt.yml) on the release candidate. It tests ingress, access control, restart, replay, and backup restore in a disposable environment.
- On the authorized staging host, verify a signed sandbox payment, approval, provider readbacks, and replay. Repeat health and receipt checks after a host reboot, and time recovery.
- Monitor the public HTTPS path and the authenticated runtime separately. Check private readiness, dispatcher and worker heartbeats, and the age of pending work. Test one alert end to end and record who responds.
- Record the monitoring interval, observation window, pass count, missed samples, and the source of inconclusive responses. A periodic probe establishes reachability at the times sampled. A signed workflow check provides separate evidence that intake and execution worked.
- Before accepting customer traffic, validate live-provider configuration, tenant-scoped credentials, rollback, and access in a separately authorized release.

## Configure the host

Set these values in a file owned by the deployment operator outside the checkout with mode `0600`. Use a new hex password from `openssl rand -hex 32` for the PostgreSQL volume. On an existing volume, change the database role and its application configuration together if rotating the password. Keep the file contents and rendered Compose configuration out of deployment logs.

| Variables | Expected values |
|---|---|
| `IX_STAGING_HOST` | For direct HTTPS, the staging DNS name pointed at the host. With the tunnel overlay, use `localhost` in the Compose environment file and set Stripe’s destination to the tunnel’s HTTPS hostname. |
| `IX_STAGING_DB_PASSWORD` | Unique hex password. |
| `IX_STRIPE_TENANT`, `IX_TOKEN_ISSUER`, `IX_TOKEN_AUDIENCE`, `IX_JWKS_URL` | Dedicated tenant and HTTPS issuer/JWKS for RS256 tokens. Claims include `sub`, `org_id`, `role`, and `exp`. The tenant matches `org_id`. Use an `approver` token to approve and an `auditor` token for receipt reads when available. |
| `IX_STRIPE_WEBHOOK_SECRET` | Signing secret of the Stripe sandbox destination accepting `payment_intent.succeeded`. The destination is `https://<staging-host>/api/runtime/webhooks/stripe`. |
| `IX_CONNECTOR_MODE` | `stub` for isolated fixture checks or `provider` for the designated service test accounts. |
| `IX_HUBSPOT_TOKEN`, `IX_HUBSPOT_TEST_CONTACT`, `IX_HUBSPOT_PAYMENT_PROPERTY` | Dedicated test account credential with read and write access to contacts, a test contact ID, and the internal name of the writable test property. |
| `IX_SLACK_TOKEN`, `IX_SLACK_TEST_CHANNEL` | Test app bot token and a dedicated quiet channel that the bot has joined. The bot needs `chat:write` and the history scope for the channel type. |

Export no deployment settings in the invoking shell that override the selected secret file. Start without exposing the public route until the test destination and credentials are ready. At the repository root on the staging host, run:

```bash
stage=(docker compose --project-name integratex-staging \
  --env-file "$HOME/.config/integratex/staging.env" \
  -f docker-compose.yml -f docker-compose.staging.yml)

"${stage[@]}" config --quiet
"${stage[@]}" up --build -d --wait --wait-timeout 120 backend worker dispatcher frontend
"${stage[@]}" exec -T backend alembic check
curl --fail --silent --retry 20 --retry-connrefused --retry-delay 1 http://127.0.0.1:8000/ready
"${stage[@]}" up -d stripe-ingress
```

On the operator's computer, open the SSH forward below, then visit `http://127.0.0.1:5173/?runtime` and sign in with a short-lived staging token.

```bash
ssh -N -L 5173:127.0.0.1:5173 <operator>@<staging-host>
```

## Run on an existing computer with an HTTPS tunnel

Use Docker Compose 2.24.4 or newer. In the Bash session where you defined the Compose command array above, add the [tunnel overlay](../docker-compose.staging-tunnel.yml) before starting any service. It replaces the direct ports with a loopback-only webhook ingress on 8080. The reverse proxy still allows only the exact Stripe POST route.

```bash
stage+=(-f docker-compose.staging-tunnel.yml)
"${stage[@]}" config --quiet
"${stage[@]}" up --build -d --wait --wait-timeout 120 backend worker dispatcher frontend stripe-ingress
"${stage[@]}" exec -T backend alembic check
"${stage[@]}" port stripe-ingress 80
```

The reported port should be `127.0.0.1:8080`. From the same computer, point the HTTPS tunnel at that port. For [Tailscale Funnel](https://tailscale.com/docs/features/tailscale-funnel) on an authorized personal network, run `tailscale funnel --bg 8080` and obtain the public URL from `tailscale funnel status`. Verify that `/ready` returns 404 over the public URL. Use `https://<tunnel-host>/api/runtime/webhooks/stripe` in Stripe. Access the operator console on loopback as before. Keep the computer online during verification. Disable the sandbox destination when finished, then stop the tunnel with `tailscale funnel --bg 8080 off`.

## Recover and verify after a host reboot

Staging uses `unless-stopped` for the long-running services. The migration is a one-shot service. The startup helper also starts services that were explicitly stopped, waits for PostgreSQL, Redis, migration, and application startup, and polls private readiness before starting ingress. Existing volumes are reused.

On the staging host, record a disposable run's status, order count, approval, and receipt through the authenticated console. Record the reboot start time in UTC. After the Mac and Docker Desktop are running, use the same Compose project and environment file:

```bash
bash infra/staging/start.sh "$HOME/.config/integratex/staging.env" --tunnel
```

For the direct HTTPS profile, omit `--tunnel`. Record when private readiness first returns HTTP 200. If using a tunnel, check `tailscale funnel status` separately. If it needs to be restored, use the approved staging tunnel configuration above. Record the public invalid-signature response and verify that the authenticated console still returns the original run, order, approval, and receipt. An accepted sandbox event and its receipt verify new execution separately.

If readiness stays at HTTP 503, check service status and recent logs for migrations, PostgreSQL, Redis, and worker and dispatcher heartbeats. Keep environment values and raw provider payloads out of the transcript. For diagnostics, correlate outbox due time and depth with private readiness before deciding whether to replay. Record the measured elapsed time, the expected result, and any operator action performed after the reboot.

## Smoke test and provider receipt

Before sending a Stripe event, confirm that the service key can read the dedicated HubSpot property and the bot can read its private Slack channel. For the isolated HubSpot developer test account, set `IX_HUBSPOT_TOKEN` to a service key scoped to `crm.objects.contacts.read` and `crm.objects.contacts.write`. The Slack bot needs `chat:write` and `groups:history` for a private channel. Invite it only to the dedicated channel.

```bash
"${stage[@]}" exec -T backend python -m scripts.verify_workflow --provider-preflight
```

The preflight uses GET requests and prints only which resources were readable. The approved workflow verifies write access.

1. From outside the host, verify TLS and confirm an invalid Stripe signature gets HTTP 400. The public URL returns 404 for `/ready`, the operator console, receipts, and approvals. From the host, confirm the private API returns 401 for an unauthenticated receipt GET and approval POST.
2. Record the previous value of the dedicated HubSpot test property and confirm no matching notification exists in the test channel. In the Stripe sandbox, send one successful test PaymentIntent. Verify the delivery's HTTP 202 and save the event ID and IntegrateX run ID privately.
3. Verify the pending receipt and read both providers while the run waits for approval. For the command below, set `run_id` to the private run ID. Read an operator token into a non-exported shell variable and pass it on stdin.

   ```bash
   read -rs stage_token
   printf '%s\n' "$stage_token" | "${stage[@]}" exec -T backend \
     python -m scripts.verify_workflow --provider-run "$run_id" --before-approval
   unset stage_token
   ```

4. Use `"${stage[@]}" restart backend worker dispatcher`. Check `/ready` and rerun the pending check. Confirm the approval and single order survived.
5. In the authenticated console, approve the exact proposal. Repeat the verifier command without `--before-approval`. It reads HubSpot and Slack directly and records completion timestamps and effect counts in a redacted receipt.
6. Resend the existing event to the same Stripe sandbox destination. Save the delivery response privately. It should return HTTP 200 with `status: duplicate` and the original run ID. Rerun the completed verifier. Compare the timestamp, order count, connector attempt counts, and channel history outcomes with the prior receipt.
7. Correlate application logs with the run ID through `"${stage[@]}" logs backend dispatcher worker`. Save only checked, redacted evidence. Record the tested commit and distinguish a Stripe dashboard delivery from the verifier's connector read-back.

See [Stripe webhooks](https://docs.stripe.com/webhooks), the [HubSpot Contacts API](https://developers.hubspot.com/docs/api-reference/legacy/crm/objects/contacts/guide), and [Slack channel history](https://docs.slack.dev/reference/methods/conversations.history/).

## Roll back application code

Keep the staging volumes and the pre-release PostgreSQL backup. Disable the staging Stripe destination temporarily, stop ingress, and stop the worker and dispatcher after their current jobs drain. Build and restart the API, dispatcher, and worker together from the last known-good release. Run the health check and smoke checks before reenabling intake. For an incompatible schema change, restore the backup to a separate instance and reconcile any newer test records before switching. See the [managed runtime guide](MANAGED_RUNTIME.md#staging-configuration-and-operations).

## Reproducible CI evidence

The [verification workflow](https://github.com/aahanaahir22/integratex/actions/workflows/workflow-receipt.yml) renders and starts the staging Compose profile on a disposable runner. Its HTTPS smoke test uses signed Stripe-format fixtures, a local CA, and connector stubs. The separate local-mode job records the approval and both stub effects. Persistent hosting, the staging identity provider, Stripe delivery, and provider read-back have separate acceptance checks above.

[Read the redacted verification report](STAGING_VERIFICATION.md).
