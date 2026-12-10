"""Send approved ideas to Buffer and keep tokens on the server."""

import hashlib
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import httpx
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.buffer.client import BufferAuthError, BufferClient, BufferError, BufferRateLimitError
from app.config import settings
from app.models import BufferChannel, BufferOrganization, BufferSyncRecord, Integration, OAuthState, utcnow
from app.runtime import runtime
from app.security import decrypt_json, encrypt_json, pkce_pair
from app.textutil import clean_ready_to_post

SCOPES = "posts:write posts:read ideas:read ideas:write account:read offline_access"
OPEN_BUFFER_URL = "https://publish.buffer.com"


class SyncConflict(Exception):
    pass


class SyncExpired(Exception):
    pass


def sync_decision(existing: BufferSyncRecord | None, now: datetime) -> str:
    if existing is None:
        return "create"
    if existing.status == "success" and existing.buffer_id:
        return "return"
    updated = existing.updated_at or now
    if updated.tzinfo is None:
        updated = updated.replace(tzinfo=timezone.utc)
    if existing.status == "pending" and (now - updated).total_seconds() < 30:
        return "conflict"
    return "resume"


def scheduling_type_for(service: str, channel_type: str) -> str:
    service = (service or "").lower()
    channel_type = (channel_type or "").lower()
    if service == "instagram" and channel_type == "profile":
        return "notification"
    if service == "facebook" and channel_type == "group":
        return "notification"
    return "automatic"


def oauth_enabled() -> bool:
    return bool(settings.buffer_client_id)


def begin_oauth(db: Session, workspace_id: str, user_id: str) -> str:
    if not settings.buffer_client_id:
        raise BufferError("Buffer OAuth is not configured. Add BUFFER_CLIENT_ID or paste a personal API key.")
    verifier, challenge = pkce_pair()
    state = pkce_pair()[0]
    db.add(
        OAuthState(
            state=state,
            workspace_id=workspace_id,
            user_id=user_id,
            verifier_blob=encrypt_json({"verifier": verifier}),
            expires_at=utcnow() + timedelta(minutes=10),
        )
    )
    db.commit()
    params = {
        "client_id": settings.buffer_client_id,
        "redirect_uri": settings.buffer_redirect_uri,
        "response_type": "code",
        "scope": SCOPES,
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "prompt": "consent",
    }
    return settings.buffer_auth_url + "?" + urlencode(params)


def finish_oauth(db: Session, code: str, state: str, http: httpx.Client | None = None) -> str:
    row = db.query(OAuthState).filter(OAuthState.state == state).one_or_none()
    if row is None or row.expires_at < utcnow():
        raise BufferError("The Buffer login session expired. Start the connection again.")
    verifier = decrypt_json(row.verifier_blob)["verifier"]
    tokens = exchange_code(code, verifier, http=http)
    _store_tokens(db, row.workspace_id, tokens, "oauth")
    workspace_id = row.workspace_id
    db.delete(row)
    db.commit()
    sync_account(db, workspace_id)
    return workspace_id


def exchange_code(code: str, verifier: str, http: httpx.Client | None = None) -> dict:
    payload = {
        "client_id": settings.buffer_client_id,
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": settings.buffer_redirect_uri,
        "code_verifier": verifier,
    }
    if settings.buffer_client_secret:
        payload["client_secret"] = settings.buffer_client_secret
    return _token_request(payload, http)


def refresh_tokens(db: Session, integration: Integration, http: httpx.Client | None = None) -> bool:
    secrets = decrypt_json(integration.secret_blob)
    refresh = secrets.get("refresh_token")
    if not refresh or (integration.details or {}).get("auth_kind") != "oauth":
        return False
    payload = {
        "client_id": settings.buffer_client_id,
        "grant_type": "refresh_token",
        "refresh_token": refresh,
    }
    if settings.buffer_client_secret:
        payload["client_secret"] = settings.buffer_client_secret
    try:
        tokens = _token_request(payload, http)
    except BufferAuthError:
        integration.status = "expired"
        integration.last_error = "Buffer refresh token was rejected. Connect the account again."
        db.commit()
        return False
    _store_tokens(db, integration.workspace_id, tokens, "oauth")
    return True


