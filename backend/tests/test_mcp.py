import json
from urllib.parse import parse_qs, urlparse

from app.database import SessionLocal
from app.models import ContentOpportunity, ResearchRun, ResearchSource
from app.security import pkce_pair


def _register_and_brand(client, email: str, brand_name: str):
    res = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "name": "Test User", "workspace_name": f"{brand_name} WS"},
    )
    assert res.status_code == 200, res.text
    token = res.json()["access_token"]
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).json()
    ws_id = me["workspaces"][0]["id"]
    headers = {"Authorization": f"Bearer {token}", "X-Workspace-Id": ws_id}

    brand_res = client.post(
        "/api/v1/brands",
        headers=headers,
        json={
            "name": brand_name,
            "industry": "B2B SaaS",
            "business_description": f"{brand_name} helps teams automate content operations.",
            "product_description": "AI workflow intelligence",
            "target_audience": ["Marketing Leaders", "Founders"],
            "problems": "Inconsistent publishing\nManual research",
            "questions": "How do we scale content without losing voice?",
            "pillars": [{"name": "Content Ops", "description": "Workflows and automation"}],
            "tones": ["educational", "conversational"],
            "words_to_use": ["workflow", "clarity"],
            "words_to_avoid": ["synergy"],
            "topics": ["AI workflows", "B2B content"],
            "goals": ["education"],
            "platforms": ["linkedin", "x"],
        },
    )
    assert brand_res.status_code == 200, brand_res.text
    return headers, ws_id, brand_res.json()["id"]


def _seed_research(workspace_id: str, brand_id: str, topic: str):
    db = SessionLocal()
    try:
        run = ResearchRun(
            workspace_id=workspace_id,
            brand_id=brand_id,
            status="completed",
            stage="completed",
            progress=100,
            config={"focus_topics": [topic]},
        )
        db.add(run)
        db.flush()
        src = ResearchSource(
            run_id=run.id,
            workspace_id=workspace_id,
            brand_id=brand_id,
            title=f"{topic} Benchmark Report",
            url="https://example.com/benchmark-report",
            normalized_url="https://example.com/benchmark-report",
            domain="example.com",
            excerpt=f"Teams adopting {topic} reduced manual drafting time by 40%.",
            source_type="web",
        )
        db.add(src)
        db.flush()
        opp = ContentOpportunity(
            run_id=run.id,
            workspace_id=workspace_id,
            brand_id=brand_id,
            topic=topic,
            explanation=f"Growing interest in {topic}.",
            why_it_matters="Saves engineering and marketing time.",
            audience_reason="Directly answers founder workflow questions.",
            platforms=["linkedin", "x"],
            scores={"overall": 0.91},
            sources=[src],
        )
        db.add(opp)
        db.commit()
        return run.id, opp.id, src.id
    finally:
        db.close()


def _oauth_connect_mcp(client, user_headers: dict[str, str], client_name: str = "Claude Test"):
    # 1. Dynamic client registration
    reg = client.post(
        "/register",
        json={
            "client_name": client_name,
            "redirect_uris": ["https://claude.ai/api/mcp/auth_callback"],
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "token_endpoint_auth_method": "none",
        },
    )
    assert reg.status_code == 201, reg.text
    client_id = reg.json()["client_id"]

    # 2. Authorization request with PKCE
    verifier, challenge = pkce_pair()
    auth_res = client.get(
        "/authorize",
        params={
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": "https://claude.ai/api/mcp/auth_callback",
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "state": "xyz-state",
        },
        follow_redirects=False,
    )
    assert auth_res.status_code == 302, auth_res.text
    location = auth_res.headers["location"]
    req_id = parse_qs(urlparse(location).query)["request_id"][0]

    # 3. Consent screen fetch & approval
    req_info = client.get(f"/api/v1/mcp/oauth/request/{req_id}", headers=user_headers)
    assert req_info.status_code == 200, req_info.text
    assert req_info.json()["client_name"] == client_name

    approve = client.post(
        "/api/v1/mcp/oauth/approve",
        headers=user_headers,
        json={"request_id": req_id},
    )
    assert approve.status_code == 200, approve.text
    redirect_to = approve.json()["redirect_to"]
    code = parse_qs(urlparse(redirect_to).query)["code"][0]

    # 4. Exchange code for access + refresh tokens
    tok = client.post(
        "/token",
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": "https://claude.ai/api/mcp/auth_callback",
            "client_id": client_id,
            "code_verifier": verifier,
        },
    )
    assert tok.status_code == 200, tok.text
    token_data = tok.json()
    return client_id, token_data["access_token"], token_data["refresh_token"]


def _mcp_rpc(client, access_token: str, method: str, params: dict | None = None, session_id: str | None = None, rpc_id: int = 1):
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Accept": "application/json, text/event-stream",
        "Content-Type": "application/json",
    }
    if session_id:
        headers["Mcp-Session-Id"] = session_id
    payload = {"jsonrpc": "2.0", "method": method}
    if not method.startswith("notifications/"):
        payload["id"] = rpc_id
    if params is not None:
        payload["params"] = params
    return client.post("/mcp", headers=headers, json=payload)


