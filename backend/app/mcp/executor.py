"""Internal MCP tool discovery and execution layer inside Content Radar."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any

from mcp.server.auth.middleware.auth_context import AuthenticatedUser, auth_context_var
from sqlalchemy.orm import Session

from app.mcp.oauth import MCP_SCOPES, ContentRadarAccessToken
from app.mcp.server import mcp_server
from app.models import McpToolExecution

logger = logging.getLogger("contentradar.mcp.executor")


def discover_native_tools() -> list[dict[str, Any]]:
    """Return all tools registered on Content Radar's native MCPServer."""
    tools = mcp_server._tool_manager.list_tools()
    return [
        {
            "name": t.name,
            "description": t.description or "",
            "input_schema": getattr(t, "parameters", None) or {},
        }
        for t in tools
    ]


async def execute_native_tool(
    db: Session,
    *,
    workspace_id: str,
    user_id: str,
    tool_name: str,
    arguments: dict[str, Any] | None = None,
    timeout_seconds: float = 30.0,
) -> dict[str, Any]:
    """Execute a Content Radar MCP tool internally with workspace context & audit logging."""
    args = dict(arguments or {})
    started = time.perf_counter()

    synthetic_token = ContentRadarAccessToken(
        token="internal",
        client_id="content-radar-internal",
        scopes=list(MCP_SCOPES),
        expires_at=int(time.time()) + 300,
        resource=None,
        subject=f"{user_id}:{workspace_id}",
        claims={"user_id": user_id, "workspace_id": workspace_id, "connection_id": "internal"},
        user_id=user_id,
        workspace_id=workspace_id,
        connection_id="internal",
    )
    auth_user = AuthenticatedUser(synthetic_token)
    reset_tok = auth_context_var.set(auth_user)
    status = "succeeded"
    error_msg: str | None = None
    result_data: Any = None

    try:
        raw = await asyncio.wait_for(
            mcp_server._tool_manager.call_tool(tool_name, args, context=None, convert_result=False),
            timeout=timeout_seconds,
        )
        result_data = raw
        return {
            "tool_name": tool_name,
            "status": "succeeded",
            "result": raw,
        }
    except Exception as exc:  # noqa: BLE001
        status = "failed"
        error_msg = str(exc)
        logger.warning("internal_mcp_tool_failed tool=%s error=%s", tool_name, error_msg)
        raise
    finally:
        auth_context_var.reset(reset_tok)
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        summary = ""
        if result_data is not None:
            try:
                summary = json.dumps(result_data, default=str)[:500]
            except Exception:
                summary = str(result_data)[:500]
        try:
            db.add(
                McpToolExecution(
                    workspace_id=workspace_id,
                    user_id=user_id,
                    tool_name=tool_name,
                    provider="content_radar",
                    arguments_json=args,
                    status=status,
                    result_summary=summary,
                    error=error_msg,
                    duration_ms=elapsed_ms,
                )
            )
            db.commit()
        except Exception:  # noqa: BLE001
            db.rollback()
