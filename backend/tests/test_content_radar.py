from datetime import datetime, timezone

from app.runtime import runtime
from app.sources.types import SourceItem


def _auth_headers(client, email: str, name: str = "Founder"):
    reg = client.post("/api/v1/auth/register", json={"email": email, "password": "Password123!", "name": name})
    assert reg.status_code == 200, reg.text
    token = reg.json()["access_token"]
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).json()
    ws_id = me["workspaces"][0]["id"]
    return {"Authorization": f"Bearer {token}", "X-Workspace-Id": ws_id}, ws_id


def _create_brand(client, headers, *, name: str, website: str = "", brand_type: str = "creator"):
    res = client.post(
        "/api/v1/brands",
        headers=headers,
        json={
            "name": name,
            "website": website,
            "industry": "Developer Tools",
            "brand_type": brand_type,
            "business_description": f"{name} helps teams ship reliable software faster.",
            "product_description": "CLI and workflow automation tools.",
            "target_audience": ["Solo Founders", "Engineering Leads"],
            "problems": "Slow release cycles\nUnclear audience feedback",
            "questions": "How do small teams prioritize what to build?",
            "pillars": [{"name": "Developer Workflows", "description": "Practical engineering lessons"}],
            "tones": ["educational", "conversational"],
            "writing_style": "Direct, practical, zero fluff.",
            "topics": ["developer workflows", "release automation"],
            "goals": ["education"],
            "platforms": ["linkedin", "x"],
        },
    )
    assert res.status_code == 200, res.text
    return res.json()


