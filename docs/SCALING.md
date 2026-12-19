# IntegrateX scaling experiment

[Architecture case study](CASE_STUDY.md) · [Historical benchmarks](BENCHMARKS.md) · [Raw observations](benchmarks/scaling/)

## Workload and limits

The runs used Linux x86-64 with nine visible logical CPUs, Python 3.12.14, PostgreSQL 17.6, Redis 7.0.15, one API process, one dispatcher and a pool of four Celery workers. The load producer, API, PostgreSQL, Redis and workers shared the host. The matched baseline and optimized runs used fresh databases in the same PostgreSQL process. Both versions used signed fixtures, deterministic connector stubs, and the same harness.

The producer schedules unique events at a fixed arrival rate with at most 64 in flight. The test polls for pending approvals every 100 ms and issues up to 16 approval requests concurrently. Each probe uses five warm-up seconds at half its target rate and a drain limit of 30 seconds. PostgreSQL records creation, approval, and completion times. The automated elapsed time excludes the interval from proposal creation to recorded approval. That interval is reported separately. Acknowledgment is measured from the HTTP client. In-window completions exclude warm-up runs and runs that finish during drain.

The condition for selecting the sustained rate was acknowledgment p95 at or below 250 ms, automated completion p95 at or below 750 ms, simulated approval p95 at or below 1 s, errors plus scheduled drops at or below 1%, at least 95% completed within the window, full completion after drain, and no increase greater than five outbox jobs between the first- and last-quartile mean depths. Outbox depth and age and the pending-approval backlog are reported separately. A shallow outbox can coexist with a growing approval backlog.

## Results

### Throughput and queue behavior

| Build and offered rate | Ack/sec | Completed/sec in window | Completed after drain | HTTP errors / drops | Peak outbox depth / age | Outbox depth growth | Peak pending approvals | Drain |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| [Baseline · 5](benchmarks/scaling/base05.json.gz) | 5.00 | 5.00 | 100 | 0 / 0 | 2 / 107.0 ms | +0.0 | 1 | 0.00 s |
| [Baseline · 20](benchmarks/scaling/base20.json.gz) | 20.00 | 19.75 | 400 | 0 / 0 | 10 / 289.2 ms | +0.4 | 5 | 0.17 s |
| [Baseline · 40](benchmarks/scaling/base40.json.gz) | 40.00 | 38.25 | 800 | 0 / 0 | 13 / 177.5 ms | -1.4 | 19 | 0.80 s |
| [Baseline · 70](benchmarks/scaling/base70.json.gz) | 69.85 | 22.25 | 1,397 | 0 / 3 | 15 / 185.6 ms | +7.0 | 681 | 10.89 s |
| [Optimized · 40](benchmarks/scaling/after40.json.gz) | 40.00 | 39.20 | 800 | 0 / 0 | 14 / 178.5 ms | -0.6 | 17 | 0.35 s |
| [Optimized · 55](benchmarks/scaling/after55.json.gz) | 54.75 | 35.90 | 1,095 | 0 / 5 | 15 / 187.5 ms | -2.3 | 352 | 3.78 s |
| Optimized · 40, 10 min | 40.00 | 39.96 | 24,000 | 0 / 0 | 23 / 296.4 ms | -0.6 | 72 | 0.36 s |

Outbox depth growth is the difference between the last and first quartile means of the one-second samples within each offered window. Positive values indicate a larger late-run outbox.

### Latency in milliseconds

| Build and offered rate | Acknowledgment p50 / p95 / p99 | Automated completion p50 / p95 / p99 | Approval p50 / p95 / p99 |
|---|---:|---:|---:|
| Baseline · 5 | 12.2 / 17.2 / 23.9 | 170.3 / 211.7 / 241.9 | 60.7 / 108.2 / 117.7 |
| Baseline · 20 | 13.8 / 39.7 / 94.8 | 170.2 / 251.2 / 324.7 | 94.3 / 155.8 / 195.1 |
| Baseline · 40 | 41.3 / 158.0 / 266.3 | 278.0 / 356.1 / 400.1 | 261.1 / 464.8 / 592.3 |
| Baseline · 70 | 509.2 / 992.5 / 1261.6 | 381.1 / 623.3 / 681.4 | 11291.1 / 13193.9 / 13352.3 |
| Optimized · 40 | 39.1 / 138.1 / 210.2 | 241.2 / 319.2 / 362.5 | 255.9 / 386.3 / 487.8 |
| Optimized · 55 | 256.9 / 987.8 / 1769.1 | 297.9 / 383.1 / 422.1 | 3794.1 / 5801.5 / 6099.4 |
| Optimized · 40, 10 min | 47.8 / 222.7 / 363.7 | 258.7 / 379.4 / 463.5 | 283.2 / 725.0 / 1274.8 |

