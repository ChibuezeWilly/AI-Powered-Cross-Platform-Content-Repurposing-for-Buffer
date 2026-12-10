"""OAuth 2.0 + PKCE Authorization Server Provider for Content Radar MCP."""

from __future__ import annotations

import logging
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

from mcp.server.auth.provider import (
    AccessToken,
    AuthorizationCode,
    AuthorizationParams,
    IdentityAssertionParams,
    OAuthAuthorizationServerProvider,
    RefreshToken,
)
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken
from pydantic import AnyUrl

from app.config import settings
from app.database import SessionLocal
from app.models import (
    McpAuthorizationCode,
    McpAuthRequest,
    McpConnection,
    McpOAuthClient,
    McpToken,
    utcnow,
)
from app.security import hash_token

logger = logging.getLogger("contentradar.mcp.oauth")

MCP_SCOPES: list[str] = [
    "brand:read",
    "brand:write",
    "research:read",
    "research:write",
    "ideas:read",
    "ideas:write",
    "repurpose:write",
    "analytics:read",
]

BUFFER_MCP_ENDPOINT = "https://mcp.buffer.com/mcp"


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _normalize_scopes(scopes: list[str] | None) -> list[str]:
    if not scopes:
        return list(MCP_SCOPES)
    filtered = [s for s in scopes if s in MCP_SCOPES]
    return filtered or list(MCP_SCOPES)


class ContentRadarAccessToken(AccessToken):
    user_id: str
    workspace_id: str
    connection_id: str


class ContentRadarAuthorizationCode(AuthorizationCode):
    user_id: str
    workspace_id: str


class ContentRadarRefreshToken(RefreshToken):
    user_id: str
    workspace_id: str
    connection_id: str


def _client_from_row(row: McpOAuthClient) -> OAuthClientInformationFull:
    meta = dict(row.metadata_json or {})
    meta.update(
        {
            "client_id": row.client_id,
            "client_name": row.client_name,
            "redirect_uris": row.redirect_uris or [],
            "grant_types": row.grant_types or ["authorization_code", "refresh_token"],
            "response_types": row.response_types or ["code"],
            "scope": row.scope or " ".join(MCP_SCOPES),
            "token_endpoint_auth_method": row.token_endpoint_auth_method or "none",
        }
    )
    return OAuthClientInformationFull.model_validate(meta)


