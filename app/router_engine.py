"""Routing engine: candidate ordering, 429 cooldowns, pre-token fallback, Arena concurrency, and OpenAI v1 proxy."""

import asyncio
import json
import time
from typing import Any, AsyncIterator, Optional
import uuid

import httpx

from app.database import (
    DEFAULT_SYSTEM_PROMPT,
    add_message,
    create_chat,
    get_chat,
    get_model,
    list_models,
    prepare_message_regeneration,
    record_model_telemetry,
    set_model_cooldown,
    update_chat_system_prompt,
)
from app.providers import ProviderError, get_provider


def estimate_tokens(text: str) -> int:
    """Fast heuristic token estimator (~4 chars/token) for telemetry."""
    if not text:
        return 0
    return max(1, (len(text) + 3) // 4)


def estimate_prompt_tokens(
    system_prompt: str, messages: list[dict[str, Any]]
) -> int:
    parts = [system_prompt]
    for message in messages:
        parts.append(str(message.get("content") or ""))
        for attachment in message.get("attachments") or []:
            if attachment.get("kind") == "text":
                parts.append(str(attachment.get("data") or ""))
            elif attachment.get("kind") == "image":
                parts.append(str(attachment.get("name") or "image"))
    return estimate_tokens("\n".join(parts))


def estimate_cost_usd(
    model: dict[str, Any], prompt_tokens: int, completion_tokens: int
) -> float:
    prompt_rate = float(model.get("input_cost_per_million") or 0.0)
    completion_rate = float(model.get("output_cost_per_million") or 0.0)
    return (
        prompt_tokens * prompt_rate + completion_tokens * completion_rate
    ) / 1_000_000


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

    return sorted(enabled, key=lambda m: m["priority_order"])


def partition_candidates_with_cooldown(
    models: list[dict[str, Any]],
    routing_mode: str,
    pinned_model_id: Optional[int] = None,
    now: Optional[float] = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Filter out models currently in 429 rate-limit cooldown (unless pinned)."""
    ordered = select_candidates(models, routing_mode, pinned_model_id=pinned_model_id)
    if routing_mode == "pinned":
        return ordered, []

    current_ts = now if now is not None else time.time()
    active: list[dict[str, Any]] = []
    skipped_logs: list[dict[str, Any]] = []
    for m in ordered:
        cd_until = float(m.get("cooldown_until") or 0.0)
        if cd_until > current_ts:
            remaining = max(1, int(cd_until - current_ts))
            skipped_logs.append(
                {
                    "model_id": int(m["id"]),
                    "display_name": m["display_name"],
                    "reason": f"Kota soğuma süresi aktif ({remaining} sn kaldı)",
                    "status_code": 429,
                }
            )
        else:
            active.append(m)
    return active, skipped_logs


def format_sse(event: str, payload: dict[str, Any]) -> str:
    """Serialize a named SSE frame."""
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


def _build_history_payload(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "role": m["role"],
            "content": m["content"],
            "attachments": m.get("attachments") or [],
        }
        for m in messages
    ]


async def _stream_candidates_loop(
    *,
    active_chat_id: int,
    history: list[dict[str, Any]],
    active_system_prompt: str,
    routing_mode: str,
    pinned_model_id: Optional[int],
    gen_params: Optional[dict[str, Any]] = None,
    db_path: Optional[str] = None,
) -> AsyncIterator[str]:
    all_models = list_models(mask_keys=False, db_path=db_path)
    if routing_mode == "pinned" and pinned_model_id is not None:
        pinned = get_model(pinned_model_id, mask_keys=False, db_path=db_path)
        candidates = [pinned] if pinned else []
        fallback_logs: list[dict[str, Any]] = []
    else:
        candidates, fallback_logs = partition_candidates_with_cooldown(
            all_models, routing_mode=routing_mode, pinned_model_id=pinned_model_id
        )

    if not candidates:
        if fallback_logs:
            err_msg = "Uygun tüm modeller geçici kota soğuma süresinde (429). Kısa süre bekleyin veya soğumayı sıfırlayın."
        elif routing_mode == "pinned":
            err_msg = "Seçili sabit model bulunamadı."
        else:
            err_msg = "Etkinleştirilmiş model bulunamadı. Lütfen Model Sıralaması & API ayarlarından en az bir modeli etkinleştirin."
        yield format_sse(
            "error",
            {
                "chat_id": active_chat_id,
                "message": err_msg,
                "fallback_logs": fallback_logs,
            },
        )
        return

    timeout = httpx.Timeout(connect=8.0, read=60.0, write=15.0, pool=8.0)
    prompt_token_count = estimate_prompt_tokens(active_system_prompt, history)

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
                    gen_params=gen_params,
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
                token_count = estimate_tokens(full_content)
                estimated_cost = estimate_cost_usd(
                    candidate, prompt_token_count, token_count
                )
                record_model_telemetry(
                    model_pk,
                    success=True,
                    latency_ms=latency_ms,
                    tokens=token_count,
                    prompt_tokens=prompt_token_count,
                    db_path=db_path,
                )
                saved_msg = add_message(
                    active_chat_id,
                    "assistant",
                    full_content,
                    model_used=display_name,
                    latency_ms=latency_ms,
                    fallback_logs=fallback_logs,
                    token_count=token_count,
                    prompt_token_count=prompt_token_count,
                    estimated_cost_usd=estimated_cost,
                    db_path=db_path,
                )
                yield format_sse(
                    "done",
                    {
                        "chat_id": active_chat_id,
                        "message_id": saved_msg["id"],
                        "model_used": display_name,
                        "latency_ms": latency_ms,
                        "token_count": token_count,
                        "estimated_cost_usd": estimated_cost,
                        "fallback_logs": fallback_logs,
                    },
                )
                return

            except asyncio.CancelledError:
                if first_token_sent and collected_chunks:
                    latency_ms = max(1, int((time.perf_counter() - started) * 1000))
                    partial = "".join(collected_chunks)
                    add_message(
                        active_chat_id,
                        "assistant",
                        partial,
                        model_used=display_name,
                        latency_ms=latency_ms,
                        fallback_logs=fallback_logs,
                        token_count=estimate_tokens(partial),
                        prompt_token_count=prompt_token_count,
                        estimated_cost_usd=estimate_cost_usd(
                            candidate,
                            prompt_token_count,
                            estimate_tokens(partial),
                        ),
                        db_path=db_path,
                    )
                raise

            except ProviderError as exc:
                latency_ms = max(1, int((time.perf_counter() - started) * 1000))
                record_model_telemetry(
                    model_pk,
                    success=False,
                    latency_ms=latency_ms,
                    tokens=estimate_tokens("".join(collected_chunks)),
                    prompt_tokens=prompt_token_count if first_token_sent else 0,
                    db_path=db_path,
                )
                if exc.status_code == 429:
                    set_model_cooldown(model_pk, seconds=60, db_path=db_path)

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
                            token_count=estimate_tokens(partial),
                            prompt_token_count=prompt_token_count,
                            estimated_cost_usd=estimate_cost_usd(
                                candidate,
                                prompt_token_count,
                                estimate_tokens(partial),
                            ),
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
                    model_pk,
                    success=False,
                    latency_ms=latency_ms,
                    tokens=estimate_tokens("".join(collected_chunks))
                    if first_token_sent
                    else 0,
                    prompt_tokens=prompt_token_count if first_token_sent else 0,
                    db_path=db_path,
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
                    model_pk,
                    success=False,
                    latency_ms=latency_ms,
                    tokens=estimate_tokens("".join(collected_chunks))
                    if first_token_sent
                    else 0,
                    prompt_tokens=prompt_token_count if first_token_sent else 0,
                    db_path=db_path,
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
                    model_pk,
                    success=False,
                    latency_ms=latency_ms,
                    tokens=estimate_tokens("".join(collected_chunks))
                    if first_token_sent
                    else 0,
                    prompt_tokens=prompt_token_count if first_token_sent else 0,
                    db_path=db_path,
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


async def stream_chat_with_fallback(
    *,
    chat_id: Optional[int],
    user_message: str,
    routing_mode: str,
    pinned_model_id: Optional[int],
    system_prompt: Optional[str],
    attachments: Optional[list[dict[str, Any]]] = None,
    gen_params: Optional[dict[str, Any]] = None,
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

    user_msg = add_message(
        active_chat_id,
        "user",
        user_message,
        attachments=attachments,
        db_path=db_path,
    )
    yield format_sse(
        "chat_created",
        {
            "chat_id": active_chat_id,
            "user_message_id": user_msg["id"],
        },
    )
    chat_detail = get_chat(active_chat_id, db_path=db_path)
    history = _build_history_payload(chat_detail["messages"] if chat_detail else [])

    async for frame in _stream_candidates_loop(
        active_chat_id=active_chat_id,
        history=history,
        active_system_prompt=active_system_prompt,
        routing_mode=routing_mode,
        pinned_model_id=pinned_model_id,
        gen_params=gen_params,
        db_path=db_path,
    ):
        yield frame


async def stream_regenerate_chat(
    *,
    chat_id: int,
    message_id: int,
    routing_mode: str,
    pinned_model_id: Optional[int],
    system_prompt: Optional[str],
    new_content: Optional[str] = None,
    gen_params: Optional[dict[str, Any]] = None,
    db_path: Optional[str] = None,
) -> AsyncIterator[str]:
    """Regenerate an assistant reply or re-run after editing a user message."""
    updated_chat = prepare_message_regeneration(
        chat_id, message_id, new_content=new_content, db_path=db_path
    )
    if not updated_chat:
        yield format_sse(
            "error",
            {
                "chat_id": chat_id,
                "message": "Sohbet veya mesaj bulunamadı.",
                "fallback_logs": [],
            },
        )
        return

    if system_prompt is not None and system_prompt.strip():
        updated = update_chat_system_prompt(
            chat_id, system_prompt.strip(), db_path=db_path
        )
        active_system_prompt = (
            updated["system_prompt"] if updated else updated_chat["system_prompt"]
        )
    else:
        active_system_prompt = updated_chat["system_prompt"]

    history = _build_history_payload(updated_chat["messages"])
    if not history:
        yield format_sse(
            "error",
            {
                "chat_id": chat_id,
                "message": "Yeniden üretilecek kullanıcı mesajı bulunamadı.",
                "fallback_logs": [],
            },
        )
        return

    async for frame in _stream_candidates_loop(
        active_chat_id=chat_id,
        history=history,
        active_system_prompt=active_system_prompt,
        routing_mode=routing_mode,
        pinned_model_id=pinned_model_id,
        gen_params=gen_params,
        db_path=db_path,
    ):
        yield frame


async def stream_arena_comparison(
    *,
    user_message: str,
    model_ids: list[int],
    system_prompt: Optional[str],
    attachments: Optional[list[dict[str, Any]]] = None,
    gen_params: Optional[dict[str, Any]] = None,
    db_path: Optional[str] = None,
) -> AsyncIterator[str]:
    """Run 2-4 selected models concurrently and multiplex tagged SSE chunks."""
    selected_models: list[dict[str, Any]] = []
    seen: set[int] = set()
    for mid in model_ids:
        if mid in seen:
            continue
        seen.add(mid)
        m = get_model(mid, mask_keys=False, db_path=db_path)
        if m:
            selected_models.append(m)

    if len(selected_models) < 2:
        yield format_sse(
            "arena_error_global",
            {"message": "Kıyaslama için en az 2 geçerli model seçilmelidir."},
        )
        return

    active_sys = (system_prompt or "").strip() or DEFAULT_SYSTEM_PROMPT
    history = [
        {
            "role": "user",
            "content": user_message,
            "attachments": attachments or [],
        }
    ]
    prompt_token_count = estimate_prompt_tokens(active_sys, history)

    yield format_sse(
        "arena_start",
        {
            "models": [
                {
                    "model_id": int(m["id"]),
                    "display_name": m["display_name"],
                    "tier": m["tier"],
                }
                for m in selected_models
            ]
        },
    )

    queue: asyncio.Queue[Optional[str]] = asyncio.Queue()
    timeout = httpx.Timeout(connect=8.0, read=60.0, write=15.0, pool=8.0)

    async with httpx.AsyncClient(timeout=timeout) as client:
        async def run_one(model: dict[str, Any]) -> None:
            model_pk = int(model["id"])
            display_name = model["display_name"]
            started = time.perf_counter()
            collected: list[str] = []
            try:
                provider = get_provider(model["provider_type"])
                await queue.put(
                    format_sse(
                        "arena_meta",
                        {"model_id": model_pk, "display_name": display_name},
                    )
                )
                async for chunk in provider.stream_chat(
                    client=client,
                    model=model,
                    messages=history,
                    system_prompt=active_sys,
                    gen_params=gen_params,
                ):
                    if not chunk:
                        continue
                    collected.append(chunk)
                    await queue.put(
                        format_sse(
                            "arena_token",
                            {"model_id": model_pk, "text": chunk},
                        )
                    )
                if not collected:
                    raise ProviderError(
                        reason="Model boş yanıt döndürdü",
                        status_code=502,
                    )
                latency_ms = max(1, int((time.perf_counter() - started) * 1000))
                full_text = "".join(collected)
                tokens = estimate_tokens(full_text)
                estimated_cost = estimate_cost_usd(
                    model, prompt_token_count, tokens
                )
                record_model_telemetry(
                    model_pk,
                    success=True,
                    latency_ms=latency_ms,
                    tokens=tokens,
                    prompt_tokens=prompt_token_count,
                    db_path=db_path,
                )
                await queue.put(
                    format_sse(
                        "arena_done",
                        {
                            "model_id": model_pk,
                            "display_name": display_name,
                            "latency_ms": latency_ms,
                            "token_count": tokens,
                            "estimated_cost_usd": estimated_cost,
                        },
                    )
                )
            except ProviderError as exc:
                latency_ms = max(1, int((time.perf_counter() - started) * 1000))
                record_model_telemetry(
                    model_pk,
                    success=False,
                    latency_ms=latency_ms,
                    tokens=estimate_tokens("".join(collected)) if collected else 0,
                    prompt_tokens=prompt_token_count if collected else 0,
                    db_path=db_path,
                )
                if exc.status_code == 429:
                    set_model_cooldown(model_pk, seconds=60, db_path=db_path)
                await queue.put(
                    format_sse(
                        "arena_error",
                        {
                            "model_id": model_pk,
                            "display_name": display_name,
                            "reason": exc.reason,
                            "status_code": exc.status_code,
                            "latency_ms": latency_ms,
                        },
                    )
                )
            except httpx.TimeoutException:
                latency_ms = max(1, int((time.perf_counter() - started) * 1000))
                record_model_telemetry(
                    model_pk,
                    success=False,
                    latency_ms=latency_ms,
                    tokens=estimate_tokens("".join(collected)) if collected else 0,
                    prompt_tokens=prompt_token_count if collected else 0,
                    db_path=db_path,
                )
                await queue.put(
                    format_sse(
                        "arena_error",
                        {
                            "model_id": model_pk,
                            "display_name": display_name,
                            "reason": "Bağlantı zaman aşımı (Timeout)",
                            "status_code": 504,
                            "latency_ms": latency_ms,
                        },
                    )
                )
            except Exception as exc:
                latency_ms = max(1, int((time.perf_counter() - started) * 1000))
                record_model_telemetry(
                    model_pk,
                    success=False,
                    latency_ms=latency_ms,
                    tokens=estimate_tokens("".join(collected)) if collected else 0,
                    prompt_tokens=prompt_token_count if collected else 0,
                    db_path=db_path,
                )
                await queue.put(
                    format_sse(
                        "arena_error",
                        {
                            "model_id": model_pk,
                            "display_name": display_name,
                            "reason": str(exc)[:140],
                            "status_code": 500,
                            "latency_ms": latency_ms,
                        },
                    )
                )

        tasks = [asyncio.create_task(run_one(m)) for m in selected_models]

        async def sentinel() -> None:
            await asyncio.gather(*tasks, return_exceptions=True)
            await queue.put(None)

        watcher = asyncio.create_task(sentinel())
        try:
            while True:
                item = await queue.get()
                if item is None:
                    break
                yield item
            yield format_sse("arena_complete", {"ok": True})
        except asyncio.CancelledError:
            for t in tasks:
                t.cancel()
            watcher.cancel()
            raise


# =========================================================================
# OpenAI-Compatible Local Proxy (/v1/chat/completions)
# =========================================================================


def _parse_openai_messages(
    raw_messages: list[dict[str, Any]],
) -> tuple[str, list[dict[str, Any]]]:
    sys_parts: list[str] = []
    chat_msgs: list[dict[str, Any]] = []

    for msg in raw_messages:
        role = (msg.get("role") or "user").lower()
        content = msg.get("content")
        attachments: list[dict[str, Any]] = []
        text_parts: list[str] = []

        if isinstance(content, list):
            for part in content:
                if not isinstance(part, dict):
                    continue
                if part.get("type") == "text":
                    text_parts.append(str(part.get("text") or ""))
                elif part.get("type") == "image_url":
                    img_url = (part.get("image_url") or {}).get("url") or ""
                    if img_url.startswith("data:image/"):
                        mime = img_url.split(";", 1)[0][5:]
                        attachments.append(
                            {
                                "name": "image",
                                "mime_type": mime,
                                "kind": "image",
                                "data": img_url,
                            }
                        )
            text_val = "\n".join(text_parts)
        else:
            text_val = str(content or "")

        if role == "system":
            if text_val.strip():
                sys_parts.append(text_val.strip())
        else:
            chat_msgs.append(
                {
                    "role": "assistant" if role == "assistant" else "user",
                    "content": text_val,
                    "attachments": attachments,
                }
            )

    return "\n\n".join(sys_parts), chat_msgs


def _resolve_proxy_candidates(
    model_arg: str, db_path: Optional[str] = None
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    all_models = list_models(mask_keys=False, db_path=db_path)
    cleaned = (model_arg or "priority").strip()
    lower = cleaned.lower()

    if lower in ("auto", "priority", "omnichat", "default"):
        return partition_candidates_with_cooldown(all_models, "priority")
    if lower in ("free", "free_first"):
        return partition_candidates_with_cooldown(all_models, "free_first")

    matches = [
        m
        for m in all_models
        if m["model_id"] == cleaned or m["display_name"] == cleaned
    ]
    if matches:
        matches.sort(key=lambda m: (0 if m.get("is_enabled") else 1, m["priority_order"]))
        return [matches[0]], []
    return partition_candidates_with_cooldown(all_models, "priority")


async def stream_openai_proxy_completion(
    *,
    model_arg: str,
    raw_messages: list[dict[str, Any]],
    gen_params: Optional[dict[str, Any]] = None,
    db_path: Optional[str] = None,
) -> AsyncIterator[str]:
    """Stream OpenAI-compatible SSE chunks for /v1/chat/completions."""
    system_prompt, history = _parse_openai_messages(raw_messages)
    prompt_tokens = estimate_prompt_tokens(system_prompt, history)
    candidates, _ = _resolve_proxy_candidates(model_arg, db_path=db_path)
    completion_id = f"chatcmpl-{uuid.uuid4().hex[:18]}"
    created = int(time.time())

    if not candidates:
        err = {"error": {"message": "No available OmniChat models configured.", "type": "server_error"}}
        yield f"data: {json.dumps(err)}\n\n"
        yield "data: [DONE]\n\n"
        return

    timeout = httpx.Timeout(connect=8.0, read=60.0, write=15.0, pool=8.0)
    last_error = "All candidate models failed."

    async with httpx.AsyncClient(timeout=timeout) as client:
        for candidate in candidates:
            model_pk = int(candidate["id"])
            started = time.perf_counter()
            emitted_any = False
            collected: list[str] = []
            try:
                provider = get_provider(candidate["provider_type"])
                async for chunk in provider.stream_chat(
                    client=client,
                    model=candidate,
                    messages=history,
                    system_prompt=system_prompt,
                    gen_params=gen_params,
                ):
                    if not chunk:
                        continue
                    emitted_any = True
                    collected.append(chunk)
                    frame = {
                        "id": completion_id,
                        "object": "chat.completion.chunk",
                        "created": created,
                        "model": candidate["model_id"],
                        "choices": [
                            {
                                "index": 0,
                                "delta": {"content": chunk},
                                "finish_reason": None,
                            }
                        ],
                    }
                    yield f"data: {json.dumps(frame, ensure_ascii=False)}\n\n"

                if not emitted_any:
                    raise ProviderError(reason="Empty stream", status_code=502)

                latency_ms = max(1, int((time.perf_counter() - started) * 1000))
                tokens = estimate_tokens("".join(collected))
                record_model_telemetry(
                    model_pk,
                    success=True,
                    latency_ms=latency_ms,
                    tokens=tokens,
                    prompt_tokens=prompt_tokens,
                    db_path=db_path,
                )
                stop_frame = {
                    "id": completion_id,
                    "object": "chat.completion.chunk",
                    "created": created,
                    "model": candidate["model_id"],
                    "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
                }
                yield f"data: {json.dumps(stop_frame)}\n\n"
                yield "data: [DONE]\n\n"
                return
            except Exception as exc:
                latency_ms = max(1, int((time.perf_counter() - started) * 1000))
                record_model_telemetry(
                    model_pk,
                    success=False,
                    latency_ms=latency_ms,
                    tokens=estimate_tokens("".join(collected)) if collected else 0,
                    prompt_tokens=prompt_tokens if collected else 0,
                    db_path=db_path,
                )
                if isinstance(exc, ProviderError) and exc.status_code == 429:
                    set_model_cooldown(model_pk, seconds=60, db_path=db_path)
                last_error = str(exc)
                if emitted_any:
                    break
                continue

    err = {"error": {"message": last_error, "type": "upstream_error"}}
    yield f"data: {json.dumps(err, ensure_ascii=False)}\n\n"
    yield "data: [DONE]\n\n"


async def run_openai_proxy_completion(
    *,
    model_arg: str,
    raw_messages: list[dict[str, Any]],
    gen_params: Optional[dict[str, Any]] = None,
    db_path: Optional[str] = None,
) -> tuple[int, dict[str, Any]]:
    """Run non-streaming OpenAI-compatible /v1/chat/completions."""
    system_prompt, history = _parse_openai_messages(raw_messages)
    prompt_tokens = estimate_prompt_tokens(system_prompt, history)
    candidates, _ = _resolve_proxy_candidates(model_arg, db_path=db_path)
    if not candidates:
        return 503, {"error": {"message": "No available OmniChat models configured.", "type": "server_error"}}

    timeout = httpx.Timeout(connect=8.0, read=60.0, write=15.0, pool=8.0)
    last_error = "All candidate models failed."

    async with httpx.AsyncClient(timeout=timeout) as client:
        for candidate in candidates:
            model_pk = int(candidate["id"])
            started = time.perf_counter()
            collected: list[str] = []
            try:
                provider = get_provider(candidate["provider_type"])
                async for chunk in provider.stream_chat(
                    client=client,
                    model=candidate,
                    messages=history,
                    system_prompt=system_prompt,
                    gen_params=gen_params,
                ):
                    if chunk:
                        collected.append(chunk)
                if not collected:
                    raise ProviderError(reason="Empty response", status_code=502)

                full_text = "".join(collected)
                latency_ms = max(1, int((time.perf_counter() - started) * 1000))
                completion_tokens = estimate_tokens(full_text)
                estimated_cost = estimate_cost_usd(
                    candidate, prompt_tokens, completion_tokens
                )
                record_model_telemetry(
                    model_pk,
                    success=True,
                    latency_ms=latency_ms,
                    tokens=completion_tokens,
                    prompt_tokens=prompt_tokens,
                    db_path=db_path,
                )
                return 200, {
                    "id": f"chatcmpl-{uuid.uuid4().hex[:18]}",
                    "object": "chat.completion",
                    "created": int(time.time()),
                    "model": candidate["model_id"],
                    "choices": [
                        {
                            "index": 0,
                            "message": {"role": "assistant", "content": full_text},
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {
                        "prompt_tokens": prompt_tokens,
                        "completion_tokens": completion_tokens,
                        "total_tokens": prompt_tokens + completion_tokens,
                        "estimated_cost_usd": estimated_cost,
                    },
                }
            except Exception as exc:
                latency_ms = max(1, int((time.perf_counter() - started) * 1000))
                record_model_telemetry(
                    model_pk,
                    success=False,
                    latency_ms=latency_ms,
                    tokens=estimate_tokens("".join(collected)) if collected else 0,
                    prompt_tokens=prompt_tokens if collected else 0,
                    db_path=db_path,
                )
                if isinstance(exc, ProviderError) and exc.status_code == 429:
                    set_model_cooldown(model_pk, seconds=60, db_path=db_path)
                last_error = str(exc)
                continue

    return 502, {"error": {"message": last_error, "type": "upstream_error"}}
