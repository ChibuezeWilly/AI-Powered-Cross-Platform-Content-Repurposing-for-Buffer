from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

Goal = Literal["awareness", "engagement", "education", "lead_generation", "authority", "sales"]
Platform = Literal[
    "linkedin",
    "x",
    "instagram",
    "facebook",
    "threads",
    "tiktok",
    "youtube",
    "bluesky",
    "mastodon",
    "pinterest",
]
Tone = Literal[
    "professional",
    "conversational",
    "educational",
    "entertaining",
    "technical",
    "authoritative",
    "friendly",
    "bold",
]
IdeaStatus = Literal["discovered", "draft", "needs_review", "approved", "sent_to_buffer", "archived"]
ContentFormat = Literal[
    "linkedin_post",
    "x_post",
    "x_thread",
    "instagram_caption",
    "facebook_post",
    "educational",
    "opinion",
    "founder_story",
    "how_to",
    "industry_commentary",
]


class RegisterIn(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    name: str = Field(min_length=1, max_length=200)
    password: str = Field(min_length=8, max_length=200)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        email = value.strip().lower()
        if "@" not in email or email.startswith("@") or email.endswith("@"):
            raise ValueError("Enter a valid email address")
        return email


class LoginIn(BaseModel):
    email: str
    password: str

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.strip().lower()


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserOut(BaseModel):
    id: str
    email: str
    name: str


class WorkspaceCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)


class MemberCreate(BaseModel):
    email: str
    role: Literal["member", "owner"] = "member"


class PillarIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    description: str = ""


class CadenceSlot(BaseModel):
    platform: Platform
    weekday: int = Field(ge=0, le=6)
    hour: int = Field(ge=0, le=23)
    minute: int = Field(default=0, ge=0, le=59)


class BrandWrite(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    website: str = ""
    industry: str = Field(min_length=2, max_length=200)
    business_description: str = Field(min_length=10)
    product_description: str = Field(min_length=10)
    target_audience: str = Field(min_length=2)
    characteristics: str = ""
    problems: str = ""
    questions: str = ""
    geographic_market: str = ""
    topics: list[str] = Field(default_factory=list)
    pillars: list[PillarIn] = Field(min_length=1)
    topics_to_avoid: list[str] = Field(default_factory=list)
    goals: list[Goal] = Field(min_length=1)
    platforms: list[Platform] = Field(min_length=1)
    tones: list[Tone] = Field(min_length=1)
    words_to_use: list[str] = Field(default_factory=list)
    words_to_avoid: list[str] = Field(default_factory=list)
    example_posts: list[str] = Field(default_factory=list)
    time_window_hours: int = Field(default=72, ge=1, le=720)
    rss_feeds: list[str] = Field(default_factory=list)
    enable_hacker_news: bool = True
    enable_reddit: bool = False
    timezone: str = "UTC"
    cadence: list[CadenceSlot] = Field(default_factory=list)

    @field_validator("website")
    @classmethod
    def website_ok(cls, value: str) -> str:
        text = value.strip()
        if text and not text.startswith(("http://", "https://")):
            raise ValueError("Website must start with http:// or https://")
        return text

    @field_validator("rss_feeds")
    @classmethod
    def feeds_ok(cls, value: list[str]) -> list[str]:
        cleaned = []
        for item in value:
            feed = item.strip()
            if not feed:
                continue
            if not feed.startswith(("http://", "https://")):
                raise ValueError("RSS feeds must be http(s) URLs")
            cleaned.append(feed)
        return cleaned[:20]

    @field_validator("example_posts")
    @classmethod
    def posts_ok(cls, value: list[str]) -> list[str]:
        return [item.strip() for item in value if item.strip()][:8]


class ResearchStart(BaseModel):
    brand_id: str
    time_window_hours: int | None = Field(default=None, ge=1, le=720)
    focus_topics: list[str] = Field(default_factory=list)


class BriefSpec(BaseModel):
    format: ContentFormat
    platform: Platform | None = None


class GenerateIn(BaseModel):
    opportunity_id: str
    briefs: list[BriefSpec] | None = None


class IdeaPatch(BaseModel):
    title: str | None = None
    core_message: str | None = None
    target_audience: str | None = None
    audience_problem: str | None = None
    angle: str | None = None
    hook: str | None = None
    talking_points: list[str] | None = None
    cta: str | None = None
    hashtags: list[str] | None = None
    platform: Platform | None = None
    format: ContentFormat | None = None
    body: str | None = None
    notes: str | None = None
    status: IdeaStatus | None = None
    pillar_id: str | None = None


class RegenerateIn(BaseModel):
    section: Literal["title", "hook", "talking_points", "cta", "hashtags", "body", "core_message"]


class ApiKeyIn(BaseModel):
    api_key: str = Field(min_length=8, max_length=2000)


class ChannelAssign(BaseModel):
    brand_id: str | None = None


class BufferSend(BaseModel):
    organization_id: str | None = None
    channel_id: str | None = None
    action: Literal["idea", "draft", "schedule"] = "idea"
    confirm_schedule: bool = False
    due_at: datetime | None = None


class ActiveBrand(BaseModel):
    brand_id: str


class DecisionIn(BaseModel):
    decision: Literal["approved", "needs_review", "archived"]
    note: str = ""


RepurposePlatform = Literal["linkedin", "x", "threads", "bluesky"]


class VoiceProfileRebuildIn(BaseModel):
    samples: list[str] = Field(default_factory=list)
    use_buffer_history: bool = True


class VoiceProfilePatch(BaseModel):
    profile_description: str | None = None
    tone_characteristics: dict | None = None
    writing_patterns: dict | None = None
    vocabulary_preferences: dict | None = None
    sample_references: list[str] | None = None


class RepurposeSessionCreate(BaseModel):
    source_type: Literal["buffer", "manual"] = "buffer"
    source_buffer_post_id: str | None = None
    source_channel_id: str | None = None
    source_platform: str = ""
    source_channel_name: str = ""
    source_published_at: datetime | None = None
    original_content: str = Field(min_length=5, max_length=20000)
    source_media: list[dict] = Field(default_factory=list)
    source_engagement: dict | None = None
    selected_platforms: list[RepurposePlatform] = Field(min_length=1)


class RepurposePlatformsIn(BaseModel):
    selected_platforms: list[RepurposePlatform] = Field(min_length=1)


class VariantEditIn(BaseModel):
    content: str = Field(min_length=1, max_length=20000)
    thread_posts: list[str] | None = None
    channel_id: str | None = None


class VariantRegenerateIn(BaseModel):
    tone_override: str | None = None
    approach: str | None = None


class VariantApproveIn(BaseModel):
    approved: bool = True


class RepurposeSubmitIn(BaseModel):
    variant_ids: list[str] | None = None
    action: Literal["draft", "schedule"] = "schedule"
    confirm_schedule: bool = True
    due_at: datetime | None = None
    channel_overrides: dict[str, str] = Field(default_factory=dict)