def _init_mcp_session(client, access_token: str) -> str:
    init_res = _mcp_rpc(
        client,
        access_token,
        "initialize",
        {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "pytest-client", "version": "1.0.0"},
        },
    )
    assert init_res.status_code == 200, init_res.text
    session_id = init_res.headers.get("mcp-session-id")
    assert session_id
    notif = _mcp_rpc(client, access_token, "notifications/initialized", {}, session_id=session_id)
    assert notif.status_code in (200, 202)
    return session_id


def test_mcp_oauth_discovery_and_invalid_token(client):
    as_meta = client.get("/.well-known/oauth-authorization-server")
    assert as_meta.status_code == 200
    assert "authorization_endpoint" in as_meta.json()
    assert "token_endpoint" in as_meta.json()

    rs_meta = client.get("/.well-known/oauth-protected-resource/mcp")
    assert rs_meta.status_code == 200

    unauth = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert unauth.status_code == 401

    bad = _mcp_rpc(client, "invalid-token-value", "initialize", {})
    assert bad.status_code == 401


def test_mcp_tools_discovery_execution_and_confirmation(client):
    headers, ws_id, brand_id = _register_and_brand(client, "owner@example.com", "Acme Radar")
    _, opp_id, _ = _seed_research(ws_id, brand_id, "AI workflows")

    # Save a Buffer API key to verify it is NEVER leaked via MCP
    client.post("/api/v1/buffer/api-key", headers=headers, json={"api_key": "secret-buffer-key-do-not-leak"})

    _, access_token, _ = _oauth_connect_mcp(client, headers, "Claude Desktop")
    session_id = _init_mcp_session(client, access_token)

    # Tool discovery
    listed = _mcp_rpc(client, access_token, "tools/list", {}, session_id=session_id, rpc_id=2)
    assert listed.status_code == 200, listed.text
    tool_names = {t["name"] for t in listed.json()["result"]["tools"]}
    expected_tools = {
        "get_brand_profile",
        "update_brand_context",
        "search_industry_research",
        "get_trending_topics",
        "get_research_sources",
        "research_topic",
        "get_audience_insights",
        "get_content_opportunities",
        "analyze_content_performance",
        "generate_content_ideas",
        "create_content_draft",
        "repurpose_content",
    }
    assert expected_tools.issubset(tool_names)

    # 1. get_brand_profile
    res = _mcp_rpc(
        client, access_token, "tools/call",
        {"name": "get_brand_profile", "arguments": {}},
        session_id=session_id, rpc_id=3,
    )
    assert res.status_code == 200
    body_text = json.dumps(res.json())
    assert "Acme Radar" in body_text
    assert "secret-buffer-key-do-not-leak" not in body_text

    # 2. update_brand_context requires confirm=true
    preview = _mcp_rpc(
        client, access_token, "tools/call",
        {"name": "update_brand_context", "arguments": {"industry": "Enterprise AI", "confirm": False}},
        session_id=session_id, rpc_id=4,
    )
    preview_data = preview.json()["result"]["structuredContent"]
    assert preview_data["requires_confirmation"] is True
    assert preview_data["updated"] is False

    confirmed = _mcp_rpc(
        client, access_token, "tools/call",
        {"name": "update_brand_context", "arguments": {"industry": "Enterprise AI", "confirm": True}},
        session_id=session_id, rpc_id=5,
    )
    confirmed_data = confirmed.json()["result"]["structuredContent"]
    assert confirmed_data["updated"] is True
    assert confirmed_data["brand"]["industry"] == "Enterprise AI"

    # 3. search_industry_research & get_research_sources & get_trending_topics
    search = _mcp_rpc(
        client, access_token, "tools/call",
        {"name": "search_industry_research", "arguments": {"query": "AI workflows"}},
        session_id=session_id, rpc_id=6,
    )
    assert search.json()["result"]["structuredContent"]["total_opportunities"] >= 1

    trending = _mcp_rpc(
        client, access_token, "tools/call",
        {"name": "get_trending_topics", "arguments": {}},
        session_id=session_id, rpc_id=7,
    )
    assert len(trending.json()["result"]["structuredContent"]["trending_topics"]) >= 1

    sources = _mcp_rpc(
        client, access_token, "tools/call",
        {"name": "get_research_sources", "arguments": {}},
        session_id=session_id, rpc_id=8,
    )
    assert sources.json()["result"]["structuredContent"]["total"] >= 1

    # 4. research_topic reuses recent matching run
    rt = _mcp_rpc(
        client, access_token, "tools/call",
        {"name": "research_topic", "arguments": {"topic": "AI workflows"}},
        session_id=session_id, rpc_id=9,
    )
    assert rt.json()["result"]["structuredContent"]["reused_existing"] is True

    # 5. audience insights, opportunities, performance
    aud = _mcp_rpc(
        client, access_token, "tools/call",
        {"name": "get_audience_insights", "arguments": {}},
        session_id=session_id, rpc_id=10,
    )
    assert "Marketing Leaders" in aud.json()["result"]["structuredContent"]["target_audience"]

    opps = _mcp_rpc(
        client, access_token, "tools/call",
        {"name": "get_content_opportunities", "arguments": {}},
        session_id=session_id, rpc_id=11,
    )
    assert len(opps.json()["result"]["structuredContent"]["opportunities"]) >= 1

    perf = _mcp_rpc(
        client, access_token, "tools/call",
        {"name": "analyze_content_performance", "arguments": {}},
        session_id=session_id, rpc_id=12,
    )
    assert perf.json()["result"]["structuredContent"]["buffer_api_connected_in_content_radar"] is False

    # 6. generate_content_ideas, create_content_draft, repurpose_content
    gen = _mcp_rpc(
        client, access_token, "tools/call",
        {"name": "generate_content_ideas", "arguments": {"opportunity_id": opp_id, "count": 1}},
        session_id=session_id, rpc_id=13,
    )
    assert len(gen.json()["result"]["structuredContent"]["ideas"]) == 1

    draft = _mcp_rpc(
        client, access_token, "tools/call",
        {"name": "create_content_draft", "arguments": {"platform": "linkedin", "topic": "AI workflows"}},
        session_id=session_id, rpc_id=14,
    )
    assert draft.json()["result"]["structuredContent"]["draft"]["status"] == "draft"

    rep = _mcp_rpc(
        client, access_token, "tools/call",
        {"name": "repurpose_content", "arguments": {"content": "AI workflows save 40% drafting time.", "target_platforms": ["linkedin", "x"]}},
        session_id=session_id, rpc_id=15,
    )
    assert len(rep.json()["result"]["structuredContent"]["variants"]) == 2


