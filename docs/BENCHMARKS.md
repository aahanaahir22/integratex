# IntegrateX measured results

See the [scaling experiment](SCALING.md) for the later stepped load tests, matched change, and sustained result.

All results on this page came from disposable local environments. The managed tests used FastAPI over loopback HTTP, PostgreSQL 17.6, Redis 7.0.15, a separate outbox dispatcher, and one Celery worker with four child processes. Python was 3.12.14 on Linux x86_64 with nine visible logical CPUs. Load-client, API, database, queue, and worker shared one host. Stripe events were signed test fixtures. HubSpot and Slack operations used deterministic stubs that persisted observed effects. There was no LLM or external provider latency in these runs.

## Results

| Workload | Observed result |
|---|---|
| Existing compiler reference at `748673d`, reproduced with 30 warmups and 600 sequential in-process FastAPI/SQLite requests | 600/600 successful. p50 **3.29 ms**, p95 **4.57 ms**, p99 **6.17 ms**. |
| Managed compiler over HTTP with PostgreSQL at local code commit `a745e43`, 30 warmups and 600 sequential requests | 600/600 successful. p50 **4.61 ms**, p95 **6.34 ms**, p99 **8.07 ms**. |
| 10-minute sustained workflow test at 5 signed events/s after a 20-second ramp | **3,000/3,000** acknowledged at **5.00 events/s**. **2,999** completed within the measured window and the final run finished during drain. **0** HTTP errors and **0** scheduled drops. |
| Webhook acknowledgment, same sustained test | p50 **11.32 ms**, p95 **21.92 ms**, p99 **35.82 ms**. |
| Automated workflow elapsed time, same sustained test, excluding approval wait | p50 **153.31 ms**, p95 **227.66 ms**, p99 **253.55 ms**. Automated approval wait was measured separately at **246.44 ms p95**. |
| Queue backlog, same sustained test | Peak **1** outbox record at the five-second sampling interval. Completed throughput was **4.998 runs/s** before drain. |
| Duplicate-delivery cohort, 100 logical payments replayed 10 times with up to 20 concurrent HTTP requests | **1,000 acknowledged deliveries**, **100 orders**, **100 complete runs** after approval, **one observed CRM effect and one Slack effect per run**. A further 100 post-completion replays returned duplicate acknowledgments. |
| Recoverable HTTP 429 fixtures | **100/100 recovered** with no operator action after the initial approval. **0** exhausted retries. **1.35 s p95** from the first CRM attempt to workflow completion. |
| Approval enforcement | **50 approved** runs produced 50 CRM writes. **50 rejected** runs produced zero CRM writes. **0** premature writes and **0** rejected runs resumed. |
| Uncertain timeout after a stub wrote successfully | **10/10 completed** after checking the observed effect, with one CRM effect per run. |
| Permanent provider error fixture | **5/5 stopped** in the failed state with no CRM or Slack effect. |
| Broker interruption and worker-process loss | One Redis interruption recovered accepted work. One Celery child was killed after applying the CRM stub effect. Its replacement reconciled the interrupted attempt and finished with a single observed CRM effect. |
| Managed compiler correctness on the checked-in 18 labeled prompts | **8/8** supported prompts matched expected operations, **4/4** ambiguous prompts requested clarification, and **6/6** unsupported prompts were rejected. **35/35** emitted evidence references matched the labeled mapping. This is a small, authored acceptance set. |
| Database migration and restore | Fresh migration and schema check passed. A separate legacy database kept its workflow row through migration, and its backup restored both the legacy row and a managed workflow plan. |

The original conversation's benchmark on `748673d` reported 4.23 ms p95. The new baseline is independently reproduced. The managed compiler performs a different workload over a different transport and database, so no before-and-after speedup is claimed.

The 10-minute run started from a development snapshot based on `748673d` with the new intake, outbox, and worker running. The captured Git HEAD is its base commit. The later local code commit tightened compiler grammar and added health heartbeats and intake logging after that process started. The networked compiler and resilience benchmarks ran against the later implementation. Five events/s is the tested ten-minute rate. It meets the local thresholds of p95 acknowledgment below 250 ms, HTTP error rate below 1%, and no accumulating backlog. Capacity beyond that rate needs a dedicated staging test.

## Reproduce and inspect

Bring up the [managed stack](MANAGED_RUNTIME.md), export matching local configuration, and run from `backend/`. Use a disposable database. The benchmark observes PostgreSQL directly to count orders, approvals, attempts, and stub effects. It automatically approves ready runs every 200 ms in the sustained scenario so the benchmark can observe completion.

```bash
git worktree add --detach /tmp/integratex-reference 748673d
PYTHONPATH=/tmp/integratex-reference/backend python scripts/baseline.py > reference.json
python -m scripts.benchmark compiler --output compiler-http.json
python -m scripts.benchmark sustained --ramp 10 --rate 5 --duration 600 --output sustained.json
python -m scripts.benchmark resilience --output resilience.json
IX_INTEGRATION=1 python -m pytest -q tests/test_runtime_compiler.py tests/test_runtime_http.py
```

- [Reproduced reference observations](benchmarks/reference-748673d.json)
- [Managed compiler observations](benchmarks/compiler-http.json)
- [Sustained request, backlog and completion observations](benchmarks/sustained.json.gz)
- [Duplicate, approval and fault observations](benchmarks/resilience.json.gz)
- [Compiler acceptance prompts and evidence labels](../backend/tests/compiler_cases.json)

The two larger raw JSON files are gzip-compressed. Use `gzip -dc sustained.json.gz > sustained.json` and the equivalent command for resilience. See [the operational guide](MANAGED_RUNTIME.md) for the isolated restore check.

## Résumé wording

- Built a durable Stripe webhook workflow with FastAPI, Celery, and PostgreSQL that converted **1,000 replayed test deliveries into exactly 100 orders**, with zero duplicate orders in a local integration benchmark.
- Sustained **5 signed webhook events/s for 10 minutes** in a local load test, acknowledging **3,000/3,000** requests at **21.9 ms p95** with controlled connector stubs.
