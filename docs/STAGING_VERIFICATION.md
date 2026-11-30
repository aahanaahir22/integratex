# Staging verification report

The [staging pull request](https://github.com/aahanaahir22/integratex/pull/22/checks) links the tested commit and both verification jobs. Each completed job summarizes its own results. The public [guided demo](https://aahanaahir22.github.io/integratex/) remains available.

| Environment | Evidence |
|---|---|
| Disposable GitHub Actions runner, local mode | [Signed fixture receipt](https://github.com/aahanaahir22/integratex/actions/runs/46289302530) covers approval, one persisted order, replay to the original run, and one stored effect per connector stub. |
| Disposable GitHub Actions runner, staging profile | The staging fixture smoke test covers migrations, the TLS ingress allowlist, invalid signature rejection, private API authorization, persistence and signed replay across restart, and matching API and worker logs. Check the latest status in the pull request. |
| Persistent staging host | Pending assignment of an authorized host, DNS name, and staging identity issuer. |
| Provider sandbox run on a disposable runner | The [manual CI job](VERIFY_WORKFLOW.md#verify-providers-on-a-disposable-github-runner) can verify Stripe CLI delivery, approval, HubSpot and Slack readbacks, and Stripe resend. A successful provider receipt is pending. |
| Provider sandbox run against persistent staging | Pending the staging deployment, identity issuer, and Stripe HTTPS webhook destination. |

The signed fixtures used disposable keys. Receipt output contains counts and timestamps. The [staging runbook](STAGING.md) gives the persistent deployment and verification steps.
