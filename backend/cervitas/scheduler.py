"""Long-running scheduler for a self-hosted deployment (GitHub Actions uses cron instead)."""

from __future__ import annotations

import logging

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from . import digest, pipeline, representatives

log = logging.getLogger("cervitas.scheduler")


def _ingest_due() -> None:
    ids = pipeline.due_sources()
    if ids:
        log.info("ingesting %d due sources", len(ids))
        pipeline.ingest(ids)
        pipeline.post_process()


def run_forever() -> None:
    s = BlockingScheduler(timezone="Europe/London")
    s.add_job(_ingest_due, "interval", minutes=30, id="ingest", max_instances=1, coalesce=True)
    s.add_job(representatives.refresh, CronTrigger(day_of_week="mon", hour=4), id="reps")
    s.add_job(digest.send_due, CronTrigger(day_of_week="sun", hour=7), kwargs={"frequency": "weekly"}, id="weekly")
    s.add_job(digest.send_due, CronTrigger(day=1, hour=7), kwargs={"frequency": "monthly"}, id="monthly")
    _ingest_due()
    s.start()
