"""Routing engine: candidate ordering, fast pre-token fallback, and SSE orchestration."""

import asyncio
import json
import time
from typing import Any, AsyncIterator, Optional

import httpx

from app.database import (
    add_message,
    create_chat,
    get_chat,
    get_model,
    list_models,
    record_model_telemetry,
    update_chat_system_prompt,
)
from app.providers import ProviderError, get_provider


def select_candidates(
    models: list[dict[str, Any]],
    routing_mode: str,
    pinned_model_id: Optional[int] = None,
) -> list[dict[str, Any]]:
    """Order candidate models according to the chosen routing strategy."""
    if routing_mode == "pinned":
        if pinned_model_id is None:
            return []
        for m in models:
            if m["id"] == pinned_model_id:
                return [m]
        return []

    enabled = [m for m in models if m.get("is_enabled")]
    if routing_mode == "free_first":
        tier_rank = {"free": 0, "local": 1, "paid": 2}
        return sorted(
            enabled,
            key=lambda m: (tier_rank.get(m.get("tier", "paid"), 2), m["priority_order"]),
        )

    # Default: "priority"
    return sorted(enabled, key=lambda m: m["priority_order"])


def format_sse(event: str, payload: dict[str, Any]) -> str:
    """Serialize an SSE frame."""
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


