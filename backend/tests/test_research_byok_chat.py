from datetime import datetime, timezone
from unittest.mock import patch

from app.ai.providers import AIProviderError
from app.database import SessionLocal
from app.models import AIProviderConnection, AIToolExecution, ContentIdea
from app.runtime import runtime
from app.security import decrypt_json
from app.sources.types import SourceItem


def _register_brand_long_audience(client, email: str):
    reg = client.post("/api/v1/auth/register", json={"email": email, "password": "Password123!", "name": "Founder"})
    assert reg.status_code == 200
    token = reg.json()["access_token"]
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).json()
    ws_id = me["workspaces"][0]["id"]
    headers = {"Authorization": f"Bearer {token}", "X-Workspace-Id": ws_id}

    # Intentionally > 300 chars to verify conversation_themes.audience_segment truncation fix
    long_audiences = [
        "AI engineers and software developers building production LLM applications and reliable tool-calling pipelines",
        "Startup founders and technical co-founders evaluating AI products and automation workflows across teams",
        "Engineering leaders and platform teams deploying deterministic AI agents in regulated enterprise environments",
        "Product builders and indie hackers shipping AI-powered developer tools and reliability benchmarks",
    ]
    brand = client.post(
        "/api/v1/brands",
        headers=headers,
        json={
            "name": "AgentOps Lab",
            "industry": "AI Engineering",
            "business_description": "Tools for evaluating and monitoring production AI agents.",
            "product_description": "Agent evaluation and reliability testing platform.",
            "target_audience": long_audiences,
            "problems": "Agents fail silently after tool calls\nHard to measure task completion",
            "questions": "How do teams test agent reliability beyond API 200 status codes?",
            "pillars": [{"name": "Agent Reliability", "description": "Testing and evals"}],
            "tones": ["technical", "educational"],
            "topics": ["Production AI Agent Reliability", "Agent Evals"],
            "goals": ["education"],
            "platforms": ["linkedin", "x"],
        },
    ).json()
    return headers, ws_id, brand["id"]


def test_research_long_audience_stages_findings_and_retry(client):
    headers, _, brand_id = _register_brand_long_audience(client, "research_fix@example.com")

    def collect(_ctx, _queries, _window):
        return [
            SourceItem(
                source_key="src-1",
                title="Why production AI agents need evaluation beyond successful API calls",
                url="https://example.com/agent-evals",
                domain="example.com",
                published_at=datetime.now(timezone.utc),
                excerpt="Developers see tool calls succeed with HTTP 200 even when the agent failed the user's goal.",
                source_type="web",
                date_precision="minute",
            )
        ], []

    runtime.collector_override = collect
    started = client.post("/api/v1/research/runs", headers=headers, json={"brand_id": brand_id})
    assert started.status_code == 200
    run_id = started.json()["id"]

    detail = client.get(f"/api/v1/research/runs/{run_id}", headers=headers).json()
    assert detail["run"]["status"] == "completed"
    assert detail["run"]["sources_processed"] == 1
    assert detail["run"]["opportunities_generated"] >= 1
    stage_names = [s["stage_name"] for s in detail["stages"]]
    assert stage_names == ["planner", "collector", "processor", "analyzer", "strategist", "synthesizer"]
    assert len(detail["findings"]) >= 1

    # Simulate failure at analyzer stage and verify retry_failed_stage resumes cleanly
    def failing_collect(_ctx, _queries, _window):
        return [
            SourceItem(
                source_key="src-2",
                title="Agent regression testing benchmark",
                url="https://example.com/agent-bench",
                domain="example.com",
                published_at=datetime.now(timezone.utc),
                excerpt="Teams need deterministic checks for multi-step agents.",
                source_type="web",
                date_precision="minute",
            )
        ], []

    runtime.collector_override = failing_collect
    runtime.fail_stages = ["analyzer"]
    failed_run = client.post("/api/v1/research/runs", headers=headers, json={"brand_id": brand_id}).json()
    failed_detail = client.get(f"/api/v1/research/runs/{failed_run['id']}", headers=headers).json()
    assert failed_detail["run"]["status"] == "failed"
    assert failed_detail["run"]["stages_completed"] == ["planner", "collector", "processor"]
    retried = client.post(f"/api/v1/research/runs/{failed_run['id']}/retry-stage", headers=headers)
    assert retried.status_code == 200
    after_retry = client.get(f"/api/v1/research/runs/{failed_run['id']}", headers=headers).json()
    assert after_retry["run"]["status"] == "completed"
    assert after_retry["run"]["retry_count"] == 1


