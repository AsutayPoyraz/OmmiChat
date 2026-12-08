"""Anthropic Claude Messages & SSE provider adapter with multimodal and parameter support."""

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


class AnthropicProvider(BaseProvider):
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
        url = base_url if base_url.endswith("/messages") else f"{base_url}/messages"

        formatted_messages: list[dict[str, Any]] = []
        for m in messages:
            role = "assistant" if m["role"] == "assistant" else "user"
            attachments = m.get("attachments") or []
            if not attachments:
                formatted_messages.append({"role": role, "content": m["content"]})
                continue

            blocks: list[dict[str, Any]] = []
            text_chunks: list[str] = []
            for att in attachments:
                if att.get("kind") == "image" and att.get("data"):
                    blocks.append(
                        {
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": att.get("mime_type", "image/png"),
                                "data": _strip_data_url_prefix(att["data"]),
                            },
                        }
                    )
                elif att.get("kind") == "text" and att.get("data"):
                    text_chunks.append(
                        f"--- Ek Dosya: {att.get('name', 'dosya')} ---\n{att['data']}\n---"
                    )
            combined_text = "\n\n".join(text_chunks + [str(m.get("content") or "")])
            if combined_text.strip():
                blocks.append({"type": "text", "text": combined_text})
            formatted_messages.append({"role": role, "content": blocks})

        temperature, max_tokens, top_p = resolve_gen_params(model, gen_params)
        payload: dict[str, Any] = {
            "model": model["model_id"],
            "max_tokens": max_tokens,
            "stream": True,
            "messages": formatted_messages,
        }
        if top_p < 1.0 and temperature == 0.7:
            payload["top_p"] = top_p
        else:
            payload["temperature"] = temperature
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
