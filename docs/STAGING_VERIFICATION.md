# Staging verification report

The [staging pull request](https://github.com/aahanaahir22/integratex/pull/22/checks) links the tested commit and both verification jobs. Each completed job summarizes its own results. The public [guided demo](https://aahanaahir22.github.io/integratex/) remains available.

| Environment | Evidence |
|---|---|
| Disposable GitHub Actions runner, local mode | [Signed fixture receipt](https://github.com/aahanaahir22/integratex/actions/runs/46369008847) covers approval, one persisted order, replay to the original run, and one stored effect per connector stub. |
| Disposable GitHub Actions runner, staging profile | The staging fixture smoke test covers migrations, the TLS ingress allowlist, invalid signature rejection, private API authorization, persistence and signed replay across restart, and matching API and worker logs. Check the latest status in the pull request. |
| Mac staging host | Docker Compose with persistent PostgreSQL and Redis volumes, Clerk operator sign-in, and a Stripe webhook published over HTTPS via Tailscale Funnel. See the run below. |
| Provider sandbox run on a disposable runner | [Passed with the real test providers](https://github.com/aahanaahir22/integratex/actions/runs/46381907893) at commit `2728007994b3e1cc5b17a869bf48e203553c4d6b`. |
| Provider sandbox run against Mac staging | Passed with a Stripe test payment, a dedicated HubSpot test property, and a dedicated Slack test channel. See the redacted receipt below. |

The signed fixtures used disposable keys. Receipt output contains counts and timestamps. The [staging runbook](STAGING.md) gives the persistent deployment and verification steps.

[Incident write-up: Mac benchmark staging migration failure](incidents/2026-12-12-staging-migration-permissions.md).

## Provider receipt

The run used a disposable GitHub Actions runner and the local-mode Docker Compose stack. Stripe CLI forwarded one signed sandbox PaymentIntent for INR 129 and redelivered the same event after completion. The test approver approved the matched proposal for the dedicated HubSpot test property after verifying its previous value.

| Check | Observed result |
|---|---|
| Signed Stripe intake | HTTP 202, one PostgreSQL order, one workflow |
| Invalid signature and unauthenticated access | HTTP 400 for the invalid signature. Receipt reads and approval requests without authentication returned HTTP 401. |
| Before approval | Zero downstream attempts. The prior HubSpot value remained visible and Slack history contained zero matching messages. |
| After approval | One attempt for each connector. HubSpot returned the approved test value and Slack history contained exactly one matching notification. |
| Stripe redelivery | HTTP 200, the same workflow, one order, and matching receipt and provider readbacks. |

The [full redacted JSON receipt](https://github.com/aahanaahir22/integratex/actions/runs/46381907893) includes the approval and completion timestamps. Use the [manual verification guide](VERIFY_WORKFLOW.md#verify-providers-on-a-disposable-github-runner) to reproduce the run.

## Mac staging provider receipt

On December 1, 2026, a Stripe test payment was delivered to the Mac staging Docker Compose stack through Tailscale Funnel. Clerk authenticated the operator in the loopback console. Provider credentials were scoped to the designated HubSpot test contact and Slack test channel. The staging branch was at [`b1a847d`](https://github.com/aahanaahir22/integratex/commit/b1a847dce40125d1d1e6da25d58df8ffa04a75f9) for the Clerk console update. The Mac checkout SHA was not collected separately during the run. Follow [PR #23](https://github.com/aahanaahir22/integratex/pull/23) for the host setup and operator console changes.

| Check | Observed result |
|---|---|
| HTTPS webhook and signature check | Stripe reached the Mac endpoint. The first attempts returned HTTP 400 with an invalid event or signature response. After the destination's signing secret was installed and the services restarted, the same event returned HTTP 202 with `accepted` and a run ID. |
| Before approval | The persisted run was waiting for approval with one PostgreSQL order. A direct HubSpot read returned the proposal's previous value. Slack channel history contained zero matching messages. |
| Controlled restart | The backend, dispatcher, and worker restarted. Readiness recovered and the same pending run, order count, and provider read-back checks passed again. |
| Approval | The signed-in operator reviewed and approved the proposal in the local console. The approval was persisted. The completion check found one recorded connector attempt for each of HubSpot and Slack, both starting after approval. |
| Redelivery | Resending the same event after completion returned HTTP 200 with `duplicate` and the original run ID. A subsequent PostgreSQL check still found one order and one attempt for each connector. |
| Final provider read-back | HubSpot returned the approved test field value and Slack contained exactly one notification matching the run. |

The Mac operator ran the final read-back inside the backend container using the stored approval and the repository's `verify_provider_effects` helper. The following output contains no provider or customer identifiers. Timestamps are UTC.

```json
{
  "status": "passed",
  "connectorMode": "provider",
  "orders": 1,
  "approval": "approved",
  "approvedAt": "2026-12-01T07:14:56.592215+00:00",
  "completedAt": "2026-12-01T07:15:00.505649+00:00",
  "hubspot": "approved value confirmed",
  "slackMatchingMessages": 1
}
```

To reproduce, follow the [staging runbook](STAGING.md#smoke-test-and-provider-receipt). Use one Stripe sandbox payment, verify that the pending proposal leaves both providers untouched, restart the app services, approve the same run, and resend the same Stripe event. Compare the returned run IDs and rerun the provider read-backs.

This run demonstrates persistence across an application restart while the Mac host and its volumes remain available. Host reboot recovery and continuous staging availability were outside this run.

## Portfolio release verification

The [redacted signed fixture receipt](review/local-fixture-receipt.json) records a fresh local run on PostgreSQL 17.12, Redis 7.0.15, and Celery, using controlled connector stubs. It checked authenticated approval, one persisted order, one effect per connector, and redelivery returning the original run. The hosted Mac sandbox results above come from the historical provider run. A full Mac reboot with newly timed recovery and a new live provider run were outside the local release verification.
