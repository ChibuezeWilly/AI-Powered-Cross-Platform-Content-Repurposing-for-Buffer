from app.buffer.client import BufferAuthError, BufferError
from app.runtime import runtime


def register_user(client, email: str):
    res = client.post(
        "/api/v1/auth/register",
        json={"email": email, "name": email.split("@")[0], "password": "correct-horse"},
    )
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def setup_fake_buffer(client, headers, *, fail_on_channel: str | None = None, expire_on_send: bool = False):
    created_calls: list[dict] = []

    class FakeBuffer:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def account(self):
            return {"id": "acc1", "email": "owner@example.com", "organizations": [{"id": "org1", "name": "Acme"}]}

        def channels(self, organization_id):
            return [
                {
                    "id": "buf-li",
                    "name": "LinkedIn",
                    "displayName": "Acme LinkedIn",
                    "service": "linkedin",
                    "type": "page",
                    "avatar": None,
                    "isQueuePaused": False,
                },
                {
                    "id": "buf-x",
                    "name": "X",
                    "displayName": "Acme X",
                    "service": "twitter",
                    "type": "profile",
                    "avatar": None,
                    "isQueuePaused": False,
                },
                {
                    "id": "buf-th",
                    "name": "Threads",
                    "displayName": "Acme Threads",
                    "service": "threads",
                    "type": "profile",
                    "avatar": None,
                    "isQueuePaused": False,
                },
                {
                    "id": "buf-bs",
                    "name": "Bluesky",
                    "displayName": "Acme Bluesky",
                    "service": "bluesky",
                    "type": "profile",
                    "avatar": None,
                    "isQueuePaused": False,
                },
            ]

        def posts(self, organization_id, statuses=None, limit=50):
            all_posts = [
                {
                    "id": "post-1",
                    "text": "Onboarding takes 14 days when handoffs live in spreadsheets. Here are 3 steps we used to cut it to 4 days.",
                    "status": "sent",
                    "channelId": "buf-li",
                    "sentAt": "2026-11-20T10:00:00Z",
                    "assets": [{"id": "a1", "mimeType": "image/png", "source": "https://example.com/img.png"}],
                },
                {
                    "id": "post-2",
                    "text": "Quick reminder: customer interviews beat internal assumptions every week.",
                    "status": "scheduled",
                    "channelId": "buf-x",
                    "dueAt": "2026-12-05T14:00:00Z",
                },
            ]
            allowed = set(statuses or ["sent", "scheduled", "draft"])
            return [p for p in all_posts if p["status"] in allowed][:limit]

        def create_post(self, *, channel_id, text, scheduling_type, mode, save_to_draft, due_at=None):
            created_calls.append({"channel_id": channel_id, "text": text, "save_to_draft": save_to_draft})
            if expire_on_send:
                raise BufferAuthError("Token expired", 401)
            if fail_on_channel and channel_id == fail_on_channel:
                raise BufferError("Channel temporarily unavailable", 400)
            return {"id": f"buf-sub-{len(created_calls)}", "status": "draft" if save_to_draft else "scheduled", "text": text}

    runtime.buffer_factory = lambda _integration: FakeBuffer()
    assert client.post("/api/v1/buffer/api-key", headers=headers, json={"api_key": "test-buffer-key"}).status_code == 200
    assert client.post("/api/v1/buffer/connect", headers=headers).status_code == 200
    return created_calls


