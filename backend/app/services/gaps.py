"""Recommend ideas for posting days that have no scheduled Buffer post.

Buffer does not expose the user's posting-schedule slots as editable resources.
Content Radar compares scheduled posts the API returns with the cadence saved on
the brand, then sends a draft only after the user approves it.
"""

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.models import BufferChannel, BufferOrganization, ContentIdea, ContentOpportunity, GapRecommendation, ResearchPreferences
from app.services.buffer_sync import scheduled_posts

SERVICE_PLATFORM = {
    "twitter": "x",
    "x": "x",
    "linkedin": "linkedin",
    "instagram": "instagram",
    "facebook": "facebook",
    "threads": "threads",
    "tiktok": "tiktok",
    "youtube": "youtube",
    "bluesky": "bluesky",
    "mastodon": "mastodon",
    "pinterest": "pinterest",
    "googlebusiness": "googlebusiness",
}


def find_gaps(db: Session, workspace_id: str, brand_id: str) -> dict:
    prefs = db.query(ResearchPreferences).filter(ResearchPreferences.brand_id == brand_id).one_or_none()
    cadence = list(prefs.cadence or []) if prefs else []
    if not cadence:
        return {
            "recommendations": [],
            "note": "Add a posting cadence in brand settings. Buffer's API can list scheduled posts, but it does not expose empty queue slots as editable records, so Content Radar uses the cadence you define here.",
            "posts_without_time": 0,
        }
    zone_name = prefs.timezone if prefs and prefs.timezone else "UTC"
    try:
        zone = ZoneInfo(zone_name)
    except Exception:
        zone = ZoneInfo("UTC")
        zone_name = "UTC"
    channels = db.query(BufferChannel).filter(BufferChannel.workspace_id == workspace_id, BufferChannel.brand_id == brand_id).all()
    if not channels:
        channels = db.query(BufferChannel).filter(BufferChannel.workspace_id == workspace_id).all()
    orgs = db.query(BufferOrganization).filter(BufferOrganization.workspace_id == workspace_id).all()
    posts: list[dict] = []
    undated = 0
    for org in orgs:
        for post in scheduled_posts(db, workspace_id, org.buffer_id):
            if not post.get("dueAt"):
                undated += 1
                continue
            posts.append(post)
    now = datetime.now(zone)
    created: list[GapRecommendation] = []
    for day_offset in range(0, 7):
        day = (now + timedelta(days=day_offset)).date()
        for slot in cadence:
            if int(slot.get("weekday")) != day.weekday():
                continue
            slot_local = datetime(day.year, day.month, day.day, int(slot.get("hour") or 9), int(slot.get("minute") or 0), tzinfo=zone)
            if slot_local <= now:
                continue
            platform = slot.get("platform")
            matching = [channel for channel in channels if SERVICE_PLATFORM.get(channel.service, channel.service) == platform]
            targets = matching or []
            if not targets:
                continue
            for channel in targets:
                covered = False
                for post in posts:
                    if post.get("channelId") != channel.buffer_id:
                        continue
                    due = _parse_due(post.get("dueAt"))
                    if due and due.astimezone(zone).date() == day:
                        covered = True
                        break
                if covered:
                    continue
                slot_key = f"{channel.buffer_id}:{slot_local.isoformat()}"
                existing = (
                    db.query(GapRecommendation)
                    .filter(GapRecommendation.workspace_id == workspace_id, GapRecommendation.slot_key == slot_key)
                    .one_or_none()
                )
                if existing:
                    created.append(existing)
                    continue
                idea, opportunity, reason = _recommend(db, brand_id, platform, channel.display_name or channel.name)
                row = GapRecommendation(
                    workspace_id=workspace_id,
                    brand_id=brand_id,
                    channel_id=channel.id,
                    idea_id=idea.id if idea else None,
                    opportunity_id=opportunity.id if opportunity else None,
                    slot_key=slot_key,
                    slot_at=slot_local.astimezone(timezone.utc),
                    platform=platform,
                    reason=reason,
                    status="suggested",
                )
                db.add(row)
                created.append(row)
    db.commit()
    return {"recommendations": created, "note": None, "posts_without_time": undated, "timezone": zone_name}


def _recommend(db: Session, brand_id: str, platform: str, channel_name: str):
    idea = (
        db.query(ContentIdea)
        .filter(
            ContentIdea.brand_id == brand_id,
            ContentIdea.platform == platform,
            ContentIdea.status.in_(["approved", "draft", "needs_review"]),
        )
        .order_by(ContentIdea.updated_at.desc())
        .first()
    )
    opportunity = (
        db.query(ContentOpportunity)
        .filter(ContentOpportunity.brand_id == brand_id, ContentOpportunity.status == "discovered")
        .order_by(ContentOpportunity.research_date.desc())
        .first()
    )
    if idea:
        reason = (
            f"Inference: {channel_name} has no scheduled post on this day in the posts Buffer returned. "
            f"'{idea.title}' is already a {platform} draft and matches the saved cadence. This is not a claim about engagement."
        )
        return idea, None, reason
    if opportunity:
        reason = (
            f"No {platform} draft is waiting, and {channel_name} has no scheduled post on this day. "
            f"The latest researched topic is '{opportunity.topic}'. Generating or approving a draft is still required before anything is sent."
        )
        return None, opportunity, reason
    return None, None, f"No scheduled {platform} post was returned for this day, and there is no saved draft to recommend."


def _parse_due(value) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        stamp = value / 1000 if value > 10_000_000_000 else value
        return datetime.fromtimestamp(stamp, tz=timezone.utc)
    text = str(value).replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed
