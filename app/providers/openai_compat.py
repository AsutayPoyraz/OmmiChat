"""Unified OpenAI-compatible SSE adapter (OpenAI, Groq, NVIDIA NIM, OpenRouter, Cerebras, DeepSeek, Mistral, Ollama, LM Studio)."""

import json
from typing import Any, AsyncIterator

import httpx

from app.providers.base import (
    BaseProvider,
    ProviderError,
    extract_error_detail,
    require_api_key,
)


class OpenAICompatProvider(BaseProvider):
    async def stream_chat(
        self,
        client: httpx.AsyncClient,
        model: dict[str, Any],
        messages: list[dict[str, str]],
        system_prompt: str,
    ) -> AsyncIterator[str]:
        api_key = require_api_key(model)
        base_url = model["base_url"].rstrip("/")
        url = f"{base_url}/chat/completions"

        formatted_messages: list[dict[str, str]] = []
        if system_prompt.strip():
            formatted_messages.append(
                {"role": "system", "content": system_prompt.strip()}
            )
        for msg in messages:
            formatted_messages.append(
                {
                    "role": "assistant" if msg["role"] == "assistant" else "user",
                    "content": msg["content"],
                }
            )

        payload: dict[str, Any] = {
            "model": model["model_id"],
            "messages": formatted_messages,
            "stream": True,
        }

        headers: dict[str, str] = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        if "openrouter.ai" in base_url:
            headers["HTTP-Referer"] = "https://github.com/omnichat"
            headers["X-Title"] = "OmniChat"

        async with client.stream("POST", url, json=payload, headers=headers) as resp:
            if resp.status_code >= 400:
                body = await resp.aread()
                raise ProviderError(
                    reason=extract_error_detail(body, resp.status_code),
                    status_code=resp.status_code,
                )

            content_type = resp.headers.get("content-type", "").lower()
            if "application/json" in content_type:
                body = await resp.aread()
                try:
                    data = json.loads(body.decode("utf-8", errors="replace"))
                    choices = data.get("choices") or []
                    if choices:
                        text = (choices[0].get("message") or {}).get("content") or ""
                        if text:
                            yield text
                            return
                except json.JSONDecodeError:
                    pass
                raise ProviderError(
                    reason="Beklenen akış formatı alınamadı.",
                    status_code=resp.status_code,
                )

            async for raw_line in resp.aiter_lines():
                line = raw_line.strip()
                if not line or not line.startswith("data:"):
                    continue
                data_str = line[5:].strip()
                if data_str == "[DONE]":
                    break
                try:
                    event = json.loads(data_str)
                except json.JSONDecodeError:
                    continue

                if "error" in event and event["error"]:
                    err = event["error"]
                    msg = (
                        err.get("message")
                        if isinstance(err, dict)
                        else str(err)
                    )
                    raise ProviderError(
                        reason=msg or "OpenAI-uyumlu akış hatası",
                        status_code=None,
                    )

                choices = event.get("choices") or []
                if not choices:
                    continue
                delta = choices[0].get("delta") or {}
                text = delta.get("content")
                if text:
                    yield text
