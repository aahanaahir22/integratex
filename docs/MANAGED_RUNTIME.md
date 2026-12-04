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

## Staging configuration and operations

1. Use an authorized private PostgreSQL instance and Redis broker. Run the migration as a release job, then start the API, dispatcher, and worker separately. Configure TLS ingress, request rate limits, and separate service credentials. Start with the development Compose resource settings as a sizing reference and measure the staging workload.
2. Set `INTEGRATEX_MODE=staging` and configure an HTTPS OIDC issuer and JWKS endpoint. Issue RS256 access tokens for the configured audience with signed `sub`, `org_id`, and `role` claims. Provide the IdP sign-in separately for the operator console. Mount the console and API on the same origin. A local symmetric token is accepted exclusively in local mode.
3. Set the Stripe test webhook signing secret and bound tenant through the secret manager. Provider mode requires a dedicated HubSpot test contact and writable test property, plus a dedicated Slack test channel. Verify credentials and expected scopes with one signed Stripe test event and inspect the test contact and channel. Disable local fault controls on the exposed console and backend.
4. Track acknowledgment duration from the structured intake logs and attempt durations from persisted timestamps. Use the operations endpoint and queue metrics to alert on an aging outbox, repeated retries, terminal failures, and approvals older than 10 minutes. For an uncertain write, inspect the trace and the provider's state before deciding how to proceed.
5. Before a deployment, take a backup and verify a restore in a disposable instance. To roll back application code, roll back API, dispatcher, and worker images together while retaining the additive database schema. To roll back a data migration with writes in progress, stop intake and workers, retain the backup and export new records, then restore to a separate instance and verify before switching traffic. Running `alembic downgrade base` removes managed workflow tables and is suitable only for disposable data.

The local verification used signed Stripe-format fixtures and observed PostgreSQL and Celery behavior. Staging authentication with a real identity provider, managed infrastructure, and live provider test-account smoke tests require environment access. Slack uncertainty moves to review because automatic provider reconciliation is unavailable for that operation. The runtime supports a configured Stripe test endpoint and dedicated connector resources, and the public simulation remains suitable for a no-login recruiter tour.

### Railway service mapping

Create a separate `staging` environment. Use the same repository revision for each application service. Use Railway's private networking for the API, worker, dispatcher, and data services. Give only the console a public HTTPS domain so the browser and Stripe use the same ingress.

| Railway service | Source and startup |
|---|---|
| `Postgres` and `Redis` | Persistent single-node templates. Use private connections and leave public TCP proxies disabled. |
| `backend` | Repository root directory `/backend`, existing Dockerfile, port `8000`. Set the pre-deploy command to `alembic upgrade head` and use `/ready` for the API health check. |
| `dispatcher` | Root directory `/backend`, start command `python -m app.runtime_worker`. |
| `worker` | Root directory `/backend`, start command `celery -A app.celery_app.celery_app worker --loglevel=INFO --concurrency=2`. |
| `console` | Root directory `/frontend`, existing Dockerfile, domain target port `80`. Set `VITE_RUNTIME_UI=true`, `VITE_RUNTIME_FAULTS=false`, and `INTEGRATEX_BACKEND=${{backend.RAILWAY_PRIVATE_DOMAIN}}:8000`. |

Reference the database services' internal `DATABASE_URL` and `REDIS_URL` from each runtime service. Set the staging environment values from the previous section with Railway's variables and sealed secrets. Keep the dispatcher and worker running while staging is active. In a staging environment with IPv6-only private networking, bind the API with `uvicorn app.main:app --host :: --port 8000`.

Reserve the console domain and register `https://<console-domain>/api/runtime/webhooks/stripe` in the Stripe test workspace. Store the endpoint signing secret with the API configuration before starting the runtime. Check `/ready` on the console domain after the migration, dispatcher and worker are healthy. Send a test event, approve the proposed change in `/?runtime`, and verify the database receipt against the test HubSpot contact and Slack channel.
