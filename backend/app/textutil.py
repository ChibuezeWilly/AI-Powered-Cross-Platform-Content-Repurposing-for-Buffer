import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


_TOKEN = re.compile(r"[a-z0-9]+")


def tokenize(value: str) -> set[str]:
    stop = {"the", "and", "for", "with", "that", "this", "from", "your", "into", "about", "how", "are", "you"}
    return {token for token in _TOKEN.findall(value.lower()) if len(token) > 2 and token not in stop}


def jaccard(left: str, right: str) -> float:
    a = tokenize(left)
    b = tokenize(right)
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def normalize_url(url: str) -> str:
    parts = urlsplit(url.strip())
    query = [(key, value) for key, value in parse_qsl(parts.query, keep_blank_values=False) if not key.lower().startswith("utm_")]
    path = parts.path.rstrip("/")
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path, urlencode(query), ""))


def domain_of(url: str) -> str:
    host = urlsplit(url).netloc.lower()
    return host[4:] if host.startswith("www.") else host


def trim_text(value: str, limit: int) -> str:
    text = " ".join(value.split())
    if len(text) <= limit:
        return text
    if limit <= 1:
        return ""
    cut = text[: limit - 1].rsplit(" ", 1)[0]
    return (cut or text[: limit - 1]).rstrip() + "..."


def strip_markdown(text: str) -> str:
    cleaned = re.sub(r"(?m)^\s*#{1,6}\s*", "", text or "")
    cleaned = re.sub(r"\*{1,2}([^*]+)\*{1,2}", r"\1", cleaned)
    return re.sub(r"\s*#{2,6}\s*", " ", cleaned).strip()


def clean_ready_to_post(body: str) -> str:
    """Remove source notes and research instructions accidentally included in post copy."""
    text = body.strip()
    text = re.split(r"(?i)(?:^|\s+)(?:sources?|references?)\s*:", text, maxsplit=1)[0]
    text = re.split(
        r"(?i)(?:^|\s+)(?:Inference:|A phrase we can stand behind:|If this is useful, save the source|From\s+[\w.-]+\.[a-z]{2,}(?:\s*\([^)]*\))?\s*:)",
        text,
        maxsplit=1,
    )[0]
    text = re.sub(r"(?i)\s*Practical founder note, not a fabricated story\.?", "", text)
    text = re.sub(r"https?://\S+", "", text)
    text = strip_markdown(text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def contains_phrase(text: str, phrase: str) -> bool:
    if not phrase.strip():
        return False
    return phrase.lower() in text.lower()