async def stream_chat_with_fallback(
    *,
    chat_id: Optional[int],
    user_message: str,
    routing_mode: str,
    pinned_model_id: Optional[int],
    system_prompt: Optional[str],
    db_path: Optional[str] = None,
) -> AsyncIterator[str]:
    """Stream SSE events while failing over transparently before the first emitted token."""
    if chat_id is None:
        title = user_message.strip().splitlines()[0][:56] or "Yeni Sohbet"
        chat = create_chat(title=title, system_prompt=system_prompt, db_path=db_path)
        active_chat_id = int(chat["id"])
        active_system_prompt = chat["system_prompt"]
    else:
        existing_chat = get_chat(chat_id, db_path=db_path)
        if not existing_chat:
            yield format_sse(
                "error",
                {
                    "chat_id": chat_id,
                    "message": "Sohbet bulunamadı.",
                    "fallback_logs": [],
                },
            )
            return
        active_chat_id = int(existing_chat["id"])
        if system_prompt is not None and system_prompt.strip():
            updated = update_chat_system_prompt(
                active_chat_id, system_prompt.strip(), db_path=db_path
            )
            active_system_prompt = (
                updated["system_prompt"] if updated else existing_chat["system_prompt"]
            )
        else:
            active_system_prompt = existing_chat["system_prompt"]

    # Persist user message first so conversation history stays consistent
    add_message(active_chat_id, "user", user_message, db_path=db_path)
    chat_detail = get_chat(active_chat_id, db_path=db_path)
    history = [
        {"role": m["role"], "content": m["content"]}
        for m in (chat_detail["messages"] if chat_detail else [])
    ]

    all_models = list_models(mask_keys=False, db_path=db_path)
    if routing_mode == "pinned" and pinned_model_id is not None:
        pinned = get_model(pinned_model_id, mask_keys=False, db_path=db_path)
        candidates = [pinned] if pinned else []
    else:
        candidates = select_candidates(
            all_models, routing_mode=routing_mode, pinned_model_id=pinned_model_id
        )

    if not candidates:
        err_msg = (
            "Seçili sabit model bulunamadı."
            if routing_mode == "pinned"
            else "Etkinleştirilmiş model bulunamadı. Lütfen Model Sıralaması & API ayarlarından en az bir modeli etkinleştirin."
        )
        yield format_sse(
            "error",
            {
                "chat_id": active_chat_id,
                "message": err_msg,
                "fallback_logs": [],
            },
        )
        return

    fallback_logs: list[dict[str, Any]] = []
    timeout = httpx.Timeout(connect=8.0, read=60.0, write=15.0, pool=8.0)

    async with httpx.AsyncClient(timeout=timeout) as client:
        for candidate in candidates:
            model_pk = int(candidate["id"])
            display_name = candidate["display_name"]
            started = time.perf_counter()
            first_token_sent = False
            collected_chunks: list[str] = []

            try:
                provider = get_provider(candidate["provider_type"])
                stream = provider.stream_chat(
                    client=client,
                    model=candidate,
                    messages=history,
                    system_prompt=active_system_prompt,
                )

                async for chunk in stream:
                    if not chunk:
                        continue
                    if not first_token_sent:
                        first_token_sent = True
                        yield format_sse(
                            "meta",
                            {
                                "chat_id": active_chat_id,
                                "model_used": display_name,
                                "model_db_id": model_pk,
                                "fallback_logs": fallback_logs,
                            },
                        )
                    collected_chunks.append(chunk)
                    yield format_sse("token", {"text": chunk})

                if not first_token_sent:
                    raise ProviderError(
                        reason="Model yanıt üretemeden akışı kapattı",
                        status_code=502,
                    )

                latency_ms = max(1, int((time.perf_counter() - started) * 1000))
                full_content = "".join(collected_chunks)
                record_model_telemetry(
                    model_pk, success=True, latency_ms=latency_ms, db_path=db_path
                )
                saved_msg = add_message(
                    active_chat_id,
                    "assistant",
                    full_content,
                    model_used=display_name,
                    latency_ms=latency_ms,
                    fallback_logs=fallback_logs,
                    db_path=db_path,
                )
                yield format_sse(
                    "done",
                    {
                        "chat_id": active_chat_id,
                        "message_id": saved_msg["id"],
                        "model_used": display_name,
                        "latency_ms": latency_ms,
                        "fallback_logs": fallback_logs,
                    },
                )
                return

            except asyncio.CancelledError:
                if first_token_sent and collected_chunks:
                    latency_ms = max(1, int((time.perf_counter() - started) * 1000))
                    add_message(
                        active_chat_id,
                        "assistant",
                        "".join(collected_chunks),
                        model_used=display_name,
                        latency_ms=latency_ms,
                        fallback_logs=fallback_logs,
                        db_path=db_path,
                    )
                raise

            except ProviderError as exc:
                latency_ms = max(1, int((time.perf_counter() - started) * 1000))
                record_model_telemetry(
                    model_pk, success=False, latency_ms=latency_ms, db_path=db_path
                )
                if first_token_sent:
                    partial = "".join(collected_chunks)
                    if partial:
                        add_message(
                            active_chat_id,
                            "assistant",
                            partial,
                            model_used=display_name,
                            latency_ms=latency_ms,
                            fallback_logs=fallback_logs,
                            db_path=db_path,
                        )
                    yield format_sse(
                        "error",
                        {
                            "chat_id": active_chat_id,
                            "message": f"{display_name} yanıt sırasında kesildi: {exc.reason}",
                            "fallback_logs": fallback_logs,
                        },
                    )
                    return

                fallback_logs.append(
                    {
                        "model_id": model_pk,
                        "display_name": display_name,
                        "reason": exc.reason,
                        "status_code": exc.status_code,
                    }
                )
                continue

            except httpx.TimeoutException:
                latency_ms = max(1, int((time.perf_counter() - started) * 1000))
                record_model_telemetry(
                    model_pk, success=False, latency_ms=latency_ms, db_path=db_path
                )
                if first_token_sent:
                    yield format_sse(
                        "error",
                        {
                            "chat_id": active_chat_id,
                            "message": f"{display_name} zaman aşımına uğradı.",
                            "fallback_logs": fallback_logs,
                        },
                    )
                    return
                fallback_logs.append(
                    {
                        "model_id": model_pk,
                        "display_name": display_name,
                        "reason": "Bağlantı zaman aşımı (Timeout)",
                        "status_code": 504,
                    }
                )
                continue

            except httpx.RequestError as exc:
                latency_ms = max(1, int((time.perf_counter() - started) * 1000))
                record_model_telemetry(
                    model_pk, success=False, latency_ms=latency_ms, db_path=db_path
                )
                if first_token_sent:
                    yield format_sse(
                        "error",
                        {
                            "chat_id": active_chat_id,
                            "message": f"{display_name} ağ hatası nedeniyle durdu.",
                            "fallback_logs": fallback_logs,
                        },
                    )
                    return
                fallback_logs.append(
                    {
                        "model_id": model_pk,
                        "display_name": display_name,
                        "reason": f"Ağ hatası ({type(exc).__name__})",
                        "status_code": 503,
                    }
                )
                continue

            except Exception as exc:
                latency_ms = max(1, int((time.perf_counter() - started) * 1000))
                record_model_telemetry(
                    model_pk, success=False, latency_ms=latency_ms, db_path=db_path
                )
                if first_token_sent:
                    yield format_sse(
                        "error",
                        {
                            "chat_id": active_chat_id,
                            "message": f"Beklenmeyen akış hatası: {str(exc)[:140]}",
                            "fallback_logs": fallback_logs,
                        },
                    )
                    return
                fallback_logs.append(
                    {
                        "model_id": model_pk,
                        "display_name": display_name,
                        "reason": f"Beklenmeyen hata: {str(exc)[:120]}",
                        "status_code": 500,
                    }
                )
                continue

    yield format_sse(
        "error",
        {
            "chat_id": active_chat_id,
            "message": "Tüm aday modeller başarısız oldu. Lütfen API anahtarlarınızı veya model ayarlarınızı kontrol edin.",
            "fallback_logs": fallback_logs,
        },
    )