def test_brand_without_website_edit_and_multi_workspace(client):
    headers_a, _ = _auth_headers(client, "creator@example.com", "Creator")
    brand = _create_brand(client, headers_a, name="Indie Creator", website="", brand_type="creator")
    assert brand["website"] == ""
    assert brand["brand_type"] == "creator"
    assert brand["writing_style"] == "Direct, practical, zero fluff."

    # Edit brand
    edited = client.put(
        f"/api/v1/brands/{brand['id']}",
        headers=headers_a,
        json={
            "name": "Indie Creator Studio",
            "website": "https://indiecreator.example.com",
            "industry": "Creator Economy",
            "brand_type": "agency",
            "business_description": "Boutique studio helping founders grow technical audiences.",
            "product_description": "Editorial strategy and content operations.",
            "target_audience": ["Technical Founders"],
            "pillars": [{"name": "Audience Research", "description": "Evidence-backed content"}],
            "tones": ["educational"],
            "goals": ["authority"],
            "platforms": ["linkedin"],
        },
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["name"] == "Indie Creator Studio"
    assert edited.json()["brand_type"] == "agency"

    # Create a second workspace independently
    ws2 = client.post("/api/v1/workspaces", headers=headers_a, json={"name": "Client Brand WS"})
    assert ws2.status_code == 200, ws2.text
    ws2_headers = {**headers_a, "X-Workspace-Id": ws2.json()["id"]}
    brand2 = _create_brand(client, ws2_headers, name="Client Two", brand_type="startup")
    assert brand2["workspace_id"] == ws2.json()["id"]


def test_first_party_upload_missing_conversation_and_isolation(client):
    headers_a, _ = _auth_headers(client, "alpha@example.com", "Alpha")
    headers_b, _ = _auth_headers(client, "beta@example.com", "Beta")
    brand_a = _create_brand(client, headers_a, name="Alpha Brand")
    brand_b = _create_brand(client, headers_b, name="Beta Brand")

    # Upload private CSV feedback for Alpha
    csv_bytes = b"question,channel\nWhy do release notes take so long to write?,support\nHow do teams automate changelogs?,discord\n"
    up = client.post(
        "/api/v1/sources/upload",
        headers={"Authorization": headers_a["Authorization"], "X-Workspace-Id": headers_a["X-Workspace-Id"]},
        data={"brand_id": brand_a["id"], "title": "Support Questions CSV", "source_kind": "csv_feedback"},
        files={"file": ("questions.csv", csv_bytes, "text/csv")},
    )
    assert up.status_code == 200, up.text
    fp_id = up.json()["source"]["id"]
    assert up.json()["source"]["entry_count"] == 2

    # Isolation: Beta cannot see or delete Alpha's first-party source
    beta_sources = client.get(f"/api/v1/sources?brand_id={brand_b['id']}", headers=headers_b).json()
    assert beta_sources["first_party_sources"] == []
    del_attempt = client.delete(f"/api/v1/sources/first-party/{fp_id}", headers=headers_b)
    assert del_attempt.status_code == 404

    # Run research WITHOUT existing brand content -> coverage_status should be insufficient_evidence
    def collect(_ctx, _queries, _window):
        return [
            SourceItem(
                source_key="s1",
                title="Why release notes take too long to write for small teams",
                url="https://example.com/release-notes",
                domain="example.com",
                published_at=datetime.now(timezone.utc),
                excerpt="Engineering teams struggle to turn release notes into clear updates for users.",
                source_type="web",
                date_precision="minute",
            )
        ], []

    runtime.collector_override = collect
    run1 = client.post("/api/v1/research/runs", headers=headers_a, json={"brand_id": brand_a["id"]}).json()
    detail1 = client.get(f"/api/v1/research/runs/{run1['id']}", headers=headers_a).json()
    assert detail1["run"]["status"] == "completed"
    assert len(detail1["signals"]) >= 1
    assert len(detail1["themes"]) >= 1
    assert detail1["opportunities"][0]["coverage_status"] == "insufficient_evidence"

    # Add existing brand content covering release notes, then run again
    bc = client.post(
        "/api/v1/sources/brand-content",
        headers=headers_a,
        json={
            "brand_id": brand_a["id"],
            "title": "How we automate release notes",
            "url": "https://alpha.example.com/blog/release-notes",
            "platform": "website",
            "content_text": "Our guide to writing release notes faster for engineering teams and users.",
            "topics": ["release notes", "developer workflows"],
        },
    )
    assert bc.status_code == 200, bc.text

    run2 = client.post("/api/v1/research/runs", headers=headers_a, json={"brand_id": brand_a["id"]}).json()
    detail2 = client.get(f"/api/v1/research/runs/{run2['id']}", headers=headers_a).json()
    assert detail2["opportunities"][0]["coverage_status"] in {"covered", "partially_covered"}
    assert len(detail2["opportunities"][0]["matched_brand_content"]) >= 1


def test_content_studio_rich_text_ai_edit_and_buffer_demo(client):
    headers, _ = _auth_headers(client, "demo@example.com", "Demo User")

    # Buffer Demo Workspace creation is idempotent and uses real Buffer URLs
    demo1 = client.post("/api/v1/workspaces/demo-buffer", headers=headers)
    assert demo1.status_code == 200, demo1.text
    demo_ws_id = demo1.json()["id"]
    demo2 = client.post("/api/v1/workspaces/demo-buffer", headers=headers)
    assert demo2.status_code == 200
    assert demo2.json()["id"] == demo_ws_id

    demo_headers = {**headers, "X-Workspace-Id": demo_ws_id}
    brands = client.get("/api/v1/brands", headers=demo_headers).json()["brands"]
    assert len(brands) == 1
    assert brands[0]["is_demo"] is True

    opps = client.get(f"/api/v1/opportunities?brand_id={brands[0]['id']}", headers=demo_headers).json()["opportunities"]
    assert len(opps) >= 1
    assert all(s["url"].startswith("https://") for s in opps[0]["sources"])

    # Content Studio rich-text edit, AI proposal without overwrite, duplicate, and Buffer guard
    ideas = client.get(f"/api/v1/ideas?brand_id={brands[0]['id']}", headers=demo_headers).json()["ideas"]
    assert len(ideas) >= 1
    idea_id = ideas[0]["id"]

    patched = client.patch(
        f"/api/v1/ideas/{idea_id}",
        headers=demo_headers,
        json={
            "body": "Edited rich draft with link.",
            "rich_content": {"html": '<p>Edited <strong>rich</strong> draft with <a href="https://buffer.com/resources/">link</a>.</p>'},
        },
    )
    assert patched.status_code == 200
    assert '<a href="https://buffer.com/resources/">' in patched.json()["rich_content"]["html"]

    ai_rev = client.post(
        f"/api/v1/ideas/{idea_id}/ai-edit",
        headers=demo_headers,
        json={"action": "shorten", "text": "First sentence here. Second sentence here."},
    )
    assert ai_rev.status_code == 200
    assert "proposed_text" in ai_rev.json()
    # Original draft was NOT silently overwritten
    still_there = client.get(f"/api/v1/ideas/{idea_id}", headers=demo_headers).json()
    assert still_there["body"] == "Edited rich draft with link."

    dup = client.post(f"/api/v1/ideas/{idea_id}/duplicate", headers=demo_headers)
    assert dup.status_code == 200
    assert "(Copy)" in dup.json()["title"]
    assert dup.json()["status"] == "draft"

    # Unapproved draft cannot be sent to Buffer
    send_unapproved = client.post(
        f"/api/v1/buffer/ideas/{idea_id}/send",
        headers=demo_headers,
        json={"action": "draft"},
    )
    assert send_unapproved.status_code in (400, 409)
