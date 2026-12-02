import json
import logging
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


def complete_json(system: str, user: str, purpose: str) -> LLMResult:
    if runtime.llm_override:
        return runtime.llm_override(system, user, purpose)
    if not settings.hf_token:
        return LLMResult(None, {}, "No Hugging Face token is configured. Extractive heuristics were used and labeled as inferences.")
    try:
        client = InferenceClient(
            provider=settings.hf_chat_provider,
            api_key=settings.hf_token,
            timeout=60,
        )
        response = client.chat_completion(
            model=settings.hf_chat_model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            temperature=0.2,
            response_format={"type": "json_object"},
        )
        content = response.choices[0].message.content
        data = json.loads(content)
        usage = response.usage.model_dump() if response.usage else {}
        return LLMResult(data if isinstance(data, dict) else None, usage, None)
    except Exception as exc:  # noqa: BLE001
        logger.warning("llm_failed", extra={"purpose": purpose, "error": str(exc)})
        return LLMResult(None, {}, f"Language model call failed during {purpose}: {exc}. Extractive heuristics were used instead.")


def as_dict(value: Any) -> dict | None:
    return value if isinstance(value, dict) else None
