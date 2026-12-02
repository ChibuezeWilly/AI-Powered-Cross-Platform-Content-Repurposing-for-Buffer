import httpx

from app.sources.types import SourceHit, SourceItem
from app.textutil import domain_of


def collect_reddit(queries: list[str], client: httpx.Client | None = None) -> SourceHit:
    owns = client is None
    client = client or httpx.Client(timeout=20, headers={"User-Agent": "ContentRadarBot/1.0"})
    items: list[SourceItem] = []
    limitations: list[dict] = []
    try:
        for query in queries[:3]:
            try:
                response = client.get(
                    "https://www.reddit.com/search.json",
                    params={"q": query, "sort": "new", "limit": 5, "type": "link"},
                )
                if response.status_code in {401, 403, 429}:
                    limitations.append(
                        {
                            "source": "reddit",
                            "message": f"Reddit did not allow this search (HTTP {response.status_code}). No Reddit posts were invented.",
                        }
                    )
                    break
                response.raise_for_status()
                children = ((response.json().get("data") or {}).get("children")) or []
                for child in children:
                    data = child.get("data") or {}
                    title = (data.get("title") or "").strip()
                    permalink = data.get("permalink") or ""
                    url = data.get("url") or (f"https://www.reddit.com{permalink}" if permalink else "")
                    if not title or not url:
                        continue
                    items.append(
                        SourceItem(
                            source_key=f"reddit:{data.get('id') or url}",
                            title=title,
                            url=url if url.startswith("http") else f"https://www.reddit.com{permalink}",
                            domain=domain_of(url if url.startswith("http") else "https://www.reddit.com"),
                            author=data.get("author"),
                            excerpt=(data.get("selftext") or title)[:600],
                            source_type="discussion",
                            date_precision="unknown",
                            extra={"provider": "reddit", "query": query},
                        )
                    )
            except Exception as exc:  # noqa: BLE001
                limitations.append({"source": "reddit", "message": f"Reddit search failed: {exc}"})
                break
    finally:
        if owns:
            client.close()
    return SourceHit(items=items, limitations=limitations)
