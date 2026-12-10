"""BYOK AI provider abstraction supporting OpenAI and Anthropic (extensible for future providers)."""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from typing import Any

logger = logging.getLogger("contentradar.ai.providers")


class AIProviderError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


PROVIDER_CATALOG: dict[str, dict[str, Any]] = {
    "openai": {
        "id": "openai",
        "name": "OpenAI",
        "supports_dynamic_models": True,
        "default_models": ["gpt-4.1-mini", "gpt-4.1", "gpt-4o-mini", "gpt-4o", "o4-mini"],
        "billing_note": "Inference runs on your OpenAI API key and is billed to your OpenAI account.",
    },
    "anthropic": {
        "id": "anthropic",
        "name": "Anthropic",
        "supports_dynamic_models": True,
        "default_models": [
            "claude-sonnet-4-20250514",
            "claude-3-7-sonnet-latest",
            "claude-3-5-haiku-latest",
        ],
        "billing_note": "Inference runs on your Anthropic API key and is billed to your Anthropic account.",
    },
}


def _map_provider_error(provider: str, exc: Exception) -> AIProviderError:
    msg = str(exc)
    lower = msg.lower()
    if "401" in msg or "authentication" in lower or "invalid api key" in lower or "invalid x-api-key" in lower:
        return AIProviderError(f"{provider.title()} rejected the API key. Check that your key is active.", 401)
    if "429" in msg or "rate limit" in lower:
        return AIProviderError(f"{provider.title()} rate limit reached. Wait a moment and try again.", 429)
    if "insufficient_quota" in lower or "credit" in lower or "billing" in lower:
        return AIProviderError(f"{provider.title()} reported insufficient credits or billing quota.", 402)
    if "context_length" in lower or "maximum context" in lower:
        return AIProviderError("The conversation exceeded the model's context limit. Start a new chat or shorten your prompt.", 400)
    return AIProviderError(f"{provider.title()} request failed: {msg[:300]}", 502)


def validate_and_list_models(provider: str, api_key: str) -> list[str]:
    cleaned_key = api_key.strip()
    if not cleaned_key:
        raise AIProviderError("API key is required.", 422)
    if provider not in PROVIDER_CATALOG:
        raise AIProviderError(f"Unsupported AI provider: {provider}", 422)

    if provider == "openai":
        from openai import OpenAI

        try:
            client = OpenAI(api_key=cleaned_key, timeout=20.0)
            listed = client.models.list()
            chat_models = [
                m.id
                for m in listed.data
                if any(m.id.startswith(prefix) for prefix in ("gpt-", "o1", "o3", "o4"))
            ]
            chat_models.sort(reverse=True)
            return chat_models[:25] or list(PROVIDER_CATALOG["openai"]["default_models"])
        except Exception as exc:  # noqa: BLE001
            raise _map_provider_error("openai", exc) from exc

    if provider == "anthropic":
        from anthropic import Anthropic

        try:
            client = Anthropic(api_key=cleaned_key, timeout=20.0)
            listed = client.models.list(limit=20)
            models = [m.id for m in getattr(listed, "data", []) if getattr(m, "id", None)]
            return models or list(PROVIDER_CATALOG["anthropic"]["default_models"])
        except Exception as exc:  # noqa: BLE001
            raise _map_provider_error("anthropic", exc) from exc

    return list(PROVIDER_CATALOG[provider]["default_models"])


def chat_complete(
    *,
    provider: str,
    api_key: str,
    model: str,
    system_prompt: str,
    messages: list[dict[str, str]],
    tools: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    if provider == "openai":
        from openai import OpenAI

        try:
            client = OpenAI(api_key=api_key, timeout=45.0)
            oai_msgs = [{"role": "system", "content": system_prompt}, *messages]
            kwargs: dict[str, Any] = {"model": model, "messages": oai_msgs, "temperature": 0.3}
            if tools:
                kwargs["tools"] = [
                    {
                        "type": "function",
                        "function": {
                            "name": t["name"],
                            "description": t["description"],
                            "parameters": t.get("parameters") or {"type": "object", "properties": {}},
                        },
                    }
                    for t in tools
                ]
            resp = client.chat.completions.create(**kwargs)
            choice = resp.choices[0].message
            tool_calls = []
            for tc in getattr(choice, "tool_calls", None) or []:
                try:
                    args = json.loads(tc.function.arguments or "{}")
                except ValueError:
                    args = {}
                tool_calls.append({"id": tc.id, "name": tc.function.name, "arguments": args})
            usage = {
                "prompt_tokens": getattr(resp.usage, "prompt_tokens", 0),
                "completion_tokens": getattr(resp.usage, "completion_tokens", 0),
            } if resp.usage else {}
            return {
                "text": choice.content or "",
                "tool_calls": tool_calls,
                "usage": usage,
            }
        except Exception as exc:  # noqa: BLE001
            raise _map_provider_error("openai", exc) from exc

    if provider == "anthropic":
        from anthropic import Anthropic

        try:
            client = Anthropic(api_key=api_key, timeout=45.0)
            kwargs = {
                "model": model,
                "max_tokens": 2048,
                "system": system_prompt,
                "messages": messages,
            }
            if tools:
                kwargs["tools"] = [
                    {
                        "name": t["name"],
                        "description": t["description"],
                        "input_schema": t.get("parameters") or {"type": "object", "properties": {}},
                    }
                    for t in tools
                ]
            resp = client.messages.create(**kwargs)
            texts = []
            tool_calls = []
            for block in resp.content:
                if getattr(block, "type", "") == "text":
                    texts.append(block.text)
                elif getattr(block, "type", "") == "tool_use":
                    tool_calls.append({"id": block.id, "name": block.name, "arguments": dict(block.input or {})})
            usage = {
                "input_tokens": getattr(resp.usage, "input_tokens", 0),
                "output_tokens": getattr(resp.usage, "output_tokens", 0),
            } if getattr(resp, "usage", None) else {}
            return {
                "text": "\n".join(texts).strip(),
                "tool_calls": tool_calls,
                "usage": usage,
            }
        except Exception as exc:  # noqa: BLE001
            raise _map_provider_error("anthropic", exc) from exc

    raise AIProviderError(f"Unsupported provider: {provider}", 422)


def stream_chat(
    *,
    provider: str,
    api_key: str,
    model: str,
    system_prompt: str,
    messages: list[dict[str, str]],
) -> Iterator[str]:
    if provider == "openai":
        from openai import OpenAI

        try:
            client = OpenAI(api_key=api_key, timeout=60.0)
            stream = client.chat.completions.create(
                model=model,
                messages=[{"role": "system", "content": system_prompt}, *messages],
                temperature=0.3,
                stream=True,
            )
            for chunk in stream:
                delta = chunk.choices[0].delta.content if chunk.choices else None
                if delta:
                    yield delta
            return
        except Exception as exc:  # noqa: BLE001
            raise _map_provider_error("openai", exc) from exc

    if provider == "anthropic":
        from anthropic import Anthropic

        try:
            client = Anthropic(api_key=api_key, timeout=60.0)
            with client.messages.stream(
                model=model,
                max_tokens=2048,
                system=system_prompt,
                messages=messages,
            ) as stream:
                for text in stream.text_stream:
                    if text:
                        yield text
            return
        except Exception as exc:  # noqa: BLE001
            raise _map_provider_error("anthropic", exc) from exc

    raise AIProviderError(f"Unsupported provider: {provider}", 422)
