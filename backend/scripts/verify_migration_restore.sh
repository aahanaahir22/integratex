#!/usr/bin/env bash
# Run only on a disposable PostgreSQL instance with two separate empty databases.
set -euo pipefail
: "${IX_LEGACY_PG_URI:?set PostgreSQL URI for the disposable legacy database}"
: "${IX_RESTORE_PG_URI:?set PostgreSQL URI for the disposable restore database}"
if [[ "$IX_LEGACY_PG_URI" == "$IX_RESTORE_PG_URI" ]]; then
    echo 'Use two different disposable databases' >&2
    exit 1
fi

raw_dump="$(mktemp)"
trap 'rm -f "$raw_dump"' EXIT
export DATABASE_URL="postgresql+psycopg:${IX_LEGACY_PG_URI#*:}"
python - <<'PY'
from app.database import SessionLocal, WorkflowRecord, init_db

init_db()
with SessionLocal.begin() as db:
    db.add(WorkflowRecord(id="legacy_fixture", version=1, name="Legacy order fixture",
                          source_prompt="A legacy workflow", plan={"nodes": []}))
PY
alembic upgrade head
alembic check
python - <<'PY'
from app.database import SessionLocal, WorkflowRecord
from app.runtime_compiler import FLAGSHIP, compile_plan, persist_plan

with SessionLocal.begin() as db:
    row = db.get(WorkflowRecord, "legacy_fixture")
    assert row and row.name == "Legacy order fixture" and row.plan == {"nodes": []}
    persist_plan(db, "restore_fixture", compile_plan(FLAGSHIP))
print("Legacy row preserved; managed plan written")
PY
pg_dump --format=custom --no-owner --no-privileges --file="$raw_dump" "$IX_LEGACY_PG_URI"
pg_restore --exit-on-error --no-owner --no-privileges --dbname="$IX_RESTORE_PG_URI" "$raw_dump"
export DATABASE_URL="postgresql+psycopg:${IX_RESTORE_PG_URI#*:}"
alembic check
python - <<'PY'
from sqlalchemy import select
from app.database import SessionLocal, WorkflowRecord
from app.runtime_models import Plan

with SessionLocal() as db:
    row = db.get(WorkflowRecord, "legacy_fixture")
    assert row and row.name == "Legacy order fixture"
    plan = db.scalar(select(Plan).where(Plan.tenant == "restore_fixture"))
    assert plan and [item["id"] for item in plan.graph["operations"]] == [
        "verify", "normalize", "order", "propose", "crm", "slack",
    ]
print("Legacy workflow and managed plan restored from pg_dump")
PY
