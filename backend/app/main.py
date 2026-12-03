import asyncio
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import auth, brands, buffer, ideas, repurpose, research, workspaces
from app.buffer.client import BufferAuthError, BufferError, BufferRateLimitError
from app.config import settings
from app.database import SessionLocal
from app.logging_config import configure_logging
from app.jobs import resume_interrupted_runs
from app.services.buffer_sync import SyncConflict, SyncExpired

logger = logging.getLogger("contentradar.startup")
_startup_tasks: set[asyncio.Task] = set()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    configure_logging()
    if not os.environ.get("PYTEST_CURRENT_TEST"):
        resume_interrupted_runs()
    yield


app = FastAPI(title="Content Radar", lifespan=lifespan)
origins = [origin.strip() for origin in settings.cors_origins.split(",") if origin.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins or ["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(auth.router, prefix="/api/v1")
app.include_router(workspaces.router, prefix="/api/v1")
app.include_router(brands.router, prefix="/api/v1")
app.include_router(research.router, prefix="/api/v1")
app.include_router(ideas.router, prefix="/api/v1")
app.include_router(buffer.router, prefix="/api/v1")
app.include_router(repurpose.router, prefix="/api/v1")


@app.get("/api/v1/health")
def health():
    return {"status": "ok"}


@app.exception_handler(SyncConflict)
async def conflict_handler(_request: Request, exc: SyncConflict):
    return JSONResponse(status_code=409, content={"detail": str(exc)})


@app.exception_handler(SyncExpired)
async def expired_handler(_request: Request, exc: SyncExpired):
    return JSONResponse(status_code=401, content={"detail": str(exc)})


@app.exception_handler(BufferAuthError)
async def buffer_auth_handler(_request: Request, exc: BufferAuthError):
    return JSONResponse(status_code=401, content={"detail": str(exc)})


@app.exception_handler(BufferRateLimitError)
async def buffer_rate_handler(_request: Request, exc: BufferRateLimitError):
    return JSONResponse(status_code=429, content={"detail": str(exc)})


@app.exception_handler(BufferError)
async def buffer_handler(_request: Request, exc: BufferError):
    return JSONResponse(status_code=400, content={"detail": str(exc)})
