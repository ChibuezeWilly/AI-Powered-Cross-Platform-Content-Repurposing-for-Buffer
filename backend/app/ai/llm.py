import json
import logging
import re
from functools import lru_cache
from typing import Any

from huggingface_hub import InferenceClient

from app.config import settings
from app.runtime import runtime

logger = logging.getLogger(__name__)


class LLMResult:
    def __init__(self, data: dict | None, usage: dict, note: str | None = None):
        self.data = data
        self.usage = usage
        self.note = note


@lru_cache(maxsize=1)
def _get_transformers_pipe():
    from transformers import pipeline

    kwargs: dict[str, Any] = {"model": settings.hf_chat_model}
    if settings.hf_token:
        kwargs["token"] = settings.hf_token
    return pipeline("text-generation", **kwargs)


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


def _complete_with_transformers(messages: list[dict[str, str]]) -> dict | None:
    pipe = _get_transformers_pipe()
    output = pipe(messages, max_new_tokens=900, do_sample=True, temperature=0.2)
    generated = output[0].get("generated_text")
    if isinstance(generated, list) and generated:
        content = str(generated[-1].get("content") or "")
    else:
        content = str(generated or "")
    return _parse_json_object(content)


def complete_json(system: str, user: str, purpose: str) -> LLMResult:
    if runtime.llm_override:
        return runtime.llm_override(system, user, purpose)
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]
    if settings.hf_use_transformers:
        try:
            data = _complete_with_transformers(messages)
            return LLMResult(data, {}, None)
        except Exception as exc:  # noqa: BLE001
            logger.warning("transformers_failed", extra={"purpose": purpose, "error": str(exc)})
            if not settings.hf_token:
                return LLMResult(None, {}, f"Transformers pipeline failed during {purpose}: {exc}. Extractive heuristics were used instead.")

    if not settings.hf_token:
        return LLMResult(None, {}, "No Hugging Face token is configured. Extractive heuristics were used and labeled as inferences.")
    try:
        client_kwargs: dict[str, Any] = {"api_key": settings.hf_token, "timeout": 60}
        if settings.hf_chat_provider and settings.hf_chat_provider != "featherless-ai":
            client_kwargs["provider"] = settings.hf_chat_provider
        client = InferenceClient(**client_kwargs)
        response = client.chat.completions.create(
            model=settings.hf_chat_model,
            messages=messages,
            temperature=0.2,
            response_format={"type": "json_object"},
        )
        content = response.choices[0].message.content or ""
        data = _parse_json_object(content)
        usage = response.usage.model_dump() if response.usage else {}
        return LLMResult(data, usage, None)
    except Exception as exc:  # noqa: BLE001
        logger.warning("llm_failed", extra={"purpose": purpose, "error": str(exc)})
        return LLMResult(None, {}, f"Language model call failed during {purpose}: {exc}. Extractive heuristics were used instead.")


def as_dict(value: Any) -> dict | None:
    return value if isinstance(value, dict) else None
