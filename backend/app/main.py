import asyncio
import base64
import hashlib
import logging
import os
import secrets
from contextlib import asynccontextmanager
from urllib.parse import parse_qs

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import ai, auth, brands, buffer, ideas, integrations, mcp_oauth, repurpose, research, sources, workspaces
from app.buffer.client import BufferAuthError, BufferError, BufferRateLimitError
from app.config import settings
from app.database import SessionLocal
from app.logging_config import configure_logging
from app.jobs import resume_interrupted_runs
from app.mcp.oauth import MCP_SCOPES
from app.mcp.server import mcp_oauth_provider, mcp_proxy, mcp_server, refresh_mcp_session_manager_if_needed
from app.models import McpOAuthClient
from app.security import hash_token
from mcp.shared.auth import OAuthClientInformationFull
from app.services.buffer_sync import SyncConflict, SyncExpired

logger = logging.getLogger("contentradar.startup")
_startup_tasks: set[asyncio.Task] = set()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    configure_logging()
    if not os.environ.get("PYTEST_CURRENT_TEST"):
        resume_interrupted_runs()
    refresh_mcp_session_manager_if_needed()
    async with mcp_server._lowlevel_server._session_manager.run():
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
app.include_router(sources.router, prefix="/api/v1")
app.include_router(integrations.router, prefix="/api/v1")
app.include_router(ai.router, prefix="/api/v1")
app.include_router(mcp_oauth.router, prefix="/api/v1")


def _oauth_token_error(status_code: int, error: str, description: str) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error": error, "error_description": description},
        headers={"Cache-Control": "no-store", "Pragma": "no-cache"},
    )


@app.post("/register", status_code=201)
async def mcp_oauth_register(request: Request):
    """Accept dynamic registration metadata, including forward-compatible OAuth fields."""
    body = await request.json()
    if not body.get("client_id"):
        body["client_id"] = f"cr_mcp_{secrets.token_urlsafe(16)}"
    if not body.get("client_secret"):
        body.pop("client_secret", None)
        body["token_endpoint_auth_method"] = "none"
    elif body.get("token_endpoint_auth_method") == "none":
        return _oauth_token_error(400, "invalid_client_metadata", "A public client must not register a client_secret.")
    client = OAuthClientInformationFull.model_validate(body)
    await mcp_oauth_provider.register_client(client)
    return client.model_dump(mode="json", exclude_none=True)


@app.post("/token")
async def mcp_oauth_token(request: Request):
    """Handle token requests with Basic or form client credentials and PKCE."""
    form = parse_qs((await request.body()).decode("utf-8"), keep_blank_values=True)
    values = {key: items[-1] for key, items in form.items()}
    client_id = values.get("client_id", "")
    client_secret = values.get("client_secret", "")
    authorization = request.headers.get("authorization", "")
    if authorization.lower().startswith("basic "):
        try:
            basic = base64.b64decode(authorization.split(None, 1)[1]).decode("utf-8")
            basic_id, basic_secret = basic.split(":", 1)
        except (ValueError, UnicodeDecodeError):
            logger.warning("mcp_token_rejected reason=malformed_basic_auth")
            return _oauth_token_error(401, "invalid_client", "Client authentication is malformed.")
        client_id, client_secret = basic_id, basic_secret
    if not client_id:
        return _oauth_token_error(400, "invalid_request", "client_id is required.")

    provider = mcp_oauth_provider
    client = await provider.get_client(client_id)
    if client is None:
        logger.warning("mcp_token_rejected reason=unknown_client client_id=%s", client_id[:80])
        return _oauth_token_error(401, "invalid_client", "The client_id is not registered with this authorization server.")
    db = SessionLocal()
    try:
        client_row = db.get(McpOAuthClient, client_id)
        auth_method = client_row.token_endpoint_auth_method if client_row else "none"
        secret_hash = client_row.client_secret_hash if client_row else None
    finally:
        db.close()
    supported_auth_methods = {None, "none", "client_secret_post", "client_secret_basic"}
    if auth_method not in supported_auth_methods:
        logger.warning("mcp_token_rejected reason=unsupported_client_auth client_id=%s method=%s", client_id[:80], auth_method)
        return _oauth_token_error(401, "invalid_client", "The registered client authentication method is unsupported.")
    if auth_method != "none" and secret_hash:
        if not client_secret or not secrets.compare_digest(hash_token(client_secret), secret_hash):
            logger.warning("mcp_token_rejected reason=invalid_client_secret client_id=%s", client_id[:80])
            return _oauth_token_error(401, "invalid_client", "Client credentials are invalid.")
    elif auth_method != "none" and not secret_hash:
        # Some MCP clients register a confidential method but do not receive a secret.
        # Such clients are public in practice; PKCE below remains mandatory.
        logger.warning("mcp_token_public_fallback client_id=%s method=%s", client_id[:80], auth_method)

    grant_type = values.get("grant_type", "")
    if grant_type == "authorization_code":
        code_value = values.get("code", "")
        code = await provider.load_authorization_code(client, code_value)
        if code is None:
            return _oauth_token_error(400, "invalid_grant", "The authorization code is invalid, expired, or already used.")
        verifier = values.get("code_verifier", "")
        if not verifier:
            return _oauth_token_error(400, "invalid_request", "code_verifier is required.")
        try:
            expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")
        except UnicodeEncodeError:
            return _oauth_token_error(400, "invalid_grant", "The PKCE verifier is invalid.")
        if not secrets.compare_digest(expected, code.code_challenge):
            return _oauth_token_error(400, "invalid_grant", "The PKCE verifier does not match the authorization request.")
        if values.get("redirect_uri") and values["redirect_uri"] != str(code.redirect_uri):
            return _oauth_token_error(400, "invalid_grant", "redirect_uri does not match the authorization request.")
        token = await provider.exchange_authorization_code(client, code)
    elif grant_type == "refresh_token":
        refresh = await provider.load_refresh_token(client, values.get("refresh_token", ""))
        if refresh is None:
            return _oauth_token_error(400, "invalid_grant", "The refresh token is invalid, expired, or revoked.")
        token = await provider.exchange_refresh_token(client, refresh, values.get("scope", "").split())
    else:
        return _oauth_token_error(400, "unsupported_grant_type", "Only authorization_code and refresh_token grants are supported.")
    payload = token.model_dump(mode="json", exclude_none=True)
    payload["token_type"] = "Bearer"
    payload.setdefault("scope", "")
    return JSONResponse(status_code=200, content=payload)


@app.get("/.well-known/oauth-authorization-server")
async def mcp_oauth_metadata():
    """Advertise public PKCE clients alongside confidential OAuth clients."""
    issuer = settings.public_api_url.rstrip("/") + "/"
    base_url = settings.public_api_url.rstrip("/")
    return JSONResponse(
        content={
            "issuer": issuer,
            "authorization_endpoint": f"{base_url}/authorize",
            "token_endpoint": f"{base_url}/token",
            "registration_endpoint": f"{base_url}/register",
            "revocation_endpoint": f"{base_url}/revoke",
            "scopes_supported": MCP_SCOPES,
            "response_types_supported": ["code"],
            "grant_types_supported": ["authorization_code", "refresh_token"],
            "token_endpoint_auth_methods_supported": [
                "none",
                "client_secret_post",
                "client_secret_basic",
            ],
            "code_challenge_methods_supported": ["S256"],
        },
        headers={"Cache-Control": "public, max-age=300"},
    )


app.mount("/", mcp_proxy)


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
