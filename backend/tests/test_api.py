from datetime import datetime, timedelta, timezone

from app.runtime import runtime
from app.sources.types import SourceItem


def register(client, email="ada@example.com"):
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "name": "Ada Lovelace", "password": "correct-horse"},
    )
    assert response.status_code == 200, response.text
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def brand_payload(**overrides):
    tomorrow = datetime.now() + timedelta(days=1)
    payload = {
        "name": "Northwind",
        "website": "https://northwind.example",
        "industry": "operations software",
        "business_description": "Northwind helps operations teams shorten customer onboarding.",
        "product_description": "A checklist product for the first week of customer onboarding.",
        "target_audience": "operations leaders at software companies",
        "characteristics": "Small teams that own onboarding",
        "problems": "customer onboarding delays",
        "questions": "How long should onboarding take?",
        "geographic_market": "North America",
        "topics": ["customer onboarding"],
        "pillars": [{"name": "Customer onboarding", "description": "Practical onboarding for operations teams"}],
        "topics_to_avoid": ["celebrity gossip"],
        "goals": ["education"],
        "platforms": ["linkedin"],
        "tones": ["educational"],
        "words_to_use": ["clear"],
        "words_to_avoid": ["synergy"],
        "time_window_hours": 72,
        "enable_hacker_news": True,
        "timezone": "UTC",
        "cadence": [{"platform": "linkedin", "weekday": tomorrow.weekday(), "hour": 15, "minute": 0}],
    }
    payload.update(overrides)
    return payload


def test_register_login_and_reject_duplicate(client):
    headers = register(client)
    me = client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["user"]["email"] == "ada@example.com"
    assert me.json()["workspaces"][0]["role"] == "owner"
    duplicate = client.post(
        "/api/v1/auth/register",
        json={"email": "ada@example.com", "name": "Ada", "password": "correct-horse"},
    )
    assert duplicate.status_code == 409
    bad = client.post("/api/v1/auth/login", json={"email": "ada@example.com", "password": "wrong-password"})
    assert bad.status_code == 401