### Matched query and CPU evidence

| Observed result | Baseline 40 | Optimized 40 |
|---|---:|---:|
| Run primary-key reads | 7,200 | 1,800 |
| Attempt primary-key reads | 3,600 | 0 |
| Total SQL execution time for those reads | 523.0 ms | 56.2 ms |
| Aggregate worker process CPU between first and last samples | 39.98 core-seconds | 33.73 core-seconds |

The statement counts include five warm-up seconds. The matched 20-second portions each acknowledged and completed 800 work items after drain. The two branches differ in test coverage and console diagnostics in addition to the worker change. The added diagnostics and fault fixtures are inactive on the successful benchmark path.

The 600-second run **met the stated criteria**. It acknowledged **24,000** signed requests with **0 HTTP errors** and **0 scheduled drops**. **24,000** runs completed after drain.

Baseline runtime commit [`ebf2979`](https://github.com/aahanaahir22/integratex/commit/ebf29793d97467600b91f9c4a27bf8a7f74ff56e) · Optimized runtime commit [`ff4db02`](https://github.com/aahanaahir22/integratex/commit/ff4db02fddf9634a3934027ad225f908cb6c8271) · [Targeted statement measurements](benchmarks/scaling/matched-primary-key-reads.json).

### Sustained raw file

Reassemble the committed chunks from the repository root.

```bash
cat docs/benchmarks/scaling/sustained40.json.gz.part-* > sustained40.json.gz
gzip -t sustained40.json.gz
```

Compressed SHA-256 `d8ae12c7ed23c8e17edf5c0c08e56e929c842e7c370d95132e6fd2cb6822b057`.

## Reliability rerun

On the optimized runtime, 1,000 requests were sent with up to 20 in flight for 100 test payments. PostgreSQL contained exactly 100 orders and all 100 workflows completed after approval. The 100 post-completion replays each returned a duplicate acknowledgment, and there was one stored effect per workflow for each connector. The integration suite also exercises distinct event IDs for one payment, stale CRM proposals, retry exhaustion and replay, cross-tenant denial, and killed worker children on both sides of the CRM write. [Raw resilience run](benchmarks/scaling/optimized-resilience.json.gz).

## What changed

In the baseline, a claim loaded the run and created or loaded the current attempt, then committed the claim. The execution transaction fetched both rows by primary key. The [worker](../backend/app/runtime_worker.py) now carries those ORM records into the second transaction while holding the per-run advisory lock. The worker still commits an external-write attempt before calling the provider. The session keeps the records after commit and actions that change pending or failed runs check their states.

SQL timings measure server execution. Process samples measure user-plus-system CPU. HTTP latencies measure client-observed time. The optimized 55 events/sec probe exceeded the acknowledgment and approval thresholds. Capacity depends on both execution and approval traffic. These probes locate a limit of the single-host configuration.

## Reproduce

Run each trial against a fresh, disposable Compose project. The published run used native services from the same software versions. The commands below use the same harness and topology. Keep the same four workers, base host, and stub configuration for matched tests. The PostgreSQL extension allows the harness to capture database query timings.

```bash
export INTEGRATEX_MODE=local IX_CONNECTOR_MODE=stub
export IX_STRIPE_TENANT=ix-scale IX_TOKEN_ISSUER=ix-scale IX_TOKEN_AUDIENCE=ix-scale
export IX_STRIPE_WEBHOOK_SECRET="whsec_$(openssl rand -hex 32)"
export IX_LOCAL_SIGNING_KEY="$(openssl rand -hex 32)"
ix_pg_overlay="$(mktemp)"
cat > "$ix_pg_overlay" <<'YAML'
services:
  postgres:
    command: ["postgres", "-c", "shared_preload_libraries=pg_stat_statements"]
YAML
ix_project="ix-scale-$(date +%s)"
compose=(docker compose --project-name "$ix_project" --env-file /dev/null -f docker-compose.yml -f "$ix_pg_overlay")
"${compose[@]}" up --build -d --wait backend worker dispatcher
"${compose[@]}" exec -T postgres psql -U integratex -d integratex -c 'CREATE EXTENSION IF NOT EXISTS pg_stat_statements'
curl --fail --silent --retry 20 --retry-all-errors --retry-delay 1 http://127.0.0.1:8000/ready
"${compose[@]}" exec -T backend python -m scripts.scale \
  --commit "$(git rev-parse HEAD)" --workers 4 --broker 7 \
  --rate 40 --seconds 20 --warmup 5 --drain 30 --output /tmp/trial.json.gz
"${compose[@]}" cp backend:/tmp/trial.json.gz ./trial.json.gz
"${compose[@]}" down --volumes
rm "$ix_pg_overlay"
```

For the baseline, copy `backend/scripts/scale.py` from the benchmark branch into a fresh checkout of `ebf29793d97467600b91f9c4a27bf8a7f74ff56e` before building its image. Run the 20-second probe at 5, 20, 40 and 70 events/sec on the baseline, and 40 and 55 events/sec on the optimized checkout. Repeat with `--seconds 600 --rate 40` for the sustained point. Use a fresh project name for each trial and give the tests exclusive use of the local API port. Use the optional `--process LABEL:PID` flag when profiling Linux processes visible to the load producer.

## Follow-up on approval polling

A December 10, 2026 run used a separate Linux x86-64 workspace with nine visible logical CPUs, Python 3.12.16, PostgreSQL 17.12, Redis 7.0.15, four Celery workers and controlled connector stubs. The runtime code matched [`c509702`](https://github.com/aahanaahir22/integratex/commit/c50970284068d73584576bf0b8ee8538186ed59c). The updated harness added a configurable approval poll interval. It offered five seconds of warm-up traffic, followed by 20 seconds at the target rate and up to 30 seconds to drain. The API, load producer, approval loop, database and worker shared this workspace. Each trial used a fresh payment cohort in the same disposable database.

| Target events/sec | Poll delay | Completed after drain | Acknowledgment p95 | Automated completion p95 | Approval p95 | Peak waiting approvals |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 40 | 100 ms | 800 | 153.8 ms | 291.5 ms | 277.7 ms | 20 |
| 55 | 100 ms | 1,100 | 198.7 ms | 371.9 ms | 579.8 ms | 35 |
| 55 | 25 ms | 1,100 | 192.5 ms | 398.4 ms | 459.5 ms | 27 |

All three trials recorded zero HTTP errors, scheduled drops, and unfinished runs. The faster polling trial at 55 events/sec saw a lower approval p95 and a higher automated completion p95. Each condition ran once, in table order, and the historical 352-approval peak did not recur in this workspace. The figures describe the observed runs. They do not isolate a durable performance gain or establish a higher capacity limit.

Run the commands below against a disposable local runtime following the setup above. Use the same observable worker and broker settings and record the checkout. The committed raw files retain p50, p95 and p99 for acknowledgment, approval and automated completion, plus queue samples, drain times, errors, and drops.

```bash
cd backend
for point in 40:100 55:100 55:25; do
  rate=${point%:*}
  poll=${point#*:}
  python -m scripts.scale --commit "$(git rev-parse HEAD)" --workers 4 --broker 7.0.15 \
    --rate "$rate" --approval-poll-ms "$poll" --seconds 20 --warmup 5 --drain 30 \
    --output "/tmp/integratex-$rate-$poll.json.gz"
done
```

[Raw follow-up files and checksums](benchmarks/release/)

## Mac-hosted HTTPS staging drill

On December 12, 2026, an isolated Docker Compose stack on a MacBook Air handled signed synthetic payment events with stubbed connectors. The load generator ran on the same Mac and sent webhook requests through a public Tailscale Funnel HTTPS endpoint. Approval requests stayed on the private API. Counts exclude the five-second warm-up.

| Trial | Duration | Offered / acknowledged per sec | Completed after drain | Load-generator drops / request failures | Ack p95 | Post-load drain |
|---|---:|---:|---:|---:|---:|---:|
| HTTPS baseline | 600 s | 40 / 37.398 | 22,439 | 1,551 / 10 | 2,147 ms | 24.205 s |
| HTTPS baseline | 600 s | 20 / 19.483 | 11,690 | 298 / 12 | 2,619 ms | 0.509 s |
| HTTPS worker restart | 120 s | 10 / 10.000 | 1,200 | 0 / 0 | 769 ms | 0.196 s |

The restart drill stopped the Celery worker while the API continued receiving webhooks. The outbox held 3 rows when the stop was requested and 121 before the worker started again, about 10 seconds later. The sampled peak was 180 rows. All 1,200 measured deliveries finished, with zero missing or duplicate orders and zero outbox rows remaining. Automated completion p95 was 14.48 seconds during the restart drill. Post-load drain measures time from the end of offered traffic to the final measured completion.

Both longer HTTPS baselines fell short of their offered rates. Every acknowledged workflow completed and reconciled to one order in both runs. The results establish recovery at 10 deliveries/sec for the two-minute drill on this setup. [Terminal-derived aggregate evidence](benchmarks/release/mac-https-staging-summary.json).
