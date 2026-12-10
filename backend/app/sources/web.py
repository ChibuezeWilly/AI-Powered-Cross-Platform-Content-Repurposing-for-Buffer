from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os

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
    configured = []
    if settings.tavily_api_key:
        configured.append(_tavily)
    if settings.exa_api_key:
        configured.append(_exa)
    if settings.google_api_key:
        configured.append(_google)
    if settings.google_cse_api_key and settings.google_cse_id:
        configured.append(_google_cse)
    if settings.ddg_search_enabled:
        configured.append(_duckduckgo)
    if settings.firecrawl_search_enabled or settings.firecrawl_api_key:
        configured.append(_firecrawl)
    if settings.nimble_api_key:
        configured.append(_nimble)
    if settings.openai_api_key:
        configured.append(_openai_web_search)
    if configured:
        combined = SourceHit()
        with ThreadPoolExecutor(max_workers=min(len(configured), 8)) as pool:
            futures = {pool.submit(provider, queries, client): provider for provider in configured}
            for future in as_completed(futures):
                provider = futures[future]
                try:
                    result = future.result()
                    combined.items.extend(result.items)
                    combined.limitations.extend(result.limitations)
                except Exception as exc:  # noqa: BLE001
                    combined.limitations.append({"source": provider.__name__.lstrip("_"), "message": f"Search provider failed: {exc}"})
        return combined
    return SourceHit(
        limitations=[
            {
                "source": "web_search",
                "message": "No web search provider is available. Enable DuckDuckGo or configure a search provider key. This run did not invent web results.",
            }
        ]
    )


def _tavily(queries: list[str], client: httpx.Client | None) -> SourceHit:
    from langchain_tavily import TavilySearch

    tool = TavilySearch(
        tavily_api_key=settings.tavily_api_key,
        max_results=5,
        topic="general",
        search_depth="basic",
        include_answer=False,
        include_raw_content=False,
    )
    items: list[SourceItem] = []
    limitations: list[dict] = []
    return _run_langchain_search(tool, "tavily", queries, items, limitations)


def _google(queries: list[str], client: httpx.Client | None) -> SourceHit:
    """Use Gemini's Google Search grounding tool and retain its cited source URLs."""
    owns = client is None
    client = client or httpx.Client(timeout=45)
    items: list[SourceItem] = []
    limitations: list[dict] = []
    model = settings.google_search_model.strip() or "gemini-2.5-flash"
    endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    try:
        for query in queries:
            try:
                response = client.post(
                    endpoint,
                    headers={"x-goog-api-key": settings.google_api_key},
                    json={
                        "contents": [{"parts": [{"text": f"Search Google for recent, credible sources relevant to this research query. Query: {query}"}]}],
                        "tools": [{"googleSearch": {}}],
                        "generationConfig": {"temperature": 0.1, "maxOutputTokens": 600},
                    },
                )
                response.raise_for_status()
                body = response.json()
                candidates = body.get("candidates") or []
                metadata = (candidates[0] if candidates else {}).get("groundingMetadata") or {}
                chunks = metadata.get("groundingChunks") or []
                supports = metadata.get("groundingSupports") or []
                excerpt_by_index: dict[int, list[str]] = {}
                for support in supports:
                    segment = support.get("segment") or {}
                    text = (segment.get("text") or "").strip()
                    for index in support.get("groundingChunkIndices") or []:
                        if text and isinstance(index, int):
                            excerpt_by_index.setdefault(index, []).append(text)
                for index, chunk in enumerate(chunks):
                    web = chunk.get("web") or {}
                    url = (web.get("uri") or "").strip()
                    title = (web.get("title") or "").strip()
                    if not url or not title:
                        continue
                    excerpt = " ".join(dict.fromkeys(excerpt_by_index.get(index, [])))
                    items.append(
                        SourceItem(
                            source_key=f"web:{url}",
                            title=title,
                            url=url,
                            domain=domain_of(url),
                            published_at=None,
                            excerpt=(excerpt or title)[:600],
                            source_type="web",
                            date_precision="unknown",
                            extra={"provider": "google_search", "query": query},
                        )
                    )
                if not chunks:
                    limitations.append({"source": "google_search", "message": f"Google returned no source citations for '{query}'."})
            except Exception as exc:  # noqa: BLE001
                limitations.append({"source": "google_search", "message": f"Google Search failed for '{query}': {exc}"})
    finally:
        if owns:
            client.close()
    return SourceHit(items=items, limitations=limitations)


