# Provider evidence and consented pilot

## Rechecked existing provider test (22 December 2026)

The [provider-sandbox Actions run](https://github.com/aahanaahir22/integratex/actions/runs/46381907893/job/141722787872) was rechecked using the GitHub Actions job record and job log. The provider-sandbox job concluded **success**; the test step verifying the sandbox payment, approval, provider readbacks and Stripe resend also concluded success. The log confirms the signed provider access preflight, one order in pending approval with no downstream effects, and approved HubSpot value and matching Slack message. The [staging verification report](STAGING_VERIFICATION.md) additionally records the December 1 Mac staging HTTPS test with app restart and provider redelivery.

## Fresh sandbox verification (22 December 2026)

A new [provider-sandbox job](https://github.com/aahanaahir22/integratex/actions/runs/51053625831/job/157631752262) on the previously approved `codex/integratex-staging-verification` branch at commit `8150aae` concluded **success**. The preflight, one-order approval pause, HubSpot test-value and matching Slack test-message readbacks all appear in its logs. The successful test step also checks an exact signed Stripe resend, the original run ID and unchanged provider readbacks/receipt after redelivery. This proves a fresh test-provider run on the staging revision, not the newest main revision. The [attempt on main](https://github.com/aahanaahir22/integratex/actions/runs/51053429700) was rejected by the provider environment's branch protection; no environment protection or credentials were changed.

These are real integrations with **test providers**, not live payments or organic customer usage. Only the preconfigured dedicated test resources were exercised; no independent external user was observed.

## Free independent pilot

Recruit 3–5 consenting independent participants (e.g. ecommerce founders or developers). Schedule a supervised session on the existing authorized isolated sandbox; do not share credentials, grant production permissions or associate real card/customer data. If the staging host is offline, postpone the provider session rather than substituting fixture activity.

1. Ask the participant to explain the workflow and submit one Stripe **test** payment using the test environment under operator supervision.
2. Observe the pending approval and show the expected HubSpot test contact property and Slack test channel unchanged.
3. Have the participant inspect and approve the proposal using authorized sandbox access.
4. Have the operator verify the resulting CRM and Slack readbacks, resend the same signed payment event, and verify the run ID, order count and per-connector effect counts. Follow [VERIFY_WORKFLOW.md](VERIFY_WORKFLOW.md).
5. Ask what was confusing and record voluntary, anonymous feedback and task completion privately. Withdraw a participant's record if they withdraw consent.

The [aggregate tool](../scripts/summarize_pilot.py) enforces a strict private JSONL schema and excludes automated, maintainer, fixture, unconsented and unattested sessions. Use random 32-character hex participant and session codes (e.g. `python -c 'import secrets; print(secrets.token_hex(16))'`). Reuse participant code only for the same consenting person; generate a new session code per session. No names, payment IDs, exact amounts, email addresses, customer records, tokens, channel IDs or free text go into the file. For each session, record `session_code`, `participant_code`, `utc_date` (ISO date), `consented`, `participant_kind` (external/maintainer/automated), `environment` (provider_sandbox/fixture), `operator_attested` and a `checks` object with six Boolean outcomes: `signed_intake`, `approval_pause`, `provider_readbacks`, `duplicate_same_run`, `single_order`, `single_effect_per_connector`. Incomplete checks remain false. Keep the private records outside the repository. Publish only aggregate counts and explicitly label them operator-attested; the script does not authenticate identities or provider events.

```sh
python scripts/summarize_pilot.py /path/to/private-pilot.jsonl --output /tmp/pilot-aggregate.json
```

Status: historical provider verification rechecked and fresh approved-branch provider job succeeded; **zero new independent pilot sessions observed**, not a claim of production adoption. Future provider runs require an available sandbox and existing scoped credentials.