def test_mcp_tenant_isolation_and_revocation(client):
    headers_a, ws_a, brand_a = _register_and_brand(client, "alice@example.com", "Alice Brand")
    headers_b, ws_b, brand_b = _register_and_brand(client, "bob@example.com", "Bob Brand")
    _seed_research(ws_a, brand_a, "Alice Secret Topic")

    _, token_a, refresh_a = _oauth_connect_mcp(client, headers_a, "Alice Claude")
    _, token_b, _ = _oauth_connect_mcp(client, headers_b, "Bob ChatGPT")

    # Bob cannot see Alice's brand or research even if passing Alice's brand_id
    session_b = _init_mcp_session(client, token_b)
    cross_brand = _mcp_rpc(
        client, token_b, "tools/call",
        {"name": "get_brand_profile", "arguments": {"brand_id": brand_a}},
        session_id=session_b, rpc_id=2,
    )
    assert cross_brand.json()["result"]["isError"] is True

    bob_search = _mcp_rpc(
        client, token_b, "tools/call",
        {"name": "search_industry_research", "arguments": {"query": "Alice Secret"}},
        session_id=session_b, rpc_id=3,
    )
    assert bob_search.json()["result"]["structuredContent"]["total_opportunities"] == 0

    # Alice lists and revokes her connection; Bob cannot revoke Alice's connection
    conns_a = client.get("/api/v1/mcp/connections", headers=headers_a).json()["connections"]
    assert len(conns_a) == 1
    conn_id = conns_a[0]["id"]

    bob_revoke = client.post(f"/api/v1/mcp/connections/{conn_id}/revoke", headers=headers_b)
    assert bob_revoke.status_code == 404

    alice_revoke = client.post(f"/api/v1/mcp/connections/{conn_id}/revoke", headers=headers_a)
    assert alice_revoke.status_code == 200
    assert alice_revoke.json()["status"] == "revoked"

    # Revoked token is rejected immediately on /mcp
    after_revoke = _mcp_rpc(client, token_a, "initialize", {})
    assert after_revoke.status_code == 401


def test_builtin_workspace_assistant_zero_setup(client):
    headers, ws_id, brand_id = _register_and_brand(client, "nontech@example.com", "Simple Brand")
    _seed_research(ws_id, brand_id, "Audience growth workflows")

    res = client.post(
        "/api/v1/mcp/assistant",
        headers=headers,
        json={"message": "What should we write about next?", "brand_id": brand_id},
    )
    assert res.status_code == 200, res.text
    data = res.json()
    assert "Simple Brand" in data["answer"]
    assert len(data["sources"]) >= 1

    saved = client.post(
        "/api/v1/mcp/assistant/save-draft",
        headers=headers,
        json={
            "brand_id": brand_id,
            "title": "Next Post Idea",
            "platform": "linkedin",
            "body": "Here is a clean draft from the built-in assistant.",
            "source_ids": [data["sources"][0]["id"]],
        },
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["idea"]["status"] == "draft"
    assert len(saved.json()["idea"]["sources"]) == 1
