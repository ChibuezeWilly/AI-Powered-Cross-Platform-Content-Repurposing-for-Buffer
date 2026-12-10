"""Seed a clearly labeled Buffer Demo Workspace using the exact same brand/research/opportunity models."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.models import (
    AudienceProfile,
    AudienceSignal,
    BrandContentItem,
    BrandProfile,
    BrandVoice,
    ContentIdea,
    ContentOpportunity,
    ContentPillar,
    ConversationTheme,
    Membership,
    OpportunitySource,
    ResearchPreferences,
    ResearchRun,
    ResearchSource,
    Workspace,
    utcnow,
)


def ensure_buffer_demo_workspace(db: Session, user_id: str) -> Workspace:
    existing_memberships = db.query(Membership).filter(Membership.user_id == user_id).all()
    for m in existing_memberships:
        demo_brand = (
            db.query(BrandProfile)
            .filter(BrandProfile.workspace_id == m.workspace_id, BrandProfile.is_demo.is_(True))
            .first()
        )
        if demo_brand is not None:
            ws = db.get(Workspace, m.workspace_id)
            if ws is not None:
                return ws

    ws = Workspace(name="Buffer (Demo Workspace)", owner_id=user_id)
    db.add(ws)
    db.flush()

    brand = BrandProfile(
        workspace_id=ws.id,
        name="Buffer (Demo)",
        website="https://buffer.com/",
        industry="Social media management and publishing software",
        brand_type="established_company",
        is_demo=True,
        business_description=(
            "Buffer helps creators, independent businesses, marketers, agencies, and teams build their brands "
            "and grow their audiences through social media publishing, planning, engagement, and analytics."
        ),
        product_description=(
            "Social media management workspace for scheduling posts, managing drafts and ideas, analyzing "
            "performance, and replying to audience engagement across channels."
        ),
        onboarding_completed=True,
    )
    db.add(brand)
    db.flush()

    db.add(
        Membership(
            workspace_id=ws.id,
            user_id=user_id,
            role="owner",
            active_brand_id=brand.id,
        )
    )
    db.add(
        AudienceProfile(
            brand_id=brand.id,
            target_audience="Creators\nIndependent businesses\nMarketers\nAgencies and small teams",
            characteristics="Time-constrained teams balancing consistency, quality, and measurable audience growth.",
            problems=(
                "Turning consistent posting into meaningful engagement and replies\n"
                "Knowing what topics resonate before spending hours drafting\n"
                "Adapting one core insight cleanly across LinkedIn, X, Threads, and Bluesky"
            ),
            questions=(
                "Why isn't consistent posting alone growing my audience?\n"
                "How do small teams find topics worth talking about each week?\n"
                "How should we adapt posts across platforms without sounding repetitive?"
            ),
            geographic_market="Global",
        )
    )
    db.add(
        BrandVoice(
            brand_id=brand.id,
            tones=["educational", "conversational", "friendly"],
            writing_style="Clear, encouraging, practical, and transparent with concrete examples.",
            words_to_use=["creators", "consistency", "audience", "experiment", "workflow"],
            words_to_avoid=["hack", "viral trick", "synergy"],
            example_posts=[
                "Consistency helps you show up, but listening to what your audience actually asks is what turns posts into conversations."
            ],
        )
    )
    db.add(
        ResearchPreferences(
            brand_id=brand.id,
            topics=[
                "Social media strategy",
                "Creator growth",
                "Content planning",
                "Audience engagement",
                "Analytics",
                "Small business marketing",
            ],
            topics_to_avoid=["engagement pods", "spam automation"],
            goals=["education", "engagement", "awareness"],
            platforms=["linkedin", "x", "threads", "bluesky"],
            time_window_hours=168,
            rss_feeds=["https://buffer.com/resources/rss/"],
            enable_hacker_news=True,
            timezone="UTC",
        )
    )

    pillars = [
        ("Creator Growth", "Practical lessons for independent creators building sustainable audiences."),
        ("Content Planning & Strategy", "Frameworks for deciding what to publish and why."),
        ("Audience Engagement & Analytics", "Understanding what sparks replies, saves, and meaningful growth."),
    ]
    pillar_rows: list[ContentPillar] = []
    for idx, (pname, pdesc) in enumerate(pillars):
        p = ContentPillar(brand_id=brand.id, name=pname, description=pdesc, position=idx)
        db.add(p)
        pillar_rows.append(p)
    db.flush()

    # Existing public Buffer content items (clearly marked is_demo=True)
    brand_items_data = [
        (
            "Buffer for Creators",
            "https://buffer.com/made-for/creators",
            "website_page",
            "website",
            "Tools for creators to plan content, schedule posts consistently, and grow an audience.",
            ["creator growth", "consistency"],
        ),
        (
            "Buffer for Small Businesses",
            "https://buffer.com/made-for/small-business",
            "website_page",
            "website",
            "Helping small businesses save time with simple scheduling, planning, and analytics.",
            ["small business", "content planning"],
        ),
        (
            "Buffer Resources & Blog",
            "https://buffer.com/resources/",
            "blog_post",
            "website",
            "Guides on social media strategy, creator workflows, and platform benchmarks.",
            ["social media strategy", "analytics"],
        ),
        (
            "Talking to Users at Buffer",
            "https://buffer.com/resources/talking-to-users",
            "blog_post",
            "website",
            "How listening directly to customer questions shapes product and content decisions.",
            ["audience feedback", "customer research"],
        ),
        (
            "Buffer Social Media Benchmarks",
            "https://buffer.com/social-media-benchmarks",
            "blog_post",
            "website",
            "Public benchmark data on posting cadence, engagement, and platform trends.",
            ["analytics", "benchmarks"],
        ),
    ]
    matched_items_summary = []
    for title, url, kind, plat, excerpt, topics in brand_items_data:
        item = BrandContentItem(
            workspace_id=ws.id,
            brand_id=brand.id,
            title=title,
            url=url,
            source_kind=kind,
            platform=plat,
            excerpt=excerpt,
            content_text=excerpt,
            topics=topics,
            is_demo=True,
        )
        db.add(item)
        db.flush()
        if url in {"https://buffer.com/made-for/creators", "https://buffer.com/resources/talking-to-users"}:
            matched_items_summary.append(
                {
                    "id": item.id,
                    "title": item.title,
                    "url": item.url,
                    "platform": item.platform,
                    "source_kind": item.source_kind,
                    "excerpt": item.excerpt,
                }
            )

    # Seed one completed demo research run with traceable public Buffer/community sources
    run = ResearchRun(
        workspace_id=ws.id,
        brand_id=brand.id,
        status="completed",
        stage="completed",
        progress=100,
        stages_completed=["planning", "collection", "analysis", "strategy", "synthesis"],
        config={"focus_topics": ["Creator growth", "Consistent posting vs engagement"], "demo": True},
        limitations=[
            "Seeded demo research run using publicly accessible Buffer pages (marked sample data). Run live research to collect fresh external discussions."
        ],
        execution="inline",
        started_at=utcnow(),
        finished_at=utcnow(),
    )
    db.add(run)
    db.flush()

    demo_sources_data = [
        (
            "Buffer Social Media Benchmarks",
            "https://buffer.com/social-media-benchmarks",
            "buffer.com",
            "Public benchmark observations on how posting consistency interacts with audience engagement across platforms.",
            "web",
        ),
        (
            "Talking to Users — Buffer Resources",
            "https://buffer.com/resources/talking-to-users",
            "buffer.com",
            "Why direct audience conversations reveal recurring questions that metrics alone miss.",
            "web",
        ),
        (
            "Buffer Product Updates & Community Requests",
            "https://buffer.com/resources/bufferupdates",
            "buffer.com",
            "Recent updates shaped by creators and small teams asking for clearer ideation and cross-platform workflows.",
            "web",
        ),
        (
            "Buffer Community Suggestions Board",
            "https://suggestions.buffer.com/",
            "suggestions.buffer.com",
            "Public user suggestions and workflow requests from creators and small businesses.",
            "community",
        ),
    ]
    src_rows: list[ResearchSource] = []
    for title, url, domain, excerpt, stype in demo_sources_data:
        src = ResearchSource(
            run_id=run.id,
            workspace_id=ws.id,
            brand_id=brand.id,
            title=title,
            url=url,
            normalized_url=url,
            domain=domain,
            excerpt=excerpt,
            source_type=stype,
            date_precision="unknown",
            is_sample=True,
            fetch_status="seeded_demo",
        )
        db.add(src)
        src_rows.append(src)
    db.flush()

    sig_rows: list[AudienceSignal] = []
    for s_type, summary, src in [
        ("question", "Why consistent posting alone isn't enough when topics don't match audience questions", src_rows[0]),
        ("interest", "Using real audience feedback to decide what to publish next", src_rows[1]),
        ("development", "Creators asking for simpler cross-platform ideation and repurposing workflows", src_rows[2]),
        ("problem", "Teams wanting a clearer bridge from community requests to publishable drafts", src_rows[3]),
    ]:
        sig = AudienceSignal(
            run_id=run.id,
            workspace_id=ws.id,
            brand_id=brand.id,
            signal_type=s_type,
            summary=summary,
            source_id=src.id,
            source_title=src.title,
            source_url=src.url,
            source_excerpt=src.excerpt,
            source_type=src.source_type,
        )
        db.add(sig)
        sig_rows.append(sig)
    db.flush()

    theme = ConversationTheme(
        run_id=run.id,
        workspace_id=ws.id,
        brand_id=brand.id,
        title="Connecting external audience conversations with consistent publishing",
        problem_statement=(
            "Creators and small businesses know consistency matters, but often struggle to identify which "
            "external audience questions to address next."
        ),
        why_it_matters=(
            "Demonstrates how external audience signals can complement Buffer's scheduling, ideas, and analytics workflow."
        ),
        audience_segment="Creators and independent businesses",
        recurrence="recurring",
        signal_count=len(sig_rows),
        independent_source_count=len(src_rows),
        coverage_status="partially_covered",
        coverage_explanation=(
            "Existing Buffer resources cover consistency and talking to users, but there is room for a step-by-step "
            "playbook connecting external audience signals to weekly post creation."
        ),
        matched_brand_content=matched_items_summary,
        signal_ids=[s.id for s in sig_rows],
        source_ids=[s.id for s in src_rows],
    )
    db.add(theme)
    db.flush()

    opp = ContentOpportunity(
        run_id=run.id,
        workspace_id=ws.id,
        brand_id=brand.id,
        pillar_id=pillar_rows[1].id,
        theme_id=theme.id,
        topic="Help small businesses connect external audience conversations with consistent publishing",
        explanation=(
            "Supporting evidence from public Buffer resources and community suggestions highlights the gap between "
            "showing up consistently and choosing topics grounded in real audience questions."
        ),
        why_it_matters=(
            "Complements Buffer's publishing and creator tools by showing a repeatable way to turn audience signals "
            "into focused, evidence-backed posts."
        ),
        audience_reason="Creators and small teams frequently ask what to post next—not just when to post.",
        angles=[
            "Show a 3-step weekly loop: collect real audience questions, check what you already published, and draft one focused post.",
            "Contrast 'posting on schedule' with 'answering a verified audience question'.",
        ],
        platforms=["linkedin", "x", "threads"],
        suggested_format="linkedin_post",
        scores={
            "overall": 0.84,
            "composite": 0.84,
            "method": "demo_seeded_transparent_rubric",
            "components": {
                "brand_relevance": {"value": 0.9, "reason": "Aligns directly with Content Planning & Strategy pillar."},
                "audience_relevance": {"value": 0.85, "reason": "Addresses recurring creator & SMB question."},
                "evidence_strength": {"value": 0.8, "reason": "Supported by 4 public Buffer pages (seeded demo)."},
            },
        },
        score_explanation="Brand relevance 90 · Audience relevance 85 · Evidence strength 80 (seeded demo sources).",
        evidence=[
            {
                "kind": "excerpt",
                "source_id": s.id,
                "title": s.title,
                "text": s.excerpt,
                "url": s.url,
                "source_type": s.source_type,
            }
            for s in src_rows
        ],
        status="discovered",
        coverage_status="partially_covered",
        coverage_explanation=theme.coverage_explanation,
        missing_angle="A practical weekly workflow connecting external audience signals with existing published content.",
        confidence="moderate",
        limitations=["Seeded demo data using public Buffer URLs (is_sample=true). Run live research for fresh web signals."],
        matched_brand_content=matched_items_summary,
    )
    db.add(opp)
    db.flush()
    for s in src_rows:
        db.add(OpportunitySource(opportunity_id=opp.id, source_id=s.id))

    demo_body = (
        "Showing up consistently matters—but consistency works best when every post answers a real question your audience is already asking.\n\n"
        "Before drafting next week's posts, try a quick 15-minute check:\n"
        "1. Gather 3–5 recurring questions from customer replies, community threads, or support notes.\n"
        "2. Check what you have already published so you don't repeat the same surface-level advice.\n"
        "3. Pick the clearest missing angle and draft one focused post grounded in those real examples.\n\n"
        "What question is your audience asking most often right now?"
    )
    idea = ContentIdea(
        workspace_id=ws.id,
        brand_id=brand.id,
        opportunity_id=opp.id,
        pillar_id=pillar_rows[1].id,
        status="draft",
        title="Turn real audience questions into your next weekly post",
        core_message="Pair consistent scheduling with evidence from real audience conversations.",
        target_audience="Creators and independent businesses",
        audience_problem="Consistent posting without clear topic signal from the audience.",
        angle="Practical 3-step weekly workflow",
        hook="Showing up consistently matters—but consistency works best when every post answers a real question.",
        talking_points=[
            "Collect 3–5 recurring questions from replies or community threads",
            "Check existing published content before drafting",
            "Turn the clearest missing angle into a focused post",
        ],
        cta="What question is your audience asking most often right now?",
        hashtags=["CreatorGrowth", "ContentStrategy"],
        platform="linkedin",
        format="linkedin_post",
        body=demo_body,
        rich_content={
            "html": "".join(f"<p>{p}</p>" for p in demo_body.split("\n\n")),
        },
        brief={
            "opportunity_title": opp.topic,
            "target_audience": "Creators and independent businesses",
            "audience_problem": "Turning consistent posting into meaningful engagement",
            "main_message": "Pair consistent scheduling with evidence from real audience conversations.",
            "recommended_angle": "Practical 3-step weekly workflow",
            "suggested_format": "linkedin_post",
            "suggested_platform": "linkedin",
            "cta": "What question is your audience asking most often right now?",
        },
        source_ids=[s.id for s in src_rows],
        generation_meta={"demo": True},
    )
    db.add(idea)
    db.commit()
    return ws
