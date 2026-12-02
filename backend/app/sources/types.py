from datetime import datetime

from pydantic import BaseModel, Field


class SourceItem(BaseModel):
    source_key: str
    title: str
    url: str
    domain: str = ""
    published_at: datetime | None = None
    author: str | None = None
    excerpt: str = ""
    source_type: str = "web"
    date_precision: str = "unknown"
    is_sample: bool = False
    fetch_status: str = "metadata_only"
    extra: dict = Field(default_factory=dict)


class SourceHit(BaseModel):
    items: list[SourceItem] = Field(default_factory=list)
    limitations: list[dict] = Field(default_factory=list)
