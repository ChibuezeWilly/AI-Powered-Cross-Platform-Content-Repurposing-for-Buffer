from datetime import datetime, timezone

import httpx

from app.sources.types import SourceHit, SourceItem
from app.textutil import domain_of


def parse_hn_response(payload: dict) -> list[SourceItem]:
    items: list[SourceItem] = []
    for hit in payload.get("hits") or []:
        title = (hit.get("title") or hit.get("story_title") or "").strip()
        if not title:
            continue
        object_id = str(hit.get("objectID") or "")
        url = hit.get("url") or (f"https://news.ycombinator.com/item?id={object_id}" if object_id else "")
        if not url:
            continue
        story_text = " ".join((hit.get("story_text") or "").split())
        excerpt = story_text[:600] if story_text else title
        created = hit.get("created_at")
        published = None
        precision = "unknown"
        if created:
            try:
                published = datetime.fromisoformat(created.replace("Z", "+00:00"))
                if published.tzinfo is None:
                    published = published.replace(tzinfo=timezone.utc)
                precision = "known"
            except ValueError:
                published = None
        items.append(
            SourceItem(
                source_key=f"hn:{object_id or url}",
                title=title,
                url=url,
                domain=domain_of(url),
                published_at=published,
                author=hit.get("author"),
                excerpt=excerpt,
                source_type="discussion",
                date_precision=precision,
                fetch_status="metadata_only" if excerpt == title else "excerpt",
                extra={"points": hit.get("points"), "provider": "hackernews"},
            )
        )
    return items


def collect_hn(queries: list[str], window_start: datetime, client: httpx.Client | None = None) -> SourceHit:
    owns = client is None
    client = client or httpx.Client(timeout=20)
    items: list[SourceItem] = []
    limitations: list[dict] = []
    stamp = int(window_start.timestamp())
    try:
        for query in queries:
            try:
                response = client.get(
                    "https://hn.algolia.com/api/v1/search_by_date",
                    params={
                        "query": query,
                        "tags": "story",
                        "hitsPerPage": 8,
                        "numericFilters": f"created_at_i>{stamp}",
                    },
                )
                response.raise_for_status()
                items.extend(parse_hn_response(response.json()))
            except Exception as exc:  # noqa: BLE001 - adapter errors become visible limitations
                limitations.append({"source": "hackernews", "message": f"Hacker News search failed for '{query}': {exc}"})
    finally:
        if owns:
            client.close()
    return SourceHit(items=items, limitations=limitations)
