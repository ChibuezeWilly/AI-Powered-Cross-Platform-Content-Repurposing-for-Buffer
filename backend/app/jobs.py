"""Queue research runs. Inline mode runs in the API process when Redis is not used."""

import logging
import threading

from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal
from app.models import JobRecord, ResearchRun
from app.services.research import _is_connection_error, execute_run

logger = logging.getLogger("contentradar.jobs")


def run_research_job(run_id: str, expected_execution: str | None = None) -> None:
    if not _claim(run_id, expected_execution):
        return
    execute_run(run_id)
    db = SessionLocal()
    try:
        run = db.get(ResearchRun, run_id)
        job = db.query(JobRecord).filter(JobRecord.research_run_id == run_id).one_or_none()
        if job is None or run is None:
            return
        job.status = (
            run.status
            if run.status in {"completed", "insufficient", "paused", "stopped", "interrupted"}
            else "failed"
        )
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
            workers = await redis.keys("arq:health-check*")
            if not workers:
                logger.info("no_active_arq_worker_falling_back_inline run_id=%s", run_id)
                return "inline"
            await redis.enqueue_job("research_run", run_id)
        finally:
            await redis.aclose()
        return "arq"
    except Exception:
        logger.exception("research_enqueue_failed run_id=%s", run_id)
        return "inline"


def resume_interrupted_runs() -> list[str]:
    """Restart any research runs that were queued, running, or interrupted by connection loss."""
    db: Session = SessionLocal()
    restarted: list[str] = []
    try:
        candidates = (
            db.query(ResearchRun)
            .filter(ResearchRun.status.in_(["queued", "running", "interrupted", "failed"]))
            .order_by(ResearchRun.created_at.asc())
            .all()
        )
        for run in candidates:
            if run.status == "failed" and not _is_connection_error(run.error or ""):
                continue
            run.status = "queued"
            run.execution = "inline"
            run.error = None
            run.finished_at = None
            job = db.query(JobRecord).filter(JobRecord.research_run_id == run.id).one_or_none()
            if job is not None:
                job.status = "queued"
                job.error = None
            restarted.append(run.id)
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("resume_interrupted_runs_failed")
        return []
    finally:
        db.close()

    for run_id in restarted:
        thread = threading.Thread(
            target=run_research_job,
            args=(run_id, "inline"),
            daemon=True,
            name=f"resume-research-{run_id[:8]}",
        )
        thread.start()
    if restarted:
        logger.info("resumed_interrupted_runs count=%s ids=%s", len(restarted), restarted)
    return restarted


def _claim(run_id: str, expected_execution: str | None) -> bool:
    db: Session = SessionLocal()
    try:
        query = db.query(ResearchRun).filter(ResearchRun.id == run_id, ResearchRun.status == "queued")
        if expected_execution is not None:
            query = query.filter(ResearchRun.execution == expected_execution)
        claimed = query.update({ResearchRun.status: "running"}, synchronize_session=False)
        if not claimed:
            db.rollback()
            return False
        job = db.query(JobRecord).filter(JobRecord.research_run_id == run_id).one_or_none()
        if job is not None:
            job.status = "running"
            job.attempts = (job.attempts or 0) + 1
        db.commit()
        return True
    finally:
        db.close()