def _token_request(payload: dict, http: httpx.Client | None) -> dict:
    owns = http is None
    http = http or httpx.Client(timeout=30)
    try:
        response = http.post(settings.buffer_token_url, data=payload, headers={"Content-Type": "application/x-www-form-urlencoded"})
    finally:
        if owns:
            http.close()
    if response.status_code == 401:
        raise BufferAuthError("Buffer rejected the token exchange.", 401)
    body = response.json()
    if response.status_code >= 400 or body.get("error"):
        description = body.get("error_description") or body.get("error") or response.text
        if body.get("error") in {"invalid_grant", "invalid_client"}:
            raise BufferAuthError(str(description), response.status_code)
        raise BufferError(str(description), response.status_code)
    if not body.get("access_token"):
        raise BufferError("Buffer did not return an access token.")
    return body


def save_api_key(db: Session, workspace_id: str, api_key: str) -> Integration:
    _store_tokens(db, workspace_id, {"access_token": api_key}, "api_key", status="disconnected")
    return _integration(db, workspace_id)


def update_api_key(db: Session, workspace_id: str, api_key: str) -> Integration | None:
    integration = _integration(db, workspace_id)
    if integration is None:
        return None
    _store_tokens(db, workspace_id, {"access_token": api_key}, "api_key", status="disconnected")
    return _integration(db, workspace_id)


def delete_api_key(db: Session, workspace_id: str) -> None:
    integration = _integration(db, workspace_id)
    if integration is not None:
        db.delete(integration)
    db.query(BufferChannel).filter(BufferChannel.workspace_id == workspace_id).delete()
    db.query(BufferOrganization).filter(BufferOrganization.workspace_id == workspace_id).delete()
    db.commit()


def connect_saved(db: Session, workspace_id: str) -> Integration:
    integration = _integration(db, workspace_id)
    if integration is None or not integration.secret_blob:
        raise BufferError("Save a Buffer API key before connecting.")
    sync_account(db, workspace_id, allow_disconnected=True)
    return _integration(db, workspace_id)


def disconnect_integration(db: Session, workspace_id: str, *, clear_secret: bool = False) -> Integration | None:
    integration = _integration(db, workspace_id)
    if integration is None:
        return None
    integration.status = "disconnected"
    integration.last_error = None
    if clear_secret:
        integration.secret_blob = ""
        integration.details = {}
        db.query(BufferChannel).filter(BufferChannel.workspace_id == workspace_id).delete(synchronize_session=False)
        db.query(BufferOrganization).filter(BufferOrganization.workspace_id == workspace_id).delete(synchronize_session=False)
    db.commit()
    db.refresh(integration)
    return integration


def connect_api_key(db: Session, workspace_id: str, api_key: str) -> Integration:
    _store_tokens(db, workspace_id, {"access_token": api_key}, "api_key")
    try:
        sync_account(db, workspace_id)
    except SyncExpired as exc:
        raise BufferAuthError(str(exc)) from exc
    return _integration(db, workspace_id)


def _store_tokens(db: Session, workspace_id: str, tokens: dict, kind: str, status: str = "connected") -> None:
    expires_at = None
    if tokens.get("expires_in"):
        expires_at = (utcnow() + timedelta(seconds=int(tokens["expires_in"]))).isoformat()
    secret = {
        "access_token": tokens.get("access_token"),
        "refresh_token": tokens.get("refresh_token"),
        "expires_at": expires_at,
    }
    if kind == "api_key":
        secret = {"api_key": tokens.get("access_token")}
    integration = _integration(db, workspace_id)
    if integration is None:
        integration = Integration(workspace_id=workspace_id, provider="buffer")
        db.add(integration)
    integration.secret_blob = encrypt_json(secret)
    integration.status = status
    integration.last_error = None
    integration.details = {**(integration.details or {}), "auth_kind": kind, "scopes": tokens.get("scope", SCOPES if kind == "oauth" else "")}
    db.commit()


