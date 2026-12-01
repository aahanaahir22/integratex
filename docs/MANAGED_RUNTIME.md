# Managed runtime

The flagship workflow consumes Stripe test-mode PaymentIntent success events. It records an order in PostgreSQL, proposes one change to a dedicated HubSpot test contact, waits for a decision, and sends a Slack test notification after approval. The receipt reads the stored decisions and attempts.

## Architecture

```mermaid
flowchart TB
  Stripe["Signed Stripe test event"] --> API["FastAPI intake"]
  API --> PG[("PostgreSQL orders, runs and outbox")]
  PG --> Dispatch["Outbox dispatcher"]
  Dispatch --> Redis["Redis broker"]
  Redis --> Worker["Celery worker"]
  Worker --> PG
  Worker --> HubSpot["Approved HubSpot update"]
  Worker --> Slack["Slack test notification"]
  PG --> Console["Authenticated receipt and approvals"]
  Console --> API
```

The intake transaction commits the delivery, run, and outbox record together. A transaction lock serializes identical delivery IDs, while a unique tenant and payment constraint converges different events for the same payment. The dispatcher republishes after a bounded lease expires. The worker serializes each run with a PostgreSQL session advisory lock and records an attempt before invoking a connector.

A worker interrupted after an external write reconciles the observed state before it proceeds. If the write cannot be confirmed, the run enters review and stops. A rejected approval ends the workflow before the CRM and Slack steps. Verified terminal failures can be replayed by an operator from the failed step. Maintain the execution history when comparing retry counts.

The managed compiler supports a bounded set of Stripe, order, HubSpot, and Slack intents. It produces versioned operation contracts and evidence links. The Stripe route is bound to the canonical flagship plan. Other compiled plans are previews. The registry maps stable step IDs, fields, and dependencies. The worker follows the pinned plan's supported operation sequence. Provider permissions are marked as requiring runtime verification until a connector response demonstrates access.

## Run locally with Docker Compose

Requirements are Docker with Compose and an unused local port 5173 and 8000.

```bash
cp .env.example .env
python3 - <<'PY'
from pathlib import Path
from secrets import token_hex

path = Path(".env")
text = path.read_text()
text = text.replace("IX_STRIPE_WEBHOOK_SECRET=\n", "IX_STRIPE_WEBHOOK_SECRET=whsec_" + token_hex(32) + "\n")
text = text.replace("IX_LOCAL_SIGNING_KEY=\n", "IX_LOCAL_SIGNING_KEY=" + token_hex(32) + "\n")
path.write_text(text)
PY
docker compose up --build -d
curl -fsS http://127.0.0.1:8000/ready
docker compose exec backend python -m scripts.local_fixture send --payment recruiter_demo_01
docker compose exec backend python -m scripts.local_fixture token
```

