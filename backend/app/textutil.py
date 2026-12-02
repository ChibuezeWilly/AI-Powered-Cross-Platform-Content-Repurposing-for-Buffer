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


def contains_phrase(text: str, phrase: str) -> bool:
    if not phrase.strip():
        return False
    return phrase.lower() in text.lower()
