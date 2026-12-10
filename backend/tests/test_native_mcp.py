from unittest.mock import patch

from app.buffer.client import BufferAuthError
from app.database import SessionLocal
from app.models import BufferChannel, BufferOrganization, ContentIdea, Integration, PublishingJob
from app.security import decrypt_json


def _setup_user_and_brand(client, email: str, brand_name: str):
    reg = client.post("/api/v1/auth/register", json={"email": email, "password": "Password123!", "name": "Tester"})
    assert reg.status_code == 200
    token = reg.json()["access_token"]
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).json()
    ws_id = me["workspaces"][0]["id"]
    headers = {"Authorization": f"Bearer {token}", "X-Workspace-Id": ws_id}
    brand = client.post(
        "/api/v1/brands",
        headers=headers,
        json={
            "name": brand_name,
            "industry": "SaaS",
            "business_description": f"{brand_name} builds content automation tools.",
            "product_description": "Scheduling and research workspace.",
            "target_audience": ["Founders"],
            "pillars": [{"name": "Growth", "description": "Audience growth"}],
            "tones": ["educational"],
            "goals": ["education"],
            "platforms": ["linkedin", "x"],
        },
    ).json()
    return headers, ws_id, brand["id"]


def test_native_mcp_tool_discovery_execution_and_audit(client):
    headers_a, ws_a, brand_a = _setup_user_and_brand(client, "nativea@example.com", "Native A")
    headers_b, _, _ = _setup_user_and_brand(client, "nativeb@example.com", "Native B")

    tools_res = client.get("/api/v1/mcp/tools", headers=headers_a)
    assert tools_res.status_code == 200
    names = {t["name"] for t in tools_res.json()["tools"]}
    for required in {
        "discover_topics",
        "find_conversations",
        "research_topic",
        "get_content_opportunities",
        "get_source_links",
        "analyze_audience_questions",
        "generate_content",
        "generate_content_variations",
        "rewrite_content",
        "edit_content",
        "adapt_content_for_platform",
        "generate_content_calendar",
        "create_draft",
        "get_draft",
        "update_draft",
        "list_drafts",
        "delete_draft",
        "approve_draft",
        "reject_draft",
        "get_content_library",
        "publish_content",
        "schedule_content",
        "get_scheduled_posts",
        "get_publishing_queue",
        "cancel_scheduled_post",
        "get_publishing_status",
        "get_content_performance",
        "get_channel_analytics",
        "compare_content_performance",
        "analyze_content_trends",
        "suggest_content_improvements",
        "list_integrations",
        "connect_integration",
        "disconnect_integration",
        "get_integration_status",
        "list_connected_channels",
    }:
        assert required in names, f"Missing tool: {required}"

    # Create and approve a draft via internal MCP executor
    created = client.post(
        "/api/v1/mcp/tools/create_draft/execute",
        headers=headers_a,
        json={"arguments": {"title": "Native MCP Draft", "body": "Clear draft body.", "platform": "linkedin"}},
    )
    assert created.status_code == 200, created.text
    draft_id = created.json()["result"]["draft"]["id"]

    # Workspace B cannot read Workspace A's draft via internal MCP executor
    cross = client.post(
        "/api/v1/mcp/tools/get_draft/execute",
        headers=headers_b,
        json={"arguments": {"draft_id": draft_id}},
    )
    assert cross.status_code == 400

    # Approve via internal MCP executor
    approved = client.post(
        "/api/v1/mcp/tools/approve_draft/execute",
        headers=headers_a,
        json={"arguments": {"draft_id": draft_id, "note": "Looks good"}},
    )
    assert approved.status_code == 200
    assert approved.json()["result"]["draft"]["status"] == "approved"

    # Execution audit log recorded
    execs = client.get("/api/v1/mcp/executions", headers=headers_a).json()["executions"]
    assert len(execs) >= 2
    assert execs[0]["tool_name"] in {"create_draft", "approve_draft"}