Open the [runtime console](http://127.0.0.1:5173/?runtime). Paste the short-lived local token into the access-token field, select the new pending run, optionally schedule a rate limit in the Failure Lab, then approve. The status and receipt update from the backend. Send the same payment fixture again to observe the duplicate acknowledgment and stable run ID. Choose a fresh payment name for each new demo.

The managed UI uses the same origin as the API. For native development, run PostgreSQL and Redis on isolated ports, set `DATABASE_URL`, `REDIS_URL`, and the `IX_*` values in `.env.example`, then start the processes below from `backend/` using separate terminals.

```bash
python -m pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --host 127.0.0.1 --port 8000
python -m app.runtime_worker
celery -A app.celery_app.celery_app worker --concurrency=4 --loglevel=INFO
```

From `frontend/`, run `npm ci` and `VITE_RUNTIME_UI=true VITE_RUNTIME_FAULTS=true npm run dev`. Setting `INTEGRATEX_DEV_API` overrides the proxy destination for development. The static GitHub Pages build exposes the simulation.

## Managed API

| Method and path | Behavior |
|---|---|
| `POST /api/runtime/webhooks/stripe` | 202 accepted, 200 duplicate or ignored event, 400 invalid signature or live-mode event, 422 invalid payment, 413 oversize request, or 503 unavailable durable intake |
| `POST /api/runtime/workflows` | Compile and persist an organization-scoped plan |
| `GET /api/runtime/workflows/{id}` | Inspect persisted plan and evidence |
| `GET /api/runtime/runs` | List the current organization's most recent runs |
| `GET /api/runtime/runs/{id}` | Read the order, approval, trace, and attempts in a consistent snapshot |
| `POST /api/runtime/runs/{id}/decision/{approved\|rejected}` | Decide once with an authorized approver role |
| `POST /api/runtime/runs/{id}/replay` | Operator replay of a verified failed step |
| `GET /api/runtime/operations` | Status counts, outbox depth and age, retries, stuck approvals |
| `GET /ready` | Schema access, Redis connection and recent dispatcher and worker heartbeats |

## Observe the runtime

The authenticated `GET /api/runtime/operations` endpoint returns current counts by state, persisted retries, approvals waiting longer than ten minutes, and outbox depth and oldest due age. The same organization-scoped snapshot is available in Prometheus exposition format at `GET /api/runtime/operations/metrics`. The API requires a bearer token with an organization claim. Use the same loopback or private path as the operator console.

| Series | How to interpret it |
|---|---|
| `integratex_stripe_ack_seconds` | API-process histogram grouped by accepted, duplicate, or unavailable outcomes for the configured Stripe intake organization. It measures handler time through durable intake. Samples reset when the API process restarts. Historical client-observed benchmark timings use a different measurement boundary. |
| `integratex_outbox_depth` and `integratex_outbox_oldest_due_seconds` | Queue depth includes future-scheduled retries. Age measures how long the oldest row has been due and stays zero if none are due. |
| `integratex_runs{status="failed"}` and `integratex_runs{status="review"}` | Current runs stopped by a terminal error or requiring human review. Inspect the persisted receipt and reason before taking action. |
| `integratex_recorded_retries` and `integratex_stuck_approvals` | Persisted retry attempts and pending approvals older than ten minutes. These values are snapshots of stored state. |

For a disposable local run, use the development token helper inside the Compose network:

```bash
docker compose exec -T backend python -m scripts.local_fixture token |
  awk '{print "Authorization: Bearer " $0}' |
  curl -fsS -H @- http://127.0.0.1:8000/api/runtime/operations/metrics
```

Find the run ID in the authenticated console. Search service logs for it to follow `stripe_intake` in the API, `outbox_dispatched` in the dispatcher, and `workflow_event` records in the worker. Dispatch logs describe attempts. The persisted receipt is the source of truth for the resulting state. IDs belong in logs and receipts, so they are absent from metric labels.

### Trace an accepted webhook

Set `IX_TRACE_CONSOLE=1` on the API, dispatcher, and worker for a disposable trace check. For a private OpenTelemetry collector, set `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT` to its full HTTP trace endpoint, including `/v1/traces`. With both variables unset, span export is disabled.

Send one signed local fixture. Inspect the `stripe.intake`, `outbox.dispatch`, and `workflow.execute` parent chain using the fixture's run ID. Intake generates its own context and saves it inside the run payload. The dispatcher passes a child context in the Celery message headers. A later dispatch after approval or retry can extend the same trace while preserving the recorded state in PostgreSQL. The console export includes span names, timing, and the workflow's correlation ID. It excludes webhook bodies, tokens, contact fields, and exception text.

CI verifies the parent chain across three processes from their console span logs. Trace-enabled dispatch performs one additional batched context lookup, so compare throughput with the same tracing configuration. The published benchmark predates trace instrumentation.

## Staging configuration and operations

1. Use an authorized private PostgreSQL instance and Redis broker. Run the migration as a release job, then start the API, dispatcher, and worker separately. Configure TLS ingress, request rate limits, and separate service credentials. Start with the development Compose resource settings as a sizing reference and measure the staging workload.
2. Set `INTEGRATEX_MODE=staging` and configure an HTTPS OIDC issuer and JWKS endpoint. Issue RS256 access tokens for the configured audience with signed `sub`, `org_id`, and `role` claims. Provide the IdP sign-in separately for the operator console. Mount the console and API on the same origin. A local symmetric token is accepted exclusively in local mode.
3. Set the Stripe test webhook signing secret and bound tenant through the secret manager. Provider mode requires a dedicated HubSpot test contact and writable test property, plus a dedicated Slack test channel. Verify credentials and expected scopes with one signed Stripe test event and inspect the test contact and channel. Disable local fault controls on the exposed console and backend.
4. Track acknowledgment duration from the structured intake logs and attempt durations from persisted timestamps. Use the operations endpoint and queue metrics to alert on an aging outbox, repeated retries, terminal failures, and approvals older than 10 minutes. For an uncertain write, inspect the trace and the provider's state before deciding how to proceed.
5. Before a deployment, take a backup and verify a restore in a disposable instance. To roll back application code, roll back API, dispatcher, and worker images together while retaining the additive database schema. To roll back a data migration with writes in progress, stop intake and workers, retain the backup and export new records, then restore to a separate instance and verify before switching traffic. Running `alembic downgrade base` removes managed workflow tables and is suitable only for disposable data.

The local verification used signed Stripe-format fixtures and observed PostgreSQL and Celery behavior. Staging authentication with a real identity provider, managed infrastructure, and live provider test-account smoke tests require environment access. Slack uncertainty moves to review because automatic provider reconciliation is unavailable for that operation. The runtime supports a configured Stripe test endpoint and dedicated connector resources, and the public simulation remains suitable for a no-login recruiter tour.
