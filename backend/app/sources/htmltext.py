from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

from bs4 import BeautifulSoup

USER_AGENT = "ContentRadarBot/1.0 (excerpt-only research; +https://contentradar.local)"


def robots_allows(robots_body: str, url: str, user_agent: str = USER_AGENT) -> bool:
    parser = RobotFileParser()
    parser.parse(robots_body.splitlines())
    return parser.can_fetch(user_agent, url)


def excerpt_from_html(html: str, limit: int = 600) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "svg"]):
        tag.decompose()
    description = ""
    meta = soup.find("meta", attrs={"name": "description"}) or soup.find("meta", attrs={"property": "og:description"})
    if meta and meta.get("content"):
        description = " ".join(str(meta["content"]).split())
    if len(description) >= 80:
        return description[:limit]
    paragraph = soup.find("p")
    text = " ".join(paragraph.get_text(" ", strip=True).split()) if paragraph else ""
    combined = " ".join(part for part in (description, text) if part)
    return combined[:limit]


def origin(url: str) -> str:
    parsed = urlparse(url)
    return f"{parsed.scheme}://{parsed.netloc}"
