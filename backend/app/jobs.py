"""Queue research runs. Inline mode runs in the API process when Redis is not used."""

import logging

from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal
from app.models import JobRecord, ResearchRun
from app.services.research import execute_run

logger = logging.getLogger("contentradar.jobs")


def run_research_job(run_id: str) -> None:
    _mark(run_id, "running", increment=True)
    execute_run(run_id)
    db = SessionLocal()
    try:
        run = db.get(ResearchRun, run_id)
        job = db.query(JobRecord).filter(JobRecord.research_run_id == run_id).one_or_none()
        if job is None or run is None:
            return
        job.status = "completed" if run.status in {"completed", "insufficient"} else "failed"
        job.error = run.error
        db.commit()
    finally:
        db.close()


async def enqueue_research(run_id: str) -> str:
    if settings.research_inline:
        return "inline"
    try:
        from arq import create_pool
        from arq.connections import RedisSettings

        redis = await create_pool(RedisSettings.from_dsn(settings.redis_url))
        try:
            await redis.enqueue_job("research_run", run_id)
        finally:
            await redis.aclose()
        return "arq"
    except Exception:
        logger.exception("research_enqueue_failed run_id=%s", run_id)
        return "inline"


def _mark(run_id: str, status: str, increment: bool = False) -> None:
    db: Session = SessionLocal()
    try:
        job = db.query(JobRecord).filter(JobRecord.research_run_id == run_id).one_or_none()
        if job is None:
            return
        job.status = status
        if increment:
            job.attempts = (job.attempts or 0) + 1
        db.commit()
    finally:
        db.close()
