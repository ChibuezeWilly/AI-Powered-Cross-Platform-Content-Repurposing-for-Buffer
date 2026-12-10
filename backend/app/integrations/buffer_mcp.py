"""Buffer integration adapter using Buffer's official remote MCP server and GraphQL API."""

from __future__ import annotations

import asyncio
import hashlib
import logging
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.buffer.client import BufferAuthError, BufferClient, BufferError, gql_string
from app.config import settings
from app.models import (
    BufferChannel,
    BufferOrganization,
    ContentIdea,
    Integration,
    PublishingJob,
    utcnow,
)
from app.present import channel_out, integration_out, iso
from app.security import decrypt_json, encrypt_json
from app.services.buffer_sync import (
    _require,
    connect_saved,
    disconnect_integration,
    save_api_key,
    scheduling_type_for,
)

logger = logging.getLogger("contentradar.integrations.buffer_mcp")


async def discover_buffer_mcp_tools(api_key: str, *, url: str | None = None) -> list[dict[str, Any]]:
    """Connect to Buffer's official remote MCP server with Bearer auth and list available tools."""
    import httpx
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    target_url = (url or settings.buffer_mcp_url).strip()
    async with httpx.AsyncClient(
        headers={"Authorization": f"Bearer {api_key}"},
        timeout=20.0,
    ) as http_client:
        async with streamable_http_client(target_url, http_client=http_client) as (read_stream, write_stream, _):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                listed = await session.list_tools()
                return [
                    {
                        "name": t.name,
                        "description": t.description or "",
                        "input_schema": getattr(t, "inputSchema", None) or {},
                    }
                    for t in listed.tools
                ]


async def call_buffer_mcp_tool(
    api_key: str,
    tool_name: str,
    arguments: dict[str, Any] | None = None,
    *,
    url: str | None = None,
) -> dict[str, Any]:
    """Execute a tool on Buffer's official remote MCP server."""
    import httpx
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    target_url = (url or settings.buffer_mcp_url).strip()
    async with httpx.AsyncClient(
        headers={"Authorization": f"Bearer {api_key}"},
        timeout=30.0,
    ) as http_client:
        async with streamable_http_client(target_url, http_client=http_client) as (read_stream, write_stream, _):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                result = await session.call_tool(tool_name, arguments or {})
                texts = [
                    getattr(block, "text", str(block))
                    for block in (result.content or [])
                ]
                return {
                    "is_error": bool(getattr(result, "isError", False)),
                    "content": texts,
                    "structured": getattr(result, "structuredContent", None),
                }


def _run_async(coro):
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    import concurrent.futures

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