def test_buffer_mcp_connect_encryption_scheduling_idempotency_and_disconnect(client):
    headers, ws_id, brand_id = _setup_user_and_brand(client, "buf@example.com", "Buf Brand")

    # 1. Invalid Buffer credentials fail cleanly
    with patch("app.integrations.buffer_mcp.discover_buffer_mcp_tools", side_effect=BufferAuthError("Invalid key", 401)):
        bad = client.post(
            "/api/v1/integrations/buffer/connect",
            headers=headers,
            json={"api_key": "bad-buffer-key-12345"},
        )
        assert bad.status_code == 401

    # 2. Valid Buffer connect discovers MCP tools, encrypts secret at rest, and syncs channels
    async def fake_discover(api_key: str, *, url: str | None = None):
        return [{"name": "create_post", "description": "Create Buffer post", "input_schema": {}}]

    def fake_connect_saved(db, workspace_id):
        org = BufferOrganization(workspace_id=workspace_id, buffer_id="org-1", name="Acme Buffer Org")
        db.add(org)
        db.flush()
        db.add(
            BufferChannel(
                workspace_id=workspace_id,
                organization_id=org.id,
                buffer_id="ch-buf-1",
                name="Acme LinkedIn",
                display_name="Acme LinkedIn",
                service="linkedin",
            )
        )
        integ = db.query(Integration).filter(Integration.workspace_id == workspace_id, Integration.provider == "buffer").one()
        integ.status = "connected"
        db.commit()
        return integ

    with (
        patch("app.integrations.buffer_mcp.discover_buffer_mcp_tools", side_effect=fake_discover),
        patch("app.integrations.buffer_mcp.connect_saved", side_effect=fake_connect_saved),
    ):
        ok = client.post(
            "/api/v1/integrations/buffer/connect",
            headers=headers,
            json={"api_key": "valid-secret-buffer-key"},
        )
        assert ok.status_code == 200, ok.text
        body = ok.json()
        assert body["connected"] is True
        assert body["mcp_tool_count"] == 1
        assert "create_post" in body["mcp_tools"]
        assert "valid-secret-buffer-key" not in str(body)

    # Verify credential encrypted at rest in DB
    db = SessionLocal()
    try:
        integ = db.query(Integration).filter(Integration.workspace_id == ws_id, Integration.provider == "buffer").one()
        assert "valid-secret-buffer-key" not in integ.secret_blob
        assert decrypt_json(integ.secret_blob)["api_key"] == "valid-secret-buffer-key"
        ch = db.query(BufferChannel).filter(BufferChannel.workspace_id == ws_id).one()
        idea = ContentIdea(workspace_id=ws_id, brand_id=brand_id, status="approved", title="Ready", body="Hello Buffer!", platform="linkedin")
        db.add(idea)
        db.commit()
        db.refresh(idea)
        ch_id, idea_id = ch.id, idea.id
    finally:
        db.close()

    # 3. Scheduling requires confirm_publish=True and is idempotent on repeat calls
    unconfirmed = client.post(
        "/api/v1/integrations/buffer/schedule",
        headers=headers,
        json={"idea_id": idea_id, "channel_id": ch_id, "action": "schedule", "confirm_publish": False},
    )
    assert unconfirmed.status_code == 400

    with patch("app.buffer.client.BufferClient.create_post", return_value={"id": "buf-post-99", "status": "scheduled"}) as mock_create:
        sched1 = client.post(
            "/api/v1/integrations/buffer/schedule",
            headers=headers,
            json={"idea_id": idea_id, "channel_id": ch_id, "action": "schedule", "confirm_publish": True},
        )
        assert sched1.status_code == 200, sched1.text
        assert sched1.json()["provider_post_id"] == "buf-post-99"
        assert sched1.json()["idempotent_replay"] is False

        sched2 = client.post(
            "/api/v1/integrations/buffer/schedule",
            headers=headers,
            json={"idea_id": idea_id, "channel_id": ch_id, "action": "schedule", "confirm_publish": True},
        )
        assert sched2.status_code == 200
        assert sched2.json()["idempotent_replay"] is True
        assert mock_create.call_count == 1

    # 4. Disconnect clears stored credentials and channels
    disc = client.post("/api/v1/integrations/buffer/disconnect", headers=headers)
    assert disc.status_code == 200
    assert disc.json()["connected"] is False
    db = SessionLocal()
    try:
        integ = db.query(Integration).filter(Integration.workspace_id == ws_id, Integration.provider == "buffer").one()
        assert integ.secret_blob == ""
        assert db.query(PublishingJob).filter(PublishingJob.workspace_id == ws_id).count() == 1
    finally:
        db.close()
