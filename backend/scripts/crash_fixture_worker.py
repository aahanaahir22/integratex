"""Disposable Celery worker that loses a child on either side of a CRM test write."""
import os
import signal

from app import runtime_worker
from app.runtime_config import settings

if settings().mode != "local" or settings().connector_mode != "stub":
    raise RuntimeError("Crash fixture must only use the local stub runtime")

apply_effect = runtime_worker.apply_effect


def apply_and_kill(run, step, change, attempt, fault):
    if step == "crm" and run.payment_id.startswith("pi_crash_before_"):
        os.kill(os.getpid(), signal.SIGKILL)
    apply_effect(run, step, change, attempt, fault)
    if step == "crm":
        os.kill(os.getpid(), signal.SIGKILL)


runtime_worker.apply_effect = apply_and_kill
celery_app = runtime_worker.celery_app