class BufferIntegrationAdapter:
    provider = "buffer"

    def connect_with_api_key(
        self,
        db: Session,
        *,
        workspace_id: str,
        api_key: str,
        discover_mcp: bool = True,
    ) -> dict[str, Any]:
        cleaned_key = api_key.strip()
        if len(cleaned_key) < 8:
            raise BufferError("Enter a valid Buffer API key.")

        discovered_tools: list[dict[str, Any]] = []
        mcp_error: str | None = None

        if discover_mcp:
            try:
                discovered_tools = _run_async(discover_buffer_mcp_tools(cleaned_key))
            except Exception as exc:  # noqa: BLE001
                msg = str(exc)
                if "401" in msg or "Unauthorized" in msg or "invalid" in msg.lower():
                    raise BufferAuthError("Buffer rejected the API key during MCP handshake.", 401) from exc
                mcp_error = msg
                logger.warning("buffer_mcp_discovery_fallback error=%s", msg)

        save_api_key(db, workspace_id, cleaned_key)
        connect_saved(db, workspace_id)

        integration = (
            db.query(Integration)
            .filter(Integration.workspace_id == workspace_id, Integration.provider == "buffer")
            .one()
        )
        details = dict(integration.details or {})
        details["mcp_endpoint"] = settings.buffer_mcp_url
        details["mcp_tools"] = [t["name"] for t in discovered_tools]
        details["mcp_tool_count"] = len(discovered_tools)
        details["mcp_discovery_note"] = mcp_error
        details["last_synced_at"] = utcnow().isoformat()
        integration.details = details
        flag_modified(integration, "details")
        db.commit()
        db.refresh(integration)
        return self.get_status(db, workspace_id)

    def disconnect(self, db: Session, workspace_id: str) -> dict[str, Any]:
        disconnect_integration(db, workspace_id, clear_secret=True)
        return self.get_status(db, workspace_id)

    def get_status(self, db: Session, workspace_id: str) -> dict[str, Any]:
        integration = (
            db.query(Integration)
            .filter(Integration.workspace_id == workspace_id, Integration.provider == "buffer")
            .one_or_none()
        )
        orgs = db.query(BufferOrganization).filter(BufferOrganization.workspace_id == workspace_id).all()
        channels = db.query(BufferChannel).filter(BufferChannel.workspace_id == workspace_id).all()
        base = integration_out(integration)
        details = dict(integration.details or {}) if integration else {}
        return {
            **base,
            "provider": "buffer",
            "mcp_endpoint": settings.buffer_mcp_url,
            "mcp_tools": list(details.get("mcp_tools") or []),
            "mcp_tool_count": int(details.get("mcp_tool_count") or 0),
            "last_synced_at": details.get("last_synced_at"),
            "organizations": [{"id": o.id, "buffer_id": o.buffer_id, "name": o.name} for o in orgs],
            "channels": [channel_out(c) for c in channels],
        }

    def list_channels(self, db: Session, workspace_id: str) -> list[dict[str, Any]]:
        channels = db.query(BufferChannel).filter(BufferChannel.workspace_id == workspace_id).all()
        return [channel_out(c) for c in channels]

    def list_posts(
        self,
        db: Session,
        workspace_id: str,
        *,
        statuses: list[str] | None = None,
        limit: int = 40,
    ) -> list[dict[str, Any]]:
        integration = _require(db, workspace_id)
        secret = decrypt_json(integration.secret_blob)
        token = secret.get("api_key") or secret.get("access_token")
        if not token:
            raise BufferAuthError("Buffer credentials are missing.", 401)
        orgs = db.query(BufferOrganization).filter(BufferOrganization.workspace_id == workspace_id).all()
        channels = {c.buffer_id: c for c in db.query(BufferChannel).filter(BufferChannel.workspace_id == workspace_id).all()}
        results: list[dict[str, Any]] = []
        with BufferClient(token) as client:
            for org in orgs:
                for raw in client.posts(org.buffer_id, statuses=statuses, limit=limit):
                    ch = channels.get(raw.get("channelId") or "")
                    results.append(
                        {
                            "id": raw.get("id"),
                            "text": raw.get("text") or "",
                            "status": raw.get("status") or "",
                            "due_at": raw.get("dueAt"),
                            "sent_at": raw.get("sentAt"),
                            "created_at": raw.get("createdAt"),
                            "channel_id": ch.id if ch else None,
                            "buffer_channel_id": raw.get("channelId"),
                            "channel_name": ch.display_name if ch else "Buffer channel",
                            "platform": ch.service if ch else "",
                        }
                    )
        return results

    def send_post(
        self,
        db: Session,
        *,
        workspace_id: str,
        user_id: str,
        idea_id: str,
        channel_id: str,
        action: str = "draft",
        due_at: str | None = None,
        confirm_publish: bool = False,
    ) -> dict[str, Any]:
        idea = db.get(ContentIdea, idea_id)
        if idea is None or idea.workspace_id != workspace_id:
            raise BufferError("Content draft not found in this workspace.")
        if idea.status not in {"approved", "sent_to_buffer"}:
            raise BufferError("Approve the draft before sending or scheduling to Buffer.")
        if action not in {"draft", "schedule"}:
            raise BufferError("Action must be 'draft' or 'schedule'.")
        if action == "schedule" and not confirm_publish:
            raise BufferError("Explicit confirmation (confirm_publish=true) is required to schedule.")

        channel = db.get(BufferChannel, channel_id)
        if channel is None or channel.workspace_id != workspace_id:
            raise BufferError("Buffer channel not found in this workspace.")

        idempotency_input = f"{workspace_id}:{idea.id}:{channel.id}:{action}:{due_at or 'queue'}"
        idempotency_key = hashlib.sha256(idempotency_input.encode("utf-8")).hexdigest()
        existing_job = (
            db.query(PublishingJob)
            .filter(PublishingJob.idempotency_key == idempotency_key)
            .one_or_none()
        )
        if existing_job is not None and existing_job.status in {"completed", "scheduled", "draft"}:
            return {
                "job_id": existing_job.id,
                "status": existing_job.status,
                "provider_post_id": existing_job.provider_post_id,
                "idempotent_replay": True,
            }

        integration = _require(db, workspace_id)
        secret = decrypt_json(integration.secret_blob)
        token = secret.get("api_key") or secret.get("access_token")
        if not token:
            raise BufferAuthError("Buffer credentials are missing.", 401)

        parsed_due = None
        if due_at:
            parsed_due = datetime.fromisoformat(due_at.replace("Z", "+00:00"))
            if parsed_due.tzinfo is None:
                parsed_due = parsed_due.replace(tzinfo=timezone.utc)

        job = existing_job or PublishingJob(
            workspace_id=workspace_id,
            user_id=user_id,
            provider="buffer",
            idea_id=idea.id,
            channel_id=channel.id,
            action=action,
            idempotency_key=idempotency_key,
            status="pending",
            scheduled_at=parsed_due,
        )
        if existing_job is None:
            db.add(job)
            db.flush()

        mode = "customScheduled" if (action == "schedule" and due_at) else "addToQueue"
        save_to_draft = action == "draft"
        try:
            with BufferClient(token) as client:
                post = client.create_post(
                    channel_id=channel.buffer_id,
                    text=idea.body,
                    scheduling_type=scheduling_type_for(channel.service, channel.channel_type),
                    mode=mode,
                    save_to_draft=save_to_draft,
                    due_at=parsed_due.isoformat() if parsed_due else None,
                )
            job.status = "draft" if save_to_draft else "scheduled"
            job.provider_post_id = str(post.get("id") or "")
            job.response_json = post
            job.error = None
            idea.status = "sent_to_buffer"
            db.commit()
            db.refresh(job)
            return {
                "job_id": job.id,
                "status": job.status,
                "provider_post_id": job.provider_post_id,
                "channel_name": channel.display_name,
                "due_at": iso(job.scheduled_at),
                "idempotent_replay": False,
            }
        except Exception as exc:  # noqa: BLE001
            job.status = "failed"
            job.error = str(exc)
            db.commit()
            raise

    def cancel_post(self, db: Session, workspace_id: str, post_id: str) -> dict[str, Any]:
        integration = _require(db, workspace_id)
        secret = decrypt_json(integration.secret_blob)
        token = secret.get("api_key") or secret.get("access_token")
        if not token:
            raise BufferAuthError("Buffer credentials are missing.", 401)
        query = f"""
        mutation {{
          deletePost(input: {{ id: {gql_string(post_id)} }}) {{
            ... on PostActionSuccess {{ post {{ id status }} }}
            ... on MutationError {{ message }}
          }}
        }}
        """
        with BufferClient(token) as client:
            node = client.execute(query).get("deletePost") or {}
        if node.get("message"):
            raise BufferError(str(node["message"]))
        job = (
            db.query(PublishingJob)
            .filter(PublishingJob.workspace_id == workspace_id, PublishingJob.provider_post_id == post_id)
            .one_or_none()
        )
        if job is not None:
            job.status = "cancelled"
            db.commit()
        return {"cancelled": True, "provider_post_id": post_id}


buffer_adapter = BufferIntegrationAdapter()
