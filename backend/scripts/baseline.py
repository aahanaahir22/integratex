"""Run with PYTHONPATH pointing to the original IntegrateX backend checkout."""
import json
import math
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns


def main():
    with TemporaryDirectory() as tmp:
        os.environ.update(INTEGRATEX_MODE="demo", INTEGRATEX_USE_LLM="false",
                          DATABASE_URL="sqlite:///" + str(Path(tmp) / "baseline.sqlite"))
        from fastapi.testclient import TestClient
        from app.main import app

        observations = []
        with TestClient(app) as client:
            for index in range(-30, 600):
                prompt = ("When Stripe payment succeeds, update the existing HubSpot contact, "
                          f"save the order in PostgreSQL, and notify Slack. Reference {index}.")
                start = perf_counter_ns()
                result = client.post("/api/v1/workflows/compile", json={"prompt": prompt})
                latency = (perf_counter_ns() - start) / 1e6
                if index >= 0:
                    assert result.status_code != 200 or len(result.json()["nodes"]) == 6
                    observations.append({"status": result.status_code, "ms": latency})
        ordered = sorted(row["ms"] for row in observations if row["status"] == 200)
        print(json.dumps({"warmup": 30, "concurrency": 1, "database": "SQLite file", "llm": "off",
                          "endpoint": "/api/v1/workflows/compile", "requests": observations,
                          "latency_ms": {f"p{p}": round(ordered[math.ceil(len(ordered)*p/100)-1], 3)
                                         for p in (50, 95, 99)}}, indent=2))


if __name__ == "__main__":
    main()
