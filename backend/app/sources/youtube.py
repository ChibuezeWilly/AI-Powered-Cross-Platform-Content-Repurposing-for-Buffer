import httpx

from app.config import settings
from app.sources.types import SourceHit, SourceItem


def collect_youtube(queries: list[str], client: httpx.Client | None = None) -> SourceHit:
    if not settings.youtube_api_key:
        return SourceHit(
            limitations=[
                {
                    "source": "youtube",
                    "message": "YouTube is not configured. Set YOUTUBE_API_KEY to include public video results. None were invented.",
                }
            ]
        )
    owns = client is None
    client = client or httpx.Client(timeout=20)
    items: list[SourceItem] = []
    limitations: list[dict] = []
    try:
        for query in queries[:3]:
            try:
                response = client.get(
                    "https://www.googleapis.com/youtube/v3/search",
                    params={
                        "part": "snippet",
                        "q": query,
                        "type": "video",
                        "order": "date",
                        "maxResults": 5,
                        "key": settings.youtube_api_key,
                    },
                )
                response.raise_for_status()
                for entry in response.json().get("items") or []:
                    snippet = entry.get("snippet") or {}
                    video_id = (entry.get("id") or {}).get("videoId")
                    title = (snippet.get("title") or "").strip()
                    if not video_id or not title:
                        continue
                    items.append(
                        SourceItem(
                            source_key=f"youtube:{video_id}",
                            title=title,
                            url=f"https://www.youtube.com/watch?v={video_id}",
                            domain="youtube.com",
                            author=snippet.get("channelTitle"),
                            excerpt=(snippet.get("description") or title)[:600],
                            source_type="video",
                            date_precision="unknown",
                            extra={"provider": "youtube", "query": query},
                        )
                    )
            except Exception as exc:  # noqa: BLE001
                limitations.append({"source": "youtube", "message": f"YouTube search failed: {exc}"})
    finally:
        if owns:
            client.close()
    return SourceHit(items=items, limitations=limitations)
