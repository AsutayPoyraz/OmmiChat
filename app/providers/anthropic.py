"""Anthropic Claude Messages & SSE provider adapter."""

import json
from typing import Any, AsyncIterator

import httpx

from app.providers.base import (
    BaseProvider,
    ProviderError,
    extract_error_detail,
    require_api_key,
)


class AnthropicProvider(BaseProvider):
    async def stream_chat(
        self,
        client: httpx.AsyncClient,
        model: dict[str, Any],
        messages: list[dict[str, str]],
        system_prompt: str,
    ) -> AsyncIterator[str]:
        api_key = require_api_key(model)
        base_url = model["base_url"].rstrip("/")
        url = f"{base_url}/messages"

        formatted_messages = [
            {
                "role": "assistant" if m["role"] == "assistant" else "user",
                "content": m["content"],
            }
            for m in messages
        ]

        payload: dict[str, Any] = {
            "model": model["model_id"],
            "max_tokens": 4096,
            "stream": True,
            "messages": formatted_messages,
        }
        if system_prompt.strip():
            payload["system"] = system_prompt.strip()

        headers = {
            "Content-Type": "application/json",
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
        }

        async with client.stream("POST", url, json=payload, headers=headers) as resp:
            if resp.status_code >= 400:
                body = await resp.aread()
                raise ProviderError(
                    reason=extract_error_detail(body, resp.status_code),
                    status_code=resp.status_code,
                )

            async for raw_line in resp.aiter_lines():
                line = raw_line.strip()
                if not line or not line.startswith("data:"):
                    continue
                data_str = line[5:].strip()
                if not data_str:
                    continue
                try:
                    event = json.loads(data_str)
                except json.JSONDecodeError:
                    continue

                event_type = event.get("type")
                if event_type == "error":
                    err = event.get("error") or {}
                    raise ProviderError(
                        reason=err.get("message") or "Anthropic stream hatası",
                        status_code=None,
                    )
                if event_type == "content_block_delta":
                    delta = event.get("delta") or {}
                    if delta.get("type") == "text_delta":
                        text = delta.get("text")
                        if text:
                            yield text
                elif event_type == "message_stop":
                    break