class ContentRadarOAuthProvider(
    OAuthAuthorizationServerProvider[
        ContentRadarAuthorizationCode,
        ContentRadarRefreshToken,
        ContentRadarAccessToken,
    ]
):
    """PostgreSQL/SQLAlchemy-backed OAuth 2.0 + PKCE provider for MCP clients."""

    async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        db = SessionLocal()
        try:
            row = db.get(McpOAuthClient, client_id)
            if row is None:
                return None
            return _client_from_row(row)
        finally:
            db.close()

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        db = SessionLocal()
        try:
            client_id = client_info.client_id or f"cr_mcp_{secrets.token_urlsafe(16)}"
            client_info.client_id = client_id
            meta = client_info.model_dump(mode="json", exclude={"client_secret"})
            secret_hash = hash_token(client_info.client_secret) if client_info.client_secret else None

            existing = db.get(McpOAuthClient, client_id)
            if existing is None:
                existing = McpOAuthClient(
                    client_id=client_id,
                    client_name=client_info.client_name or "MCP Client",
                    client_secret_hash=secret_hash,
                    redirect_uris=[str(u) for u in (client_info.redirect_uris or [])],
                    grant_types=list(client_info.grant_types or ["authorization_code", "refresh_token"]),
                    response_types=list(client_info.response_types or ["code"]),
                    scope=client_info.scope or " ".join(MCP_SCOPES),
                    token_endpoint_auth_method=client_info.token_endpoint_auth_method or "none",
                    metadata_json=meta,
                )
                db.add(existing)
            else:
                existing.client_name = client_info.client_name or existing.client_name
                if secret_hash:
                    existing.client_secret_hash = secret_hash
                existing.redirect_uris = [str(u) for u in (client_info.redirect_uris or [])]
                existing.grant_types = list(client_info.grant_types or ["authorization_code", "refresh_token"])
                existing.response_types = list(client_info.response_types or ["code"])
                existing.scope = client_info.scope or existing.scope
                existing.token_endpoint_auth_method = client_info.token_endpoint_auth_method or existing.token_endpoint_auth_method
                existing.metadata_json = meta
            db.commit()
            logger.info("mcp_oauth_client_registered client_id=%s name=%s", client_id, existing.client_name)
        finally:
            db.close()

    async def authorize(
        self, client: OAuthClientInformationFull, params: AuthorizationParams
    ) -> str:
        db = SessionLocal()
        try:
            scopes = _normalize_scopes(params.scopes)
            auth_req = McpAuthRequest(
                client_id=client.client_id or "",
                redirect_uri=str(params.redirect_uri),
                redirect_uri_provided_explicitly=params.redirect_uri_provided_explicitly,
                state=params.state,
                code_challenge=params.code_challenge,
                scopes=scopes,
                resource=params.resource,
                expires_at=utcnow() + timedelta(minutes=15),
            )
            db.add(auth_req)
            db.commit()
            db.refresh(auth_req)
            consent_base = settings.public_app_url.rstrip("/") + "/mcp/authorize"
            return f"{consent_base}?{urlencode({'request_id': auth_req.id})}"
        finally:
            db.close()

    async def load_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: str
    ) -> ContentRadarAuthorizationCode | None:
        db = SessionLocal()
        try:
            code_hash = hash_token(authorization_code)
            row = db.get(McpAuthorizationCode, code_hash)
            if row is None or row.client_id != client.client_id:
                return None
            if row.used_at is not None:
                return None
            expires_at = _as_utc(row.expires_at)
            if expires_at is None or expires_at <= utcnow():
                return None
            return ContentRadarAuthorizationCode(
                code=authorization_code,
                scopes=list(row.scopes or MCP_SCOPES),
                expires_at=expires_at.timestamp(),
                client_id=row.client_id,
                code_challenge=row.code_challenge,
                redirect_uri=AnyUrl(row.redirect_uri),
                redirect_uri_provided_explicitly=row.redirect_uri_provided_explicitly,
                resource=row.resource,
                subject=f"{row.user_id}:{row.workspace_id}",
                user_id=row.user_id,
                workspace_id=row.workspace_id,
            )
        finally:
            db.close()

    async def exchange_authorization_code(
        self,
        client: OAuthClientInformationFull,
        authorization_code: ContentRadarAuthorizationCode,
    ) -> OAuthToken:
        db = SessionLocal()
        try:
            code_hash = hash_token(authorization_code.code)
            row = db.get(McpAuthorizationCode, code_hash)
            if row is None or row.used_at is not None:
                raise ValueError("Authorization code is invalid or already used.")
            row.used_at = utcnow()

            oauth_client = db.get(McpOAuthClient, client.client_id or "")
            client_name = oauth_client.client_name if oauth_client else (client.client_name or "MCP Client")
            scopes = _normalize_scopes(authorization_code.scopes)

            connection = McpConnection(
                workspace_id=authorization_code.workspace_id,
                user_id=authorization_code.user_id,
                client_id=client.client_id or "",
                client_name=client_name,
                scopes=scopes,
                status="active",
                last_used_at=utcnow(),
            )
            db.add(connection)
            db.flush()

            token_pair = _issue_tokens(
                db=db,
                connection=connection,
                scopes=scopes,
                resource=authorization_code.resource,
            )
            db.commit()
            logger.info(
                "mcp_oauth_connected connection_id=%s workspace_id=%s user_id=%s client_id=%s",
                connection.id,
                connection.workspace_id,
                connection.user_id,
                connection.client_id,
            )
            return token_pair
        finally:
            db.close()

    async def load_refresh_token(
        self, client: OAuthClientInformationFull, refresh_token: str
    ) -> ContentRadarRefreshToken | None:
        db = SessionLocal()
        try:
            row = db.query(McpToken).filter(McpToken.token_hash == hash_token(refresh_token)).one_or_none()
            if row is None or row.token_type != "refresh" or row.client_id != client.client_id:
                return None
            if row.revoked_at is not None:
                return None
            expires_at = _as_utc(row.expires_at)
            if expires_at is None or expires_at <= utcnow():
                return None
            conn = db.get(McpConnection, row.connection_id)
            if conn is None or conn.status != "active" or conn.revoked_at is not None:
                return None
            return ContentRadarRefreshToken(
                token=refresh_token,
                client_id=row.client_id,
                scopes=list(row.scopes or MCP_SCOPES),
                expires_at=int(expires_at.timestamp()),
                resource=row.resource,
                subject=f"{row.user_id}:{row.workspace_id}",
                user_id=row.user_id,
                workspace_id=row.workspace_id,
                connection_id=row.connection_id,
            )
        finally:
            db.close()

    async def exchange_refresh_token(
        self,
        client: OAuthClientInformationFull,
        refresh_token: ContentRadarRefreshToken,
        scopes: list[str],
    ) -> OAuthToken:
        db = SessionLocal()
        try:
            old_row = (
                db.query(McpToken)
                .filter(McpToken.token_hash == hash_token(refresh_token.token))
                .one_or_none()
            )
            if old_row is None or old_row.revoked_at is not None:
                raise ValueError("Refresh token is invalid or revoked.")
            conn = db.get(McpConnection, old_row.connection_id)
            if conn is None or conn.status != "active" or conn.revoked_at is not None:
                raise ValueError("Connection has been revoked.")

            # Rotate refresh token
            old_row.revoked_at = utcnow()
            granted_scopes = _normalize_scopes(scopes or refresh_token.scopes)
            conn.last_used_at = utcnow()

            token_pair = _issue_tokens(
                db=db,
                connection=conn,
                scopes=granted_scopes,
                resource=refresh_token.resource,
            )
            db.commit()
            return token_pair
        finally:
            db.close()

    async def load_access_token(self, token: str) -> ContentRadarAccessToken | None:
        db = SessionLocal()
        try:
            row = db.query(McpToken).filter(McpToken.token_hash == hash_token(token)).one_or_none()
            if row is None or row.token_type != "access" or row.revoked_at is not None:
                return None
            expires_at = _as_utc(row.expires_at)
            if expires_at is None or expires_at <= utcnow():
                return None
            conn = db.get(McpConnection, row.connection_id)
            if conn is None or conn.status != "active" or conn.revoked_at is not None:
                return None

            conn.last_used_at = utcnow()
            db.commit()

            return ContentRadarAccessToken(
                token=token,
                client_id=row.client_id,
                scopes=list(row.scopes or MCP_SCOPES),
                expires_at=int(expires_at.timestamp()),
                resource=row.resource,
                subject=f"{row.user_id}:{row.workspace_id}",
                claims={
                    "user_id": row.user_id,
                    "workspace_id": row.workspace_id,
                    "connection_id": row.connection_id,
                },
                user_id=row.user_id,
                workspace_id=row.workspace_id,
                connection_id=row.connection_id,
            )
        finally:
            db.close()

    async def revoke_token(
        self, token: ContentRadarAccessToken | ContentRadarRefreshToken
    ) -> None:
        db = SessionLocal()
        try:
            token_hash = hash_token(token.token)
            row = db.query(McpToken).filter(McpToken.token_hash == token_hash).one_or_none()
            if row is not None:
                now = utcnow()
                row.revoked_at = now
                db.query(McpToken).filter(
                    McpToken.connection_id == row.connection_id,
                    McpToken.revoked_at.is_(None),
                ).update({McpToken.revoked_at: now}, synchronize_session=False)
                conn = db.get(McpConnection, row.connection_id)
                if conn is not None:
                    conn.status = "revoked"
                    conn.revoked_at = now
                db.commit()
        finally:
            db.close()

    async def exchange_identity_assertion(
        self, client: OAuthClientInformationFull, params: IdentityAssertionParams
    ) -> OAuthToken:
        raise NotImplementedError("Identity assertion grant is not enabled.")


