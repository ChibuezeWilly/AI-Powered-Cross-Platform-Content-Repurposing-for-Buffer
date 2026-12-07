import json
import logging
import re
from functools import lru_cache
from typing import Any

from app.config import settings
from app.runtime import runtime

logger = logging.getLogger(__name__)


class LLMResult:
    def __init__(self, data: dict | None, usage: dict, note: str | None = None):
        self.data = data
        self.usage = usage
        self.note = note


@lru_cache(maxsize=4)
def _get_groq_client(api_key: str):
    from groq import Groq

    return Groq(api_key=api_key)


def _parse_json_object(text: str) -> dict | None:
    cleaned = (text or "").strip()
    if not cleaned:
        return None
    try:
        parsed = json.loads(cleaned)
        return parsed if isinstance(parsed, dict) else None
    except ValueError:
        pass
    match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
    if not match:
        return None
    try:
        parsed = json.loads(match.group(0))
        return parsed if isinstance(parsed, dict) else None
    except ValueError:
        return None


def _groq_api_key() -> str:
    return (settings.groq_api_key or settings.hf_token or "").strip()


def _complete_with_groq(messages: list[dict[str, str]]) -> dict | None:
    api_key = _groq_api_key()
    if not api_key:
        raise ValueError("Missing Groq API key (set GROQ_API_KEY or HF_TOKEN in .env)")
    completion = _get_groq_client(api_key).chat.completions.create(
        model=settings.groq_chat_model,
        messages=messages,
        max_tokens=2048,
        temperature=0.2,
    )
    content = completion.choices[0].message.content
    return _parse_json_object(content or "")


def complete_json(system: str, user: str, purpose: str) -> LLMResult:
    if runtime.llm_override:
        return runtime.llm_override(system, user, purpose)
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]
    try:
        data = _complete_with_groq(messages)
        return LLMResult(data, {}, None)
    except Exception as exc:  # noqa: BLE001
        logger.warning("groq_failed", extra={"purpose": purpose, "error": str(exc)})
        return LLMResult(None, {}, f"Groq request failed during {purpose}: {exc}. Extractive heuristics were used instead.")


def as_dict(value: Any) -> dict | None:
    return value if isinstance(value, dict) else None