def _exa(queries: list[str], client: httpx.Client | None) -> SourceHit:
    from langchain_exa import ExaSearchResults

    tool = ExaSearchResults(exa_api_key=settings.exa_api_key)
    items: list[SourceItem] = []
    limitations: list[dict] = []
    return _run_langchain_search(tool, "exa", queries, items, limitations)


def _run_langchain_search(tool, provider: str, queries: list[str], items: list[SourceItem], limitations: list[dict]) -> SourceHit:
    schema_fields = getattr(getattr(tool, "args_schema", None), "model_fields", {})
    for query in queries:
        try:
            args = {"query": query}
            for field in ("max_results", "num_results", "limit"):
                if field in schema_fields:
                    args[field] = 5
                    break
            response = tool.invoke(args)
            items.extend(_items_from_search_response(response, provider, query))
        except Exception as exc:  # noqa: BLE001
            limitations.append({"source": provider, "message": f"Web search failed for '{query}': {exc}"})
    return SourceHit(items=items, limitations=limitations)


def _as_dict(value):
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            return parsed if isinstance(parsed, dict) else {"results": parsed}
        except ValueError:
            return {}
    if hasattr(value, "artifact") and value.artifact:
        return _as_dict(value.artifact)
    if hasattr(value, "model_dump"):
        return value.model_dump()
    if hasattr(value, "dict"):
        return value.dict()
    if hasattr(value, "__dict__"):
        return vars(value)
    return {}


def _items_from_search_response(response, provider: str, query: str) -> list[SourceItem]:
    payload = _as_dict(response)
    rows = response if isinstance(response, list) else payload.get("results") or payload.get("web") or []
    if not rows and isinstance(payload.get("data"), dict):
        rows = payload["data"].get("web") or payload["data"].get("results") or []
    items = []
    for row in rows:
        row = _as_dict(row)
        url = (row.get("url") or row.get("href") or row.get("link") or "").strip()
        title = (row.get("title") or "").strip()
        if not url or not title:
            continue
        published = _parse_date(row.get("published_date") or row.get("publishedDate") or row.get("date"))
        excerpt = row.get("content") or row.get("text") or row.get("description") or row.get("snippet") or row.get("body") or title
        items.append(SourceItem(
            source_key=f"web:{url}",
            title=title,
            url=url,
            domain=domain_of(url),
            published_at=published,
            excerpt=str(excerpt)[:600],
            source_type="web",
            date_precision="known" if published else "unknown",
            extra={"provider": provider, "query": query},
        ))
    return items


def _duckduckgo(queries: list[str], client: httpx.Client | None = None) -> SourceHit:
    from ddgs import DDGS

    items: list[SourceItem] = []
    limitations: list[dict] = []
    for query in queries:
        failure = None
        for attempt in range(2):
            try:
                response = list(DDGS().text(query, max_results=5))
                items.extend(_items_from_search_response(response, "duckduckgo", query))
                failure = None
                break
            except Exception as exc:  # noqa: BLE001
                message = str(exc).strip()
                if "no results found" in message.lower():
                    failure = None
                    break
                failure = exc
                if attempt == 0:
                    continue
        if failure is not None:
            limitations.append({"source": "duckduckgo", "message": f"DuckDuckGo could not complete this search query: {failure}"})
    return SourceHit(items=items, limitations=limitations)


def _google_cse(queries: list[str], client: httpx.Client | None = None) -> SourceHit:
    from langchain_google_community.search import GoogleSearchAPIWrapper

    wrapper = GoogleSearchAPIWrapper(
        google_api_key=settings.google_cse_api_key,
        google_cse_id=settings.google_cse_id,
    )
    items: list[SourceItem] = []
    limitations: list[dict] = []
    for query in queries:
        try:
            items.extend(_items_from_search_response({"results": wrapper.results(query, num_results=5)}, "google_cse", query))
        except Exception as exc:  # noqa: BLE001
            limitations.append({"source": "google_cse", "message": f"Google Custom Search failed for '{query}': {exc}"})
    return SourceHit(items=items, limitations=limitations)


