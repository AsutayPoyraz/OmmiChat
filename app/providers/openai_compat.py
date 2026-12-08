"""Unified OpenAI-compatible SSE adapter with multimodal attachments and generation parameters."""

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


class OpenAICompatProvider(BaseProvider):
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
        url = base_url if base_url.endswith("/chat/completions") else f"{base_url}/chat/completions"

        formatted_messages: list[dict[str, Any]] = []
        if system_prompt.strip():
            formatted_messages.append(
                {"role": "system", "content": system_prompt.strip()}
            )

        for msg in messages:
            role = "assistant" if msg["role"] == "assistant" else "user"
            attachments = msg.get("attachments") or []
            image_parts: list[dict[str, Any]] = []
            text_chunks: list[str] = []

            for att in attachments:
                if att.get("kind") == "image" and att.get("data"):
                    raw_data = att["data"]
                    if not raw_data.startswith("data:"):
                        mime = att.get("mime_type", "image/png")
                        raw_data = f"data:{mime};base64,{raw_data}"
                    image_parts.append(
                        {"type": "image_url", "image_url": {"url": raw_data}}
                    )
                elif att.get("kind") == "text" and att.get("data"):
                    text_chunks.append(
                        f"--- Ek Dosya: {att.get('name', 'dosya')} ---\n{att['data']}\n---"
                    )

            combined_text = "\n\n".join(text_chunks + [str(msg.get("content") or "")])
            if image_parts:
                content_val: Any = [{"type": "text", "text": combined_text}] + image_parts
            else:
                content_val = combined_text

            formatted_messages.append({"role": role, "content": content_val})

        temperature, max_tokens, top_p = resolve_gen_params(model, gen_params)
        is_openai_reasoning = "api.openai.com" in base_url and model["model_id"].startswith(
            ("o1", "o3", "o4", "gpt-5")
        )
        payload: dict[str, Any] = {
            "model": model["model_id"],
            "messages": formatted_messages,
            "stream": True,
        }
        if is_openai_reasoning:
            payload["max_completion_tokens"] = max_tokens
        else:
            payload["temperature"] = temperature
            payload["max_tokens"] = max_tokens
            payload["top_p"] = top_p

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
