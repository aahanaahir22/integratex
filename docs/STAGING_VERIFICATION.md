# Staging verification report

The [staging pull request](https://github.com/aahanaahir22/integratex/pull/22/checks) links the tested commit and both verification jobs. Each completed job summarizes its own results. The public [guided demo](https://aahanaahir22.github.io/integratex/) remains available.

| Environment | Evidence |
|---|---|
| Disposable GitHub Actions runner, local mode | [Signed fixture receipt](https://github.com/aahanaahir22/integratex/actions/runs/46369008847) covers approval, one persisted order, replay to the original run, and one stored effect per connector stub. |
| Disposable GitHub Actions runner, staging profile | The staging fixture smoke test covers migrations, the TLS ingress allowlist, invalid signature rejection, private API authorization, persistence and signed replay across restart, and matching API and worker logs. Check the latest status in the pull request. |
| Persistent staging host | Pending assignment of an authorized host, DNS name, and staging identity issuer. |
| Provider sandbox run on a disposable runner | [Passed with the real test providers](https://github.com/aahanaahir22/integratex/actions/runs/46381907893) at commit `2728007994b3e1cc5b17a869bf48e203553c4d6b`. |
| Provider sandbox run against persistent staging | Pending the staging deployment, identity issuer, and Stripe HTTPS webhook destination. |

The signed fixtures used disposable keys. Receipt output contains counts and timestamps. The [staging runbook](STAGING.md) gives the persistent deployment and verification steps.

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