def _firecrawl(queries: list[str], client: httpx.Client | None = None) -> SourceHit:
    from langchain_firecrawl import FirecrawlSearch

    if settings.firecrawl_api_key:
        os.environ.setdefault("FIRECRAWL_API_KEY", settings.firecrawl_api_key)
    tool = FirecrawlSearch()
    items: list[SourceItem] = []
    limitations: list[dict] = []
    return _run_langchain_search(tool, "firecrawl", queries, items, limitations)


def _nimble(queries: list[str], client: httpx.Client | None = None) -> SourceHit:
    from langchain_core.tools import tool

    @tool("nimble_web_search")
    def search(query: str) -> dict:
        """Search Nimble for current web pages and AI-ready snippets."""
        response = httpx.post(
            "https://sdk.nimbleway.com/v2/search",
            headers={"Authorization": f"Bearer {settings.nimble_api_key}"},
            json={"query": query, "search_depth": "standard", "max_results": 5},
            timeout=45,
        )
        response.raise_for_status()
        return response.json()

    items: list[SourceItem] = []
    limitations: list[dict] = []
    return _run_langchain_search(search, "nimble", queries, items, limitations)


def _openai_web_search(queries: list[str], client: httpx.Client | None = None) -> SourceHit:
    from langchain_openai import ChatOpenAI

    model = ChatOpenAI(
        model=settings.openai_search_model,
        api_key=settings.openai_api_key,
        output_version="responses/v1",
    ).bind_tools([{"type": "web_search"}])
    items: list[SourceItem] = []
    limitations: list[dict] = []
    for query in queries:
        try:
            response = model.invoke(f"Search the web for sources relevant to this query: {query}")
            for block in response.content if isinstance(response.content, list) else []:
                for citation in block.get("annotations") or []:
                    if citation.get("type") != "url_citation":
                        continue
                    url = (citation.get("url") or "").strip()
                    title = (citation.get("title") or "").strip()
                    if not url or not title:
                        continue
                    items.append(SourceItem(
                        source_key=f"web:{url}", title=title, url=url, domain=domain_of(url),
                        published_at=None, excerpt=query, source_type="web", date_precision="unknown",
                        extra={"provider": "openai_web_search", "query": query},
                    ))
            if not any(item.extra.get("query") == query for item in items):
                limitations.append({"source": "openai_web_search", "message": f"OpenAI returned no citations for '{query}'."})
        except Exception as exc:  # noqa: BLE001
            limitations.append({"source": "openai_web_search", "message": f"OpenAI web search failed for '{query}': {exc}"})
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
        provider = item.extra.get("provider")
        extracted = _extract_with_provider(provider, item.url)
        if extracted:
            item.excerpt = extracted[:4000]
            item.fetch_status = "excerpt"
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


def _extract_with_provider(provider: str | None, url: str) -> str:
    try:
        if provider == "firecrawl" and settings.firecrawl_api_key:
            from langchain_firecrawl import FirecrawlScrape

            os.environ.setdefault("FIRECRAWL_API_KEY", settings.firecrawl_api_key)
            response = FirecrawlScrape().invoke({"url": url})
            if isinstance(response, str) and response.strip():
                return response.strip()
            payload = _as_dict(response)
            data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
            return str(data.get("markdown") or data.get("content") or data.get("text") or "").strip()
        if provider == "nimble" and settings.nimble_api_key:
            response = httpx.post(
                "https://sdk.nimbleway.com/v2/extract",
                headers={"Authorization": f"Bearer {settings.nimble_api_key}"},
                json={"url": url, "formats": ["markdown"]},
                timeout=45,
            )
            response.raise_for_status()
            payload = response.json()
            data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
            return str(data.get("markdown") or data.get("content") or data.get("text") or "").strip()
    except Exception:  # noqa: BLE001
        return ""
    return ""
