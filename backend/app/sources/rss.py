from datetime import datetime, timezone
from time import struct_time

import feedparser
import httpx

from app.sources.types import SourceHit, SourceItem
from app.textutil import domain_of


def _published(entry) -> datetime | None:
    stamp = entry.get("published_parsed") or entry.get("updated_parsed")
    if not isinstance(stamp, struct_time):
        return None
    return datetime(*stamp[:6], tzinfo=timezone.utc)


def parse_feed(content: str | bytes, feed_url: str) -> list[SourceItem]:
    parsed = feedparser.parse(content)
    items: list[SourceItem] = []
    for entry in parsed.entries[:20]:
        title = (entry.get("title") or "").strip()
        url = entry.get("link") or ""
        if not title or not url:
            continue
        summary = " ".join((entry.get("summary") or "").split())
        # feedparser may return HTML summaries; keep a short excerpt only.
        if "<" in summary and ">" in summary:
            from bs4 import BeautifulSoup

            summary = " ".join(BeautifulSoup(summary, "html.parser").get_text(" ", strip=True).split())
        published = _published(entry)
        items.append(
            SourceItem(
                source_key=f"rss:{url}",
                title=title,
                url=url,
                domain=domain_of(url),
                published_at=published,
                author=entry.get("author"),
                excerpt=(summary or title)[:600],
                source_type="rss",
                date_precision="known" if published else "unknown",
                fetch_status="excerpt" if summary else "metadata_only",
                extra={"feed": feed_url},
            )
        )
    return items


def collect_rss(feeds: list[str], client: httpx.Client | None = None) -> SourceHit:
    owns = client is None
    client = client or httpx.Client(timeout=20, follow_redirects=True)
    items: list[SourceItem] = []
    limitations: list[dict] = []
    try:
        for feed in feeds:
            try:
                response = client.get(feed, headers={"User-Agent": "ContentRadarBot/1.0"})
                response.raise_for_status()
                items.extend(parse_feed(response.content, feed))
            except Exception as exc:  # noqa: BLE001
                limitations.append({"source": "rss", "message": f"Could not read feed {feed}: {exc}"})
    finally:
        if owns:
            client.close()
    return SourceHit(items=items, limitations=limitations)