def _issue_tokens(
    *,
    db,
    connection: McpConnection,
    scopes: list[str],
    resource: str | None,
) -> OAuthToken:
    now = utcnow()
    access_ttl = max(300, int(settings.mcp_access_token_expire_seconds))
    refresh_ttl_days = max(1, int(settings.mcp_refresh_token_expire_days))

    raw_access = f"crmcp_{secrets.token_urlsafe(32)}"
    raw_refresh = f"crmcpr_{secrets.token_urlsafe(36)}"

    db.add(
        McpToken(
            connection_id=connection.id,
            workspace_id=connection.workspace_id,
            user_id=connection.user_id,
            client_id=connection.client_id,
            token_type="access",
            token_hash=hash_token(raw_access),
            scopes=scopes,
            resource=resource,
            expires_at=now + timedelta(seconds=access_ttl),
        )
    )
    db.add(
        McpToken(
            connection_id=connection.id,
            workspace_id=connection.workspace_id,
            user_id=connection.user_id,
            client_id=connection.client_id,
            token_type="refresh",
            token_hash=hash_token(raw_refresh),
            scopes=scopes,
            resource=resource,
            expires_at=now + timedelta(days=refresh_ttl_days),
        )
    )
    return OAuthToken(
        access_token=raw_access,
        token_type="Bearer",
        expires_in=access_ttl,
        scope=" ".join(scopes),
        refresh_token=raw_refresh,
    )


def revoke_connection(db, *, connection_id: str, workspace_id: str) -> McpConnection | None:
    conn = db.get(McpConnection, connection_id)
    if conn is None or conn.workspace_id != workspace_id:
        return None
    now = utcnow()
    conn.status = "revoked"
    conn.revoked_at = now
    db.query(McpToken).filter(
        McpToken.connection_id == conn.id,
        McpToken.revoked_at.is_(None),
    ).update({McpToken.revoked_at: now}, synchronize_session=False)
    db.commit()
    db.refresh(conn)
    logger.info("mcp_connection_revoked connection_id=%s workspace_id=%s", conn.id, workspace_id)
    return conn