def sync_account(db: Session, workspace_id: str, allow_disconnected: bool = False) -> dict:
    integration = _integration(db, workspace_id) if allow_disconnected else _require(db, workspace_id)
    if integration is None:
        raise SyncExpired("Buffer is not connected.")
    try:
        with _client(integration) as client:
            account = client.account()
            organizations = account.get("organizations") or []
            seen_orgs = set()
            for org in organizations:
                seen_orgs.add(org["id"])
                row = (
                    db.query(BufferOrganization)
                    .filter(BufferOrganization.workspace_id == workspace_id, BufferOrganization.buffer_id == org["id"])
                    .one_or_none()
                )
                if row is None:
                    row = BufferOrganization(workspace_id=workspace_id, buffer_id=org["id"], name=org.get("name") or "")
                    db.add(row)
                else:
                    row.name = org.get("name") or row.name
                db.flush()
                _sync_channels(db, client, workspace_id, row)
            for existing in db.query(BufferOrganization).filter(BufferOrganization.workspace_id == workspace_id).all():
                if existing.buffer_id not in seen_orgs:
                    db.delete(existing)
            integration.details = {**(integration.details or {}), "account_email": account.get("email"), "account_id": account.get("id")}
            integration.status = "connected"
            integration.last_error = None
            db.commit()
            return account
    except BufferAuthError as exc:
        _expire(db, integration, str(exc))
        raise SyncExpired(str(exc)) from exc


def _sync_channels(db: Session, client, workspace_id: str, organization: BufferOrganization) -> None:
    channels = client.channels(organization.buffer_id)
    seen = set()
    for channel in channels:
        seen.add(channel["id"])
        row = (
            db.query(BufferChannel)
            .filter(BufferChannel.workspace_id == workspace_id, BufferChannel.buffer_id == channel["id"])
            .one_or_none()
        )
        if row is None:
            row = BufferChannel(workspace_id=workspace_id, buffer_id=channel["id"])
            db.add(row)
        row.organization_id = organization.id
        row.name = channel.get("name") or ""
        row.display_name = channel.get("displayName") or channel.get("name") or ""
        row.service = channel.get("service") or ""
        row.channel_type = channel.get("type") or ""
        row.avatar = channel.get("avatar")
        row.is_queue_paused = bool(channel.get("isQueuePaused"))
        row.updated_at = utcnow()
    for existing in db.query(BufferChannel).filter(BufferChannel.organization_id == organization.id).all():
        if existing.buffer_id not in seen:
            db.delete(existing)


