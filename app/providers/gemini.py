"""Google Gemini REST & SSE (:streamGenerateContent) provider adapter."""

import json
from typing import Any, AsyncIterator

import httpx

from app.providers.base import (
    BaseProvider,
    ProviderError,
    extract_error_detail,
    require_api_key,
)


class GeminiProvider(BaseProvider):
    async def stream_chat(
        self,
        client: httpx.AsyncClient,
        model: dict[str, Any],
        messages: list[dict[str, str]],
        system_prompt: str,
    ) -> AsyncIterator[str]:
        api_key = require_api_key(model)
        base_url = model["base_url"].rstrip("/")
        model_id = model["model_id"]
        url = f"{base_url}/models/{model_id}:streamGenerateContent?alt=sse"

        contents: list[dict[str, Any]] = []
        for msg in messages:
            role = "model" if msg["role"] == "assistant" else "user"
            contents.append(
                {
                    "role": role,
                    "parts": [{"text": msg["content"]}],
                }
            )

        payload: dict[str, Any] = {"contents": contents}
        if system_prompt.strip():
            payload["systemInstruction"] = {
                "parts": [{"text": system_prompt.strip()}]
            }

        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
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
                if not data_str or data_str == "[DONE]":
                    continue
                try:
                    event = json.loads(data_str)
                except json.JSONDecodeError:
                    continue

                if "error" in event and isinstance(event["error"], dict):
                    msg = event["error"].get("message") or "Gemini stream hatası"
                    code = event["error"].get("code")
                    raise ProviderError(reason=str(msg), status_code=code)

                for candidate in event.get("candidates") or []:
                    content = candidate.get("content") or {}
                    for part in content.get("parts") or []:
                        text = part.get("text")
                        if text:
                            yield text