def test_repurpose_end_to_end_workflow(client):
    headers = register_user(client, "creator@example.com")
    created_calls = setup_fake_buffer(client, headers)

    # 1. Fetch Buffer posts with filter & search
    posts_res = client.get(
        "/api/v1/repurpose/buffer-posts",
        headers=headers,
        params={"status": "sent", "platform": "linkedin", "search": "spreadsheets"},
    )
    assert posts_res.status_code == 200, posts_res.text
    posts = posts_res.json()["posts"]
    assert len(posts) == 1
    assert posts[0]["id"] == "post-1"
    assert posts[0]["platform"] == "linkedin"
    assert len(posts[0]["media"]) == 1

    # 2. Voice profile build & retrieval
    voice = client.get("/api/v1/repurpose/voice-profile", headers=headers)
    assert voice.status_code == 200
    assert voice.json()["sample_count"] >= 1
    rebuilt = client.post(
        "/api/v1/repurpose/voice-profile/rebuild",
        headers=headers,
        json={"samples": ["Keep it direct. Skip fluff.", "Short sentences win.", "Ask one clear question."], "use_buffer_history": False},
    )
    assert rebuilt.status_code == 200
    assert rebuilt.json()["confidence_level"] == "established"

    # 3. Create session & analyse source
    sess_res = client.post(
        "/api/v1/repurpose/sessions",
        headers=headers,
        json={
            "source_type": "buffer",
            "source_buffer_post_id": posts[0]["id"],
            "source_platform": "linkedin",
            "original_content": posts[0]["text"],
            "selected_platforms": ["linkedin", "x", "threads", "bluesky"],
        },
    )
    assert sess_res.status_code == 200, sess_res.text
    session = sess_res.json()
    assert session["status"] == "analyzed"
    assert session["analysis"]["main_topic"]
    assert session["analysis"]["facts_and_claims"]

    # 4. Generate platform-native variants & evaluate
    gen_res = client.post(f"/api/v1/repurpose/sessions/{session['id']}/generate", headers=headers)
    assert gen_res.status_code == 200, gen_res.text
    variants = {v["platform"]: v for v in gen_res.json()["variants"]}
    assert set(variants.keys()) == {"linkedin", "x", "threads", "bluesky"}
    assert len(variants["bluesky"]["effective_content"]) <= 300
    assert len(variants["threads"]["effective_content"]) <= 500
    assert variants["linkedin"]["evaluation"]["within_character_limit"] is True

    # 5. Edit LinkedIn & check factual consistency warning when introducing unsupported number
    edit_res = client.patch(
        f"/api/v1/repurpose/sessions/{session['id']}/variants/{variants['linkedin']['id']}",
        headers=headers,
        json={"content": "We reduced onboarding by 99% across 500 companies.\n\nManual edit preserved."},
    )
    assert edit_res.status_code == 200
    assert "99%" in edit_res.json()["evaluation"]["unsupported_numbers"]

    # 6. Regenerate X without losing LinkedIn's manual edit
    regen_res = client.post(
        f"/api/v1/repurpose/sessions/{session['id']}/variants/{variants['x']['id']}/regenerate",
        headers=headers,
        json={"tone_override": "concise"},
    )
    assert regen_res.status_code == 200
    fetched = client.get(f"/api/v1/repurpose/sessions/{session['id']}", headers=headers).json()
    li_after = next(v for v in fetched["variants"] if v["platform"] == "linkedin")
    assert "Manual edit preserved." in li_after["effective_content"]

    # 7. Submitting before approval is blocked
    blocked = client.post(
        f"/api/v1/repurpose/sessions/{session['id']}/submit",
        headers=headers,
        json={"action": "schedule", "confirm_schedule": True},
    )
    assert blocked.status_code == 400

    # 8. Individual + bulk approval
    ind = client.post(
        f"/api/v1/repurpose/sessions/{session['id']}/variants/{variants['x']['id']}/approve",
        headers=headers,
        json={"approved": True},
    )
    assert ind.status_code == 200
    assert ind.json()["approval_status"] == "approved"

    bulk = client.post(f"/api/v1/repurpose/sessions/{session['id']}/approve-all", headers=headers)
    assert bulk.status_code == 200
    assert all(v["approval_status"] == "approved" for v in bulk.json()["variants"])

    # 9. Submit approved to Buffer & verify idempotency (no duplicate posts on second submit)
    sub1 = client.post(
        f"/api/v1/repurpose/sessions/{session['id']}/submit",
        headers=headers,
        json={"action": "schedule", "confirm_schedule": True},
    )
    assert sub1.status_code == 200, sub1.text
    assert sub1.json()["status"] == "completed"
    count_after_first = len(created_calls)
    assert count_after_first >= 4

    sub2 = client.post(
        f"/api/v1/repurpose/sessions/{session['id']}/submit",
        headers=headers,
        json={"action": "schedule", "confirm_schedule": True},
    )
    assert sub2.status_code == 200
    assert len(created_calls) == count_after_first


def test_repurpose_partial_failure_retry_and_tenant_isolation(client):
    headers_a = register_user(client, "usera@example.com")
    headers_b = register_user(client, "userb@example.com")

    # Fail only on X channel initially
    calls = setup_fake_buffer(client, headers_a, fail_on_channel="buf-x")
    sess = client.post(
        "/api/v1/repurpose/sessions",
        headers=headers_a,
        json={
            "source_type": "manual",
            "source_platform": "linkedin",
            "original_content": "Great teams document decisions in writing so new hires ramp in 3 days.",
            "selected_platforms": ["linkedin", "x"],
        },
    ).json()

    # Tenant isolation: User B cannot view User A's session
    forbidden = client.get(f"/api/v1/repurpose/sessions/{sess['id']}", headers=headers_b)
    assert forbidden.status_code == 404

    client.post(f"/api/v1/repurpose/sessions/{sess['id']}/generate", headers=headers_a)
    client.post(f"/api/v1/repurpose/sessions/{sess['id']}/approve-all", headers=headers_a)

    partial = client.post(
        f"/api/v1/repurpose/sessions/{sess['id']}/submit",
        headers=headers_a,
        json={"action": "draft", "confirm_schedule": False},
    )
    assert partial.status_code == 200, partial.text
    assert partial.json()["status"] == "partial_failure"
    by_plat = {v["platform"]: v for v in partial.json()["variants"]}
    assert by_plat["linkedin"]["submission_status"] == "draft"
    assert by_plat["x"]["submission_status"] == "failed"

    # Now fix X channel and retry: LinkedIn must NOT be duplicated
    calls_before_retry = len(calls)
    setup_fake_buffer(client, headers_a, fail_on_channel=None)
    retried = client.post(
        f"/api/v1/repurpose/sessions/{sess['id']}/submit",
        headers=headers_a,
        json={"action": "draft", "confirm_schedule": False},
    )
    assert retried.status_code == 200
    assert retried.json()["status"] == "completed"
    # Only X was retried (no duplicate LinkedIn call)
    assert all(c["channel_id"] == "buf-x" for c in calls[calls_before_retry:])


def test_repurpose_credential_expiration(client):
    headers = register_user(client, "expired@example.com")
    setup_fake_buffer(client, headers, expire_on_send=True)
    sess = client.post(
        "/api/v1/repurpose/sessions",
        headers=headers,
        json={
            "source_type": "manual",
            "source_platform": "linkedin",
            "original_content": "Keep your product roadmap focused on one customer segment at a time.",
            "selected_platforms": ["linkedin"],
        },
    ).json()
    client.post(f"/api/v1/repurpose/sessions/{sess['id']}/generate", headers=headers)
    client.post(f"/api/v1/repurpose/sessions/{sess['id']}/approve-all", headers=headers)
    res = client.post(
        f"/api/v1/repurpose/sessions/{sess['id']}/submit",
        headers=headers,
        json={"action": "schedule", "confirm_schedule": True},
    )
    assert res.status_code == 200
    assert res.json()["status"] == "failed"
    assert res.json()["variants"][0]["submission_status"] == "failed"
    assert "expired" in (res.json()["variants"][0]["submission_error"] or "").lower()
