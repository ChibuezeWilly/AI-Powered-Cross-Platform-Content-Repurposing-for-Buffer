from arq.connections import RedisSettings

from app.config import settings
from app.jobs import run_research_job


async def research_run(ctx, run_id: str) -> None:
    run_research_job(run_id, expected_execution="arq")


class WorkerSettings:
    functions = [research_run]
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
    max_tries = 2
    job_timeout = 600
