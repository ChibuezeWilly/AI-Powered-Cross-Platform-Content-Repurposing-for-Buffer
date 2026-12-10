from datetime import datetime
from typing import Literal
import unicodedata

from pydantic import BaseModel, Field, field_validator, model_validator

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
    "blog_outline",
    "blog_article",
    "video_script",
    "newsletter",
    "educational",
    "opinion",
    "founder_story",
    "how_to",
    "industry_commentary",
]
BrandType = Literal["creator", "startup", "business", "agency", "established_company", "other"]


def clean_brand_text(value: str) -> str:
    if not isinstance(value, str):
        return value
    normalized = unicodedata.normalize("NFKC", value)
    normalized = normalized.replace("\u00a0", " ").replace("\u200b", "").replace("\ufeff", "")
    lines = [" ".join(line.split()) for line in normalized.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    compact: list[str] = []
    for line in lines:
        if line or (compact and compact[-1]):
            compact.append(line)
    return "\n".join(compact)


def normalize_brand_list(value: list[str] | str, *, split_commas: bool) -> list[str]:
    if isinstance(value, str):
        values = value.splitlines() if not split_commas else [value]
    elif isinstance(value, list):
        values = value
    else:
        return []
    entries: list[str] = []
    for item in values:
        if not isinstance(item, str):
            continue
        parts = item.replace("\r\n", "\n").replace("\r", "\n").split(",") if split_commas else item.splitlines()
        for part in parts:
            cleaned = clean_brand_text(part)
            if cleaned and cleaned.casefold() not in {entry.casefold() for entry in entries}:
                entries.append(cleaned)
    return entries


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

    @field_validator("name", "description", mode="before")
    @classmethod
    def clean_pillar_text(cls, value: str) -> str:
        return clean_brand_text(value)


class CadenceSlot(BaseModel):
    platform: Platform
    weekday: int = Field(ge=0, le=6)
    hour: int = Field(ge=0, le=23)
    minute: int = Field(default=0, ge=0, le=59)


class BrandWrite(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    website: str = ""
    industry: str = Field(min_length=2, max_length=200)
    brand_type: BrandType = "business"
    business_description: str = Field(min_length=10)
    product_description: str = Field(min_length=10)
    target_audience: list[str] = Field(min_length=1)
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
    writing_style: str = ""
    words_to_use: list[str] = Field(default_factory=list)
    words_to_avoid: list[str] = Field(default_factory=list)
    example_posts: list[str] = Field(default_factory=list)
    time_window_hours: int = Field(default=72, ge=1, le=720)
    rss_feeds: list[str] = Field(default_factory=list)
    enable_hacker_news: bool = True
    timezone: str = "UTC"
    cadence: list[CadenceSlot] = Field(default_factory=list)

    @field_validator(
        "name",
        "website",
        "industry",
        "business_description",
        "product_description",
        "characteristics",
        "problems",
        "questions",
        "geographic_market",
        "timezone",
        mode="before",
    )
    @classmethod
    def clean_brand_fields(cls, value: str) -> str:
        return clean_brand_text(value)

    @field_validator("target_audience", mode="before")
    @classmethod
    def normalize_audiences(cls, value: str | list[str]) -> list[str]:
        return normalize_brand_list(value, split_commas=True)

    @field_validator("topics", "topics_to_avoid", "words_to_use", "words_to_avoid", "example_posts", mode="before")
    @classmethod
    def normalize_brand_lists(cls, value: list[str] | str) -> list[str]:
        return normalize_brand_list(value, split_commas=True)

    @field_validator("platforms", "tones", "goals", mode="before")
    @classmethod
    def normalize_choices(cls, value: list[str] | str) -> list[str]:
        return [item.lower() for item in normalize_brand_list(value, split_commas=True)]

    @field_validator("rss_feeds", mode="before")
    @classmethod
    def normalize_feed_whitespace(cls, value: list[str] | str) -> list[str]:
        return normalize_brand_list(value, split_commas=False)

    @field_validator("website")
    @classmethod
    def website_ok(cls, value: str) -> str:
        text = clean_brand_text(value)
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


class BrandProfileImport(BaseModel):
    profile_text: str = Field(default="", max_length=30000)
    website_url: str = Field(default="", max_length=2048)
    context: str = Field(default="", max_length=5000)

    @field_validator("profile_text", "website_url", "context", mode="before")
    @classmethod
    def clean_import_text(cls, value: str) -> str:
        return clean_brand_text(value)

    @field_validator("website_url")
    @classmethod
    def validate_import_url(cls, value: str) -> str:
        if value and not value.startswith(("https://", "http://")):
            raise ValueError("Website URL must start with http:// or https://")
        return value

    @model_validator(mode="after")
    def require_import_source(self):
        if not self.profile_text and not self.website_url:
            raise ValueError("Paste a profile or provide a website URL")
        return self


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
    rich_content: dict | None = None
    brief: dict | None = None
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
    selected_platforms: list[str] = Field(min_length=1)


class RepurposePlatformsIn(BaseModel):
    selected_platforms: list[str] = Field(min_length=1)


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
