# Verify an IntegrateX run without cloud hosting

The [GitHub Actions verification](https://github.com/aahanaahir22/integratex/actions/workflows/workflow-receipt.yml) starts a disposable PostgreSQL, Redis, FastAPI, and Celery stack on a standard runner. It sends a signed Stripe-format fixture, checks the approval pause, approves in the test, replays the webhook, and checks that one order and both connector effects were stored. Read or copy the redacted JSON receipt from the successful run's job summary.

## Run the verification locally

Start the stack in [local mode](MANAGED_RUNTIME.md#run-locally-with-docker-compose) with `IX_CONNECTOR_MODE=stub`, then run:

```bash
docker compose exec -T backend python -m scripts.verify_workflow
```

The receipt labels the signed fixture and stored stub effects.

For a persistent HTTPS staging host, see the [staging runbook](STAGING.md).

## Verify an actual sandbox event and provider effects

This uses the same local stack with Stripe CLI forwarding and dedicated HubSpot and Slack test resources. Keep the API and console bound to loopback as shown in the repository's Compose file.

1. Sign the Stripe CLI in to an isolated Stripe sandbox. Listen only for the event the workflow accepts.

   ```bash
   stripe listen --events payment_intent.succeeded \
     --forward-to http://127.0.0.1:8000/api/runtime/webhooks/stripe
   ```

2. In the local Compose environment file, set `IX_STRIPE_WEBHOOK_SECRET` to the CLI listener's signing secret and `IX_CONNECTOR_MODE=provider`. Set the dedicated HubSpot contact, its writable test payment property, the Slack test channel, and the test tokens described in [.env.example](../.env.example). The Slack bot must be a member of that channel and have permission to post and read its history. Use a quiet test channel so the verification can match the notification unambiguously. Keep secrets in the local environment file.
3. Start the local stack with the new configuration. With the listener still running, send one sandbox event.

   ```bash
   stripe trigger payment_intent.succeeded
   ```

4. Open `http://localhost:5173/?runtime`, sign into the local console as shown in the [runtime guide](MANAGED_RUNTIME.md), find the new pending run, and inspect the proposed changes to the test contact. Approve the run.
5. Copy the IntegrateX run ID and verify it. The script checks the stored order and approval history, reads the CRM property back from HubSpot, and looks for one matching notification in Slack. It prints a redacted receipt.

   ```bash
   docker compose exec -T backend python -m scripts.verify_workflow --provider-run <RUN_ID>
   ```

The provider test verifies the workflow while the local services and Stripe listener are running. The public GitHub Pages console is available for a no-login simulated walkthrough.

## Verify providers on a disposable GitHub runner

The manual `provider_test` input starts a disposable local-mode Compose stack with real test connectors. It uses the repository's free standard runner and Stripe CLI forwarding. The job has no public HTTPS endpoint or persistent staging data.

Create a GitHub Actions environment named `provider-sandbox` and allow only the reviewed branch to deploy to it. During review use `codex/integratex-staging-verification`. Once the workflow is on the default branch, `main` can be allowed instead. Store the following as **environment secrets** for that environment.

| Secret | Value |
|---|---|
| `IX_STRIPE_TEST_API_KEY` | Stripe sandbox secret API key. A restricted key must permit account lookup, PaymentIntent creation and confirmation, and CLI listening and event resend. |
| `IX_STRIPE_SANDBOX_ACCOUNT` | Account ID for the same isolated Stripe sandbox. The job checks that the key identifies this account before creating anything. |
| `IX_HUBSPOT_TOKEN`, `IX_HUBSPOT_TEST_CONTACT`, `IX_HUBSPOT_PAYMENT_PROPERTY` | Test account service key with contact read and write scopes, synthetic contact ID, and writable property intended for the payment ID. |
| `IX_SLACK_TOKEN`, `IX_SLACK_TEST_CHANNEL` | Test bot token and quiet private channel ID. The bot needs `chat:write` and `groups:history` and must be a member of that channel. |

Set the environment variable `IX_STRIPE_SANDBOX_CURRENCY` if the sandbox uses another currency. It defaults to `inr`. Dispatch [Verify an IntegrateX workflow](https://github.com/aahanaahir22/integratex/actions/workflows/workflow-receipt.yml), select the reviewed branch, and enable the provider test checkbox. Dispatching authorizes the job to approve exactly one verified test proposal. The job forwards only the payment carrying its unique test marker and checks the sandbox account, prior HubSpot value, untouched Slack history, invalid signature rejection, and unauthenticated access before approving. It checks the provider responses and resends the same event with Stripe CLI to verify deduplication. If a step fails after payment creation, inspect the designated test resources before dispatching again.

Download or copy the redacted receipt from the job summary when it passes. The receipt reports the tested commit, workflow state, timestamps, and counts. Keep provider identifiers, credentials, and unredacted account payloads out of public evidence. Use the [staging runbook](STAGING.md) to verify the separate persistent deployment.

References [Stripe CLI webhook listener](https://docs.stripe.com/cli/listen) · [Stripe CLI event trigger](https://docs.stripe.com/cli/trigger).