def test_research_ideas_and_buffer_send(client):
    headers = register(client)
    created = client.post("/api/v1/brands", headers=headers, json=brand_payload())
    assert created.status_code == 200, created.text
    brand_id = created.json()["id"]

    def collect(_ctx, _queries, _window):
        item = SourceItem(
            source_key="story-1",
            title="Customer onboarding delays are stretching the first week",
            url="https://example.com/onboarding-delays",
            domain="example.com",
            published_at=datetime.now(timezone.utc),
            excerpt=(
                "Customer onboarding delays are slowing operations leaders. "
                "The first week of customer onboarding is where handoffs stall."
            ),
            source_type="web",
            date_precision="minute",
        )
        return [item], []

    runtime.collector_override = collect
    started = client.post("/api/v1/research/runs", headers=headers, json={"brand_id": brand_id})
    assert started.status_code == 200, started.text
    run_id = started.json()["id"]
    detail = client.get(f"/api/v1/research/runs/{run_id}", headers=headers)
    assert detail.status_code == 200
    body = detail.json()
    assert body["run"]["status"] == "completed"
    assert body["opportunities"]
    assert body["report"]["body"]
    opportunity_id = body["opportunities"][0]["id"]

    generated = client.post("/api/v1/ideas/generate", headers=headers, json={"opportunity_id": opportunity_id})
    assert generated.status_code == 200, generated.text
    idea = generated.json()["ideas"][0]
    assert idea["body"]
    assert idea["status"] == "draft"

    approved = client.post(
        f"/api/v1/ideas/{idea['id']}/decision",
        headers=headers,
        json={"decision": "approved", "note": "Ready to file in Buffer."},
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"

    class FakeBuffer:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def account(self):
            return {"id": "acc", "email": "ada@example.com", "organizations": [{"id": "org1", "name": "Northwind"}]}

        def channels(self, organization_id):
            assert organization_id == "org1"
            return [
                {
                    "id": "ch1",
                    "name": "LinkedIn",
                    "displayName": "Northwind",
                    "service": "linkedin",
                    "type": "page",
                    "avatar": None,
                    "isQueuePaused": False,
                }
            ]

        def create_idea(self, organization_id, title, text):
            assert organization_id == "org1"
            assert text
            return "buffer-idea-1"

        def scheduled_posts(self, organization_id):
            return []

    runtime.buffer_factory = lambda _integration: FakeBuffer()
    saved = client.post("/api/v1/buffer/api-key", headers=headers, json={"api_key": "buffer-test-key"})
    assert saved.status_code == 200, saved.text
    assert saved.json()["has_api_key"] is True
    assert saved.json()["connected"] is False

    edited = client.patch("/api/v1/buffer/api-key", headers=headers, json={"api_key": "buffer-test-key-2"})
    assert edited.status_code == 200, edited.text
    assert edited.json()["has_api_key"] is True
    assert edited.json()["api_key_preview"].endswith("ey-2")

    connected = client.post("/api/v1/buffer/connect", headers=headers)
    assert connected.status_code == 200, connected.text
    assert connected.json()["connected"] is True
    assert connected.json()["has_api_key"] is True
    buffer_status = client.get("/api/v1/buffer/status", headers=headers).json()
    organization_id = buffer_status["organizations"][0]["id"]
    channel_id = buffer_status["channels"][0]["id"]
    assigned = client.patch(f"/api/v1/buffer/channels/{channel_id}", headers=headers, json={"brand_id": brand_id})
    assert assigned.status_code == 200

    blocked = client.post(
        f"/api/v1/buffer/ideas/{idea['id']}/send",
        headers=headers,
        json={"channel_id": channel_id, "action": "schedule", "confirm_schedule": False},
    )
    assert blocked.status_code == 400

    sent = client.post(
        f"/api/v1/buffer/ideas/{idea['id']}/send",
        headers=headers,
        json={"organization_id": organization_id, "action": "idea"},
    )
    assert sent.status_code == 200, sent.text
    assert sent.json()["sync"]["buffer_id"] == "buffer-idea-1"
    assert sent.json()["idea"]["status"] == "sent_to_buffer"
    again = client.post(
        f"/api/v1/buffer/ideas/{idea['id']}/send",
        headers=headers,
        json={"organization_id": organization_id, "action": "idea"},
    )
    assert again.status_code == 200
    assert again.json()["sync"]["buffer_id"] == "buffer-idea-1"

    gaps = client.get("/api/v1/buffer/gaps", headers=headers, params={"brand_id": brand_id})
    assert gaps.status_code == 200, gaps.text
    assert gaps.json()["recommendations"]

    disconnected = client.post("/api/v1/buffer/disconnect", headers=headers)
    assert disconnected.status_code == 200, disconnected.text
    assert disconnected.json()["connected"] is False
    assert disconnected.json()["has_api_key"] is True

    deleted = client.delete("/api/v1/buffer/api-key", headers=headers)
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["connected"] is False
    assert deleted.json()["has_api_key"] is False


def test_token_expires_after_24_hours(client):
    import jwt

    from app.config import settings

    assert settings.access_token_expire_minutes == 1440
    headers = register(client, email="ttl@example.com")
    token = headers["Authorization"].split(" ", 1)[1]
    payload = jwt.decode(token, settings.secret_key, algorithms=["HS256"])
    delta_seconds = payload["exp"] - int(datetime.now(timezone.utc).timestamp())
    assert 23 * 3600 <= delta_seconds <= 24 * 3600 + 60


def test_interrupted_research_auto_resumes_on_startup(client):
    import time

    import httpx

    from app.database import SessionLocal
    from app.jobs import resume_interrupted_runs
    from app.models import ResearchRun

    headers = register(client, email="resume@example.com")
    brand_id = client.post("/api/v1/brands", headers=headers, json=brand_payload()).json()["id"]

    # First run fails at collector with a connection error -> marked interrupted
    def failing_collect(_ctx, _queries, _window):
        raise httpx.ConnectError("Network unreachable")

    runtime.collector_override = failing_collect
    started = client.post("/api/v1/research/runs", headers=headers, json={"brand_id": brand_id})
    assert started.status_code == 200
    run_id = started.json()["id"]

    detail = client.get(f"/api/v1/research/runs/{run_id}", headers=headers).json()
    assert detail["run"]["status"] == "interrupted"
    assert "planner" in detail["run"]["stages_completed"]

    # Now connection recovers -> startup recovery resumes from collector and completes
    def recovered_collect(_ctx, _queries, _window):
        return [
            SourceItem(
                source_key="recovered-1",
                title="Customer onboarding checklist cuts first-week delays",
                url="https://example.com/recovered",
                domain="example.com",
                published_at=datetime.now(timezone.utc),
                excerpt="Customer onboarding delays drop when operations leaders standardize handoffs.",
                source_type="web",
                date_precision="minute",
            )
        ], []

    runtime.collector_override = recovered_collect
    restarted = resume_interrupted_runs()
    assert run_id in restarted

    for _ in range(30):
        db = SessionLocal()
        row = db.get(ResearchRun, run_id)
        status = row.status if row else None
        db.close()
        if status == "completed":
            break
        time.sleep(0.1)

    final = client.get(f"/api/v1/research/runs/{run_id}", headers=headers).json()
    assert final["run"]["status"] == "completed"
    assert len(final["sources"]) == 1
