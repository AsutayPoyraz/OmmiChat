"""Google Gemini REST & SSE (:streamGenerateContent) provider adapter with multimodal and generationConfig support."""

import json
from typing import Any, AsyncIterator, Optional

import httpx

from app.providers.base import (
    BaseProvider,
    ProviderError,
    extract_error_detail,
    require_api_key,
    resolve_gen_params,
)


def _strip_data_url_prefix(data: str) -> str:
    if data.startswith("data:") and "," in data:
        return data.split(",", 1)[1]
    return data


class GeminiProvider(BaseProvider):
    async def stream_chat(
        self,
        client: httpx.AsyncClient,
        model: dict[str, Any],
        messages: list[dict[str, Any]],
        system_prompt: str,
        gen_params: Optional[dict[str, Any]] = None,
    ) -> AsyncIterator[str]:
        api_key = require_api_key(model)
        base_url = model["base_url"].rstrip("/")
        model_id = model["model_id"]
        url = f"{base_url}/models/{model_id}:streamGenerateContent?alt=sse"

        contents: list[dict[str, Any]] = []
        for msg in messages:
            role = "model" if msg["role"] == "assistant" else "user"
            parts: list[dict[str, Any]] = []
            text_chunks: list[str] = []

            for att in msg.get("attachments") or []:
                if att.get("kind") == "image" and att.get("data"):
                    parts.append(
                        {
                            "inlineData": {
                                "mimeType": att.get("mime_type", "image/png"),
                                "data": _strip_data_url_prefix(att["data"]),
                            }
                        }
                    )
                elif att.get("kind") == "text" and att.get("data"):
                    text_chunks.append(
                        f"--- Ek Dosya: {att.get('name', 'dosya')} ---\n{att['data']}\n---"
                    )

            combined_text = "\n\n".join(text_chunks + [str(msg.get("content") or "")])
            if combined_text.strip():
                parts.append({"text": combined_text})

            if parts:
                contents.append({"role": role, "parts": parts})

        temperature, max_tokens, top_p = resolve_gen_params(model, gen_params)
        payload: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": max_tokens,
                "topP": top_p,
            },
        }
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
                        if part.get("thought"):
                            continue
                        text = part.get("text")
                        if text:
                            yield text
