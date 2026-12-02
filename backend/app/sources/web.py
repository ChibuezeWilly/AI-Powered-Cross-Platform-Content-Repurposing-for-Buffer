from datetime import datetime, timezone

import httpx

from app.config import settings
from app.sources.htmltext import USER_AGENT, excerpt_from_html, origin, robots_allows
from app.sources.types import SourceHit, SourceItem
from app.textutil import domain_of


def _parse_date(value: str | None) -> datetime | None:
    if not value:
        return None
    text = value.strip()
    try:
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        parsed = datetime.fromisoformat(text)
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def collect_web(queries: list[str], client: httpx.Client | None = None) -> SourceHit:
    if settings.tavily_api_key:
        return _tavily(queries, client)
    if settings.brave_search_api_key:
        return _brave(queries, client)
    return SourceHit(
        limitations=[
            {
                "source": "web_search",
                "message": "General web search is not configured. Set TAVILY_API_KEY or BRAVE_SEARCH_API_KEY. This run did not invent web results.",
            }
        ]
    )


def _tavily(queries: list[str], client: httpx.Client | None) -> SourceHit:
    owns = client is None
    client = client or httpx.Client(timeout=30)
    items: list[SourceItem] = []
    limitations: list[dict] = []
    try:
        for query in queries:
            try:
                response = client.post(
                    "https://api.tavily.com/search",
                    json={
                        "api_key": settings.tavily_api_key,
                        "query": query,
                        "topic": "news",
                        "days": 3,
                        "max_results": 5,
                        "include_answer": False,
                    },
                )
                response.raise_for_status()
                for result in response.json().get("results") or []:
                    url = result.get("url") or ""
                    title = (result.get("title") or "").strip()
                    if not url or not title:
                        continue
                    published = _parse_date(result.get("published_date"))
                    items.append(
                        SourceItem(
                            source_key=f"web:{url}",
                            title=title,
                            url=url,
                            domain=domain_of(url),
                            published_at=published,
                            excerpt=(result.get("content") or title)[:600],
                            source_type="web",
                            date_precision="known" if published else "unknown",
                            extra={"provider": "tavily", "query": query},
                        )
                    )
            except Exception as exc:  # noqa: BLE001
                limitations.append({"source": "tavily", "message": f"Web search failed for '{query}': {exc}"})
    finally:
        if owns:
            client.close()
    return SourceHit(items=items, limitations=limitations)


def _brave(queries: list[str], client: httpx.Client | None) -> SourceHit:
    owns = client is None
    client = client or httpx.Client(timeout=30)
    items: list[SourceItem] = []
    limitations: list[dict] = []
    try:
        for query in queries:
            try:
                response = client.get(
                    "https://api.search.brave.com/res/v1/web/search",
                    params={"q": query, "count": 5, "freshness": "pw"},
                    headers={"X-Subscription-Token": settings.brave_search_api_key, "Accept": "application/json"},
                )
                response.raise_for_status()
                for result in (response.json().get("web") or {}).get("results") or []:
                    url = result.get("url") or ""
                    title = (result.get("title") or "").strip()
                    if not url or not title:
                        continue
                    published = _parse_date(result.get("page_age") or result.get("age"))
                    items.append(
                        SourceItem(
                            source_key=f"web:{url}",
                            title=title,
                            url=url,
                            domain=domain_of(url),
                            published_at=published,
                            excerpt=(result.get("description") or title)[:600],
                            source_type="web",
                            date_precision="known" if published else "unknown",
                            extra={"provider": "brave", "query": query},
                        )
                    )
            except Exception as exc:  # noqa: BLE001
                limitations.append({"source": "brave", "message": f"Web search failed for '{query}': {exc}"})
    finally:
        if owns:
            client.close()
    return SourceHit(items=items, limitations=limitations)


def enrich_excerpt(item: SourceItem, client: httpx.Client) -> SourceItem:
    """Fetch a short excerpt only when the snippet is too thin and robots.txt allows it."""
    if len(item.excerpt) >= 80 and item.excerpt.strip() != item.title.strip():
        return item
    try:
        robots_url = origin(item.url) + "/robots.txt"
        robots = client.get(robots_url, headers={"User-Agent": USER_AGENT}, timeout=8)
        if robots.status_code >= 400 or not robots_allows(robots.text, item.url):
            item.fetch_status = "fetch_skipped"
            item.extra = {**item.extra, "fetch_note": "Page was not fetched because robots.txt disallows it or could not be confirmed."}
            return item
        page = client.get(item.url, headers={"User-Agent": USER_AGENT}, timeout=12, follow_redirects=True)
        if page.status_code >= 400:
            item.fetch_status = "inaccessible"
            item.extra = {**item.extra, "fetch_note": f"Page returned HTTP {page.status_code}."}
            return item
        excerpt = excerpt_from_html(page.text)
        if excerpt:
            item.excerpt = excerpt
            item.fetch_status = "excerpt"
        else:
            item.fetch_status = "no_excerpt"
    except Exception as exc:  # noqa: BLE001
        item.fetch_status = "inaccessible"
        item.extra = {**item.extra, "fetch_note": f"Page could not be read: {exc}"}
    return item