def send_idea(
    db: Session,
    *,
    workspace_id: str,
    idea,
    action: str,
    organization_buffer_id: str | None,
    channel: BufferChannel | None,
    confirm_schedule: bool,
    due_at: datetime | None,
) -> BufferSyncRecord:
    idea.body = clean_ready_to_post(idea.body)
    if action == "schedule" and not confirm_schedule:
        raise BufferError("Scheduling publishes later through Buffer. Confirm that you want Buffer to queue this post.")
    if action in {"draft", "schedule"} and channel is None:
        raise BufferError("Choose a connected channel.")
    if action == "idea" and not organization_buffer_id:
        raise BufferError("Choose a Buffer organization.")
    if action == "schedule":
        mode = "customScheduled" if due_at else "addToQueue"
        save_draft = False
    elif action == "draft":
        mode = "customScheduled" if due_at else "addToQueue"
        save_draft = True
    else:
        mode = "addToQueue"
        save_draft = True
    request_hash = hashlib.sha256(f"{action}|{idea.title}|{idea.body}|{getattr(channel, 'buffer_id', '')}".encode()).hexdigest()
    existing = db.query(BufferSyncRecord).filter(BufferSyncRecord.idea_id == idea.id, BufferSyncRecord.action == action).one_or_none()
    decision = sync_decision(existing, utcnow())
    if decision == "return":
        return existing
    if decision == "conflict":
        raise SyncConflict("A Buffer send for this idea is already in progress.")
    if existing is None:
        existing = BufferSyncRecord(
            workspace_id=workspace_id,
            idea_id=idea.id,
            action=action,
            idempotency_key=f"{idea.id}:{action}",
            status="pending",
            request_hash=request_hash,
        )
        db.add(existing)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            existing = db.query(BufferSyncRecord).filter(BufferSyncRecord.idea_id == idea.id, BufferSyncRecord.action == action).one()
            if existing.status == "success":
                return existing
            raise SyncConflict("A Buffer send for this idea is already in progress.")
    else:
        existing.status = "pending"
        existing.error = None
        existing.request_hash = request_hash
        existing.updated_at = utcnow()
        db.commit()

    integration = _require(db, workspace_id)

    def attempt() -> dict:
        with _client(integration) as client:
            if action == "idea":
                buffer_id = client.create_idea(organization_buffer_id, idea.title[:200], idea.body)
                return {"id": buffer_id, "kind": "idea"}
            schedule = scheduling_type_for(channel.service, channel.channel_type)
            due = due_at.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z") if due_at else None
            if due_at and due_at.tzinfo is None:
                due = due_at.replace(tzinfo=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
            post = client.create_post(
                channel_id=channel.buffer_id,
                text=idea.body,
                scheduling_type=schedule,
                mode=mode,
                save_to_draft=save_draft,
                due_at=due,
            )
            return post

    try:
        result = attempt()
    except BufferAuthError:
        refreshed = refresh_tokens(db, integration)
        if not refreshed:
            _expire(db, integration, "Buffer credentials expired.")
            existing.status = "failed"
            existing.error = "Buffer credentials expired."
            db.commit()
            raise SyncExpired("Buffer credentials expired. Connect the account again.")
        db.refresh(integration)
        try:
            result = attempt()
        except BufferAuthError as exc:
            _expire(db, integration, str(exc))
            existing.status = "failed"
            existing.error = str(exc)
            db.commit()
            raise SyncExpired(str(exc)) from exc
    except BufferRateLimitError as exc:
        existing.status = "failed"
        existing.error = str(exc)
        db.commit()
        raise
    except BufferError as exc:
        existing.status = "failed"
        existing.error = str(exc)
        db.commit()
        raise

    existing.status = "success"
    existing.buffer_id = str(result.get("id"))
    existing.response = result
    existing.error = None
    idea.status = "sent_to_buffer"
    db.commit()
    db.refresh(existing)
    return existing


def scheduled_posts(db: Session, workspace_id: str, organization_buffer_id: str) -> list[dict]:
    integration = _require(db, workspace_id)
    try:
        with _client(integration) as client:
            return client.scheduled_posts(organization_buffer_id)
    except BufferAuthError as exc:
        refreshed = refresh_tokens(db, integration)
        if not refreshed:
            _expire(db, integration, str(exc))
            raise SyncExpired(str(exc)) from exc
        db.refresh(integration)
        with _client(integration) as client:
            return client.scheduled_posts(organization_buffer_id)


def _client(integration: Integration):
    if runtime.buffer_factory:
        return runtime.buffer_factory(integration)
    secrets = decrypt_json(integration.secret_blob)
    token = secrets.get("access_token") or secrets.get("api_key")
    if not token:
        raise BufferAuthError("No Buffer token is stored.")
    return BufferClient(token)


def _integration(db: Session, workspace_id: str) -> Integration | None:
    return db.query(Integration).filter(Integration.workspace_id == workspace_id, Integration.provider == "buffer").one_or_none()


def _require(db: Session, workspace_id: str) -> Integration:
    integration = _integration(db, workspace_id)
    if integration is None or integration.status != "connected":
        raise SyncExpired("Buffer is not connected.")
    return integration


def _expire(db: Session, integration: Integration, message: str) -> None:
    integration.status = "expired"
    integration.last_error = message
    db.commit()