def test_byok_providers_and_contextual_chat_e2e(client):
    headers_a, ws_a, brand_a = _register_brand_long_audience(client, "byok_a@example.com")
    headers_b, _, _ = _register_brand_long_audience(client, "byok_b@example.com")

    # Seed research & opportunity
    runtime.collector_override = lambda _c, _q, _w: (
        [
            SourceItem(
                source_key="s-e2e",
                title="Production AI Agent Evaluation Guide",
                url="https://example.com/eval-guide",
                domain="example.com",
                published_at=datetime.now(timezone.utc),
                excerpt="Measuring task completion matters more than counting tool 200 OKs.",
                source_type="web",
                date_precision="minute",
            )
        ],
        [],
    )
    client.post("/api/v1/research/runs", headers=headers_a, json={"brand_id": brand_a})
    opps = client.get(f"/api/v1/opportunities?brand_id={brand_a}", headers=headers_a).json()["opportunities"]
    assert len(opps) >= 1
    opp_id = opps[0]["id"]

    # Invalid API key rejected cleanly
    with patch("app.api.ai.validate_and_list_models", side_effect=AIProviderError("Invalid API key", 401)):
        bad = client.post(
            "/api/v1/ai/providers",
            headers=headers_a,
            json={"provider": "openai", "api_key": "sk-invalid-key-123"},
        )
        assert bad.status_code == 401

    # Save valid OpenAI & Anthropic keys (encrypted, never returned)
    with patch("app.api.ai.validate_and_list_models", return_value=["gpt-4.1-mini", "gpt-4.1"]):
        oai = client.post(
            "/api/v1/ai/providers",
            headers=headers_a,
            json={"provider": "openai", "api_key": "sk-secret-openai-999", "label": "My OpenAI"},
        )
        assert oai.status_code == 200, oai.text
        conn_id = oai.json()["connection"]["id"]
        assert "sk-secret-openai-999" not in oai.text

    with patch("app.api.ai.validate_and_list_models", return_value=["claude-sonnet-4-20250514"]):
        ant = client.post(
            "/api/v1/ai/providers",
            headers=headers_a,
            json={"provider": "anthropic", "api_key": "sk-ant-secret-888", "is_default": False},
        )
        assert ant.status_code == 200
        assert "sk-ant-secret-888" not in ant.text

    # Verify encryption in DB & tenant isolation
    db = SessionLocal()
    try:
        row = db.get(AIProviderConnection, conn_id)
        assert "sk-secret-openai-999" not in row.secret_blob
        assert decrypt_json(row.secret_blob)["api_key"] == "sk-secret-openai-999"
    finally:
        db.close()

    assert client.post(f"/api/v1/ai/providers/{conn_id}/test", headers=headers_b).status_code == 404

    # Start contextual conversation on the opportunity
    conv_res = client.post(
        "/api/v1/ai/conversations",
        headers=headers_a,
        json={"brand_id": brand_a, "context_type": "opportunity", "context_id": opp_id, "provider_connection_id": conn_id},
    )
    assert conv_res.status_code == 200
    conv_id = conv_res.json()["conversation"]["id"]

    # Non-streaming tool-calling turn creating a draft
    tool_responses = iter(
        [
            {
                "text": "",
                "tool_calls": [
                    {
                        "id": "call_1",
                        "name": "create_content_draft",
                        "arguments": {
                            "title": "Why 200 OK isn't enough for AI agents",
                            "platform": "linkedin",
                            "body": "API 200 responses don't prove task completion.",
                            "opportunity_id": opp_id,
                        },
                    }
                ],
                "usage": {"prompt_tokens": 50, "completion_tokens": 20},
            },
            {
                "text": "I created a draft grounded in [Production AI Agent Evaluation Guide](https://example.com/eval-guide).",
                "tool_calls": [],
                "usage": {"prompt_tokens": 80, "completion_tokens": 25},
            },
        ]
    )
    with patch("app.services.ai_chat.chat_complete", side_effect=lambda **_kw: next(tool_responses)):
        msg_res = client.post(
            f"/api/v1/ai/conversations/{conv_id}/messages",
            headers=headers_a,
            json={"content": "Why is this an opportunity? Create a LinkedIn draft.", "stream": False},
        )
        assert msg_res.status_code == 200, msg_res.text
        data = msg_res.json()
        assert "https://example.com/eval-guide" in data["assistant_message"]["content"]
        assert len(data["assistant_message"]["citations"]) >= 1

    # SSE streaming turn
    with patch("app.services.ai_chat.stream_chat", return_value=iter(["Task completion ", "beats HTTP 200."])):
        sse = client.post(
            f"/api/v1/ai/conversations/{conv_id}/messages",
            headers=headers_a,
            json={"content": "Summarize the strongest angle.", "stream": True},
        )
        assert sse.status_code == 200
        assert "event: token" in sse.text
        assert "Task completion " in sse.text

    # Verify draft and tool execution persisted
    db = SessionLocal()
    try:
        assert db.query(ContentIdea).filter(ContentIdea.workspace_id == ws_a, ContentIdea.title == "Why 200 OK isn't enough for AI agents").count() == 1
        assert db.query(AIToolExecution).filter(AIToolExecution.conversation_id == conv_id).count() == 1
    finally:
        db.close()

    # Revoke key
    rev = client.delete(f"/api/v1/ai/providers/{conn_id}", headers=headers_a)
    assert rev.status_code == 200
