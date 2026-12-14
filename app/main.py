"""OmniChat FastAPI application, REST API endpoints, Arena SSE, OpenAI v1 local proxy, and static server."""

from contextlib import asynccontextmanager
import io
import hmac
import os
from pathlib import Path
import sqlite3
import tempfile
import time
from typing import Literal, Optional
import zipfile

from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import (
    FileResponse,
    JSONResponse,
    PlainTextResponse,
    Response,
    StreamingResponse,
)
from fastapi.staticfiles import StaticFiles
import httpx
from starlette.background import BackgroundTask

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

from app.database import (
    create_model,
    create_database_backup,
    create_prompt_template,
    delete_chat,
    delete_model,
    delete_prompt_template,
    get_chat,
    get_model,
    init_db,
    list_chats,
    list_models,
    list_prompt_templates,
    record_model_telemetry,
    reorder_models,
    get_usage_summary,
    restore_database_backup,
    update_chat_system_prompt,
    update_chat_folder,
    update_model,
)
from app.presets import PROVIDER_PRESETS
from app.providers import ProviderError, get_provider
from app.router_engine import (
    run_openai_proxy_completion,
    stream_arena_comparison,
    stream_chat_with_fallback,
    stream_openai_proxy_completion,
    stream_regenerate_chat,
)
from app.schemas import (
    ArenaStreamRequest,
    ChatDetailOut,
    ChatStreamRequest,
    ChatSummaryOut,
    ModelCreate,
    ModelOut,
    ModelUpdate,
    PromptTemplateCreate,
    ChatFolderUpdate,
    OpenAIChatCompletionRequest,
    RegenerateRequest,
    ReorderRequest,
    SystemPromptUpdate,
    TestResponse,
    UsageSummaryOut,
)
from app.security import (
    SecurityConfigurationError,
    get_security_config,
)

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="OmniChat — Universal AI Router",
    version="1.1.0",
    lifespan=lifespan,
)


@app.middleware("http")
async def require_v1_token(request: Request, call_next):
    path = request.url.path
    if path != "/v1" and not path.startswith("/v1/"):
        return await call_next(request)

    try:
        config = get_security_config()
    except SecurityConfigurationError as exc:
        return JSONResponse(
            status_code=503,
            content={"detail": f"Server security configuration error: {exc}"},
        )
    if not config.api_token:
        return JSONResponse(
            status_code=503,
            content={"detail": "OMNICHAT_API_TOKEN must be configured for /v1 access."},
        )

    authorization = request.headers.get("authorization", "")
    scheme, _, credential = authorization.partition(" ")
    if (
        scheme.lower() == "bearer"
        and config.api_token
        and credential
        and hmac.compare_digest(
            credential.encode("utf-8"), config.api_token.encode("utf-8")
        )
    ):
        return await call_next(request)
    return JSONResponse(status_code=401, content={"detail": "Authentication required."})


if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/", include_in_schema=False)
async def serve_index() -> FileResponse:
    index_path = STATIC_DIR / "index.html"
    if not index_path.exists():
        raise HTTPException(status_code=404, detail="Arayüz dosyası bulunamadı.")
    return FileResponse(str(index_path))


@app.get("/api/health")
async def health_check() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/presets")
async def api_list_presets() -> list[dict]:
    return PROVIDER_PRESETS


@app.get("/api/models", response_model=list[ModelOut])
async def api_list_models():
    return list_models(mask_keys=True)


@app.post("/api/models", response_model=ModelOut, status_code=201)
async def api_create_model(payload: ModelCreate):
    return create_model(payload.model_dump())


@app.post("/api/models/reorder", response_model=list[ModelOut])
async def api_reorder_models(payload: ReorderRequest):
    return reorder_models(payload.ordered_ids)


@app.patch("/api/models/{model_id}", response_model=ModelOut)
async def api_update_model(model_id: int, payload: ModelUpdate):
    updates = payload.model_dump(exclude_unset=True)
    updated = update_model(model_id, updates)
    if not updated:
        raise HTTPException(status_code=404, detail="Model bulunamadı.")
    return updated


@app.delete("/api/models/{model_id}")
async def api_delete_model(model_id: int) -> dict[str, bool]:
    deleted = delete_model(model_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Model bulunamadı.")
    return {"deleted": True}


@app.patch("/api/chats/{chat_id}/folder")
async def api_update_chat_folder(chat_id: int, payload: ChatFolderUpdate):
    updated = update_chat_folder(chat_id, payload.folder)
    if not updated:
        raise HTTPException(status_code=404, detail="Sohbet bulunamadı.")
    return updated


@app.get("/api/prompts")
async def api_list_prompt_templates():
    return list_prompt_templates()


@app.post("/api/prompts", status_code=201)
async def api_create_prompt_template(payload: PromptTemplateCreate):
    return create_prompt_template(payload.name, payload.content)


@app.delete("/api/prompts/{template_id}")
async def api_delete_prompt_template(template_id: int) -> dict[str, bool]:
    if not delete_prompt_template(template_id):
        raise HTTPException(status_code=404, detail="Prompt şablonu bulunamadı.")
    return {"deleted": True}


@app.get("/api/usage", response_model=UsageSummaryOut)
async def api_usage_summary():
    return get_usage_summary()


@app.get("/api/backup", include_in_schema=False)
async def api_download_backup():
    backup_path = create_database_backup()
    return FileResponse(
        backup_path,
        media_type="application/vnd.sqlite3",
        filename=f"omnichat-backup-{int(time.time())}.db",
        background=BackgroundTask(os.remove, backup_path),
    )


@app.post("/api/backup/restore")
async def api_restore_backup(file: UploadFile = File(...)):
    max_bytes = 100 * 1024 * 1024
    fd, temp_path = tempfile.mkstemp(prefix="omnichat-restore-", suffix=".db")
    total_bytes = 0
    try:
        with os.fdopen(fd, "wb") as target:
            while chunk := await file.read(1024 * 1024):
                total_bytes += len(chunk)
                if total_bytes > max_bytes:
                    raise HTTPException(
                        status_code=413, detail="Yedek dosyası 100 MB sınırını aşıyor."
                    )
                target.write(chunk)
        try:
            restore_database_backup(temp_path)
        except (ValueError, sqlite3.Error) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"restored": True}
    finally:
        await file.close()
        if os.path.exists(temp_path):
            os.remove(temp_path)


@app.post("/api/models/{model_id}/test", response_model=TestResponse)
async def api_test_model(model_id: int):
    model = get_model(model_id, mask_keys=False)
    if not model:
        raise HTTPException(status_code=404, detail="Model bulunamadı.")

    try:
        provider = get_provider(model["provider_type"])
    except ProviderError as exc:
        return TestResponse(ok=False, latency_ms=0, message=exc.reason)

    timeout = httpx.Timeout(connect=8.0, read=25.0, write=10.0, pool=8.0)
    async with httpx.AsyncClient(timeout=timeout) as client:
        ok, latency_ms, message = await provider.test_connection(client, model)

    record_model_telemetry(model_id, success=ok, latency_ms=latency_ms)
    return TestResponse(ok=ok, latency_ms=latency_ms, message=message)


@app.get("/api/chats", response_model=list[ChatSummaryOut])
async def api_list_chats(q: Optional[str] = Query(default=None)):
    return list_chats(query=q)


@app.get("/api/chats/{chat_id}", response_model=ChatDetailOut)
async def api_get_chat(chat_id: int):
    chat = get_chat(chat_id)
    if not chat:
        raise HTTPException(status_code=404, detail="Sohbet bulunamadı.")
    return chat


@app.patch("/api/chats/{chat_id}/system-prompt")
async def api_update_chat_system_prompt(chat_id: int, payload: SystemPromptUpdate):
    updated = update_chat_system_prompt(chat_id, payload.system_prompt)
    if not updated:
        raise HTTPException(status_code=404, detail="Sohbet bulunamadı.")
    return updated


@app.delete("/api/chats/{chat_id}")
async def api_delete_chat(chat_id: int) -> dict[str, bool]:
    deleted = delete_chat(chat_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Sohbet bulunamadı.")
    return {"deleted": True}


@app.get("/api/chats/{chat_id}/export")
async def api_export_chat(
    chat_id: int,
    format: Literal["markdown", "json"] = Query(default="markdown"),
):
    chat = get_chat(chat_id)
    if not chat:
        raise HTTPException(status_code=404, detail="Sohbet bulunamadı.")

    if format == "json":
        return JSONResponse(
            content=chat,
            headers={
                "Content-Disposition": f'attachment; filename="omnichat-{chat_id}.json"'
            },
        )

    lines = [
        f"# {chat['title']}",
        "",
        f"> Sistem Komutu: {chat['system_prompt']}",
        "",
    ]
    for msg in chat["messages"]:
        role_label = "Kullanıcı" if msg["role"] == "user" else f"Asistan ({msg['model_used'] or 'OmniChat'})"
        lines.append(f"## {role_label}")
        if msg["role"] == "assistant" and (msg["latency_ms"] or msg.get("token_count")):
            meta_parts = []
            if msg["latency_ms"]:
                meta_parts.append(f"Gecikme: {msg['latency_ms']} ms")
            if msg.get("token_count"):
                meta_parts.append(f"~{msg['token_count']} token")
            lines.append(f"*{' · '.join(meta_parts)}*")
        if msg.get("attachments"):
            att_names = ", ".join(att.get("name", "dosya") for att in msg["attachments"])
            lines.append(f"*Ekler: {att_names}*")
        lines.append("")
        lines.append(msg["content"])
        lines.append("")

    markdown_body = "\n".join(lines)
    return PlainTextResponse(
        content=markdown_body,
        media_type="text/markdown; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="omnichat-{chat_id}.md"'
        },
    )


@app.post("/api/chat/stream")
async def api_chat_stream(payload: ChatStreamRequest):
    gen_params = {
        "temperature": payload.temperature,
        "max_tokens": payload.max_tokens,
        "top_p": payload.top_p,
    }
    generator = stream_chat_with_fallback(
        chat_id=payload.chat_id,
        user_message=payload.message,
        routing_mode=payload.routing_mode,
        pinned_model_id=payload.pinned_model_id,
        system_prompt=payload.system_prompt,
        attachments=[att.model_dump() for att in payload.attachments],
        gen_params=gen_params,
    )
    return StreamingResponse(
        generator,
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.post("/api/chats/{chat_id}/messages/{message_id}/regenerate")
async def api_regenerate_message(
    chat_id: int, message_id: int, payload: RegenerateRequest
):
    gen_params = {
        "temperature": payload.temperature,
        "max_tokens": payload.max_tokens,
        "top_p": payload.top_p,
    }
    generator = stream_regenerate_chat(
        chat_id=chat_id,
        message_id=message_id,
        routing_mode=payload.routing_mode,
        pinned_model_id=payload.pinned_model_id,
        system_prompt=payload.system_prompt,
        new_content=payload.new_content,
        gen_params=gen_params,
    )
    return StreamingResponse(
        generator,
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.post("/api/arena/stream")
async def api_arena_stream(payload: ArenaStreamRequest):
    gen_params = {
        "temperature": payload.temperature,
        "max_tokens": payload.max_tokens,
        "top_p": payload.top_p,
    }
    generator = stream_arena_comparison(
        user_message=payload.message,
        model_ids=payload.model_ids,
        system_prompt=payload.system_prompt,
        attachments=[att.model_dump() for att in payload.attachments],
        gen_params=gen_params,
    )
    return StreamingResponse(
        generator,
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# =========================================================================
# OpenAI-Compatible Local Proxy Endpoints (/v1/models, /v1/chat/completions)
# =========================================================================


@app.get("/v1/models")
async def openai_list_models():
    models = list_models(mask_keys=True)
    return {
        "object": "list",
        "data": [
            {
                "id": m["model_id"],
                "object": "model",
                "owned_by": m["provider_type"],
                "display_name": m["display_name"],
                "tier": m["tier"],
                "is_enabled": m["is_enabled"],
            }
            for m in models
        ],
    }


@app.post("/v1/chat/completions")
async def openai_chat_completions(payload: OpenAIChatCompletionRequest):
    gen_params = {
        "temperature": payload.temperature,
        "max_tokens": payload.max_tokens,
        "top_p": payload.top_p,
    }
    raw_messages = [m.model_dump() for m in payload.messages]

    if payload.stream:
        generator = stream_openai_proxy_completion(
            model_arg=payload.model,
            raw_messages=raw_messages,
            gen_params=gen_params,
        )
        return StreamingResponse(
            generator,
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    status_code, body = await run_openai_proxy_completion(
        model_arg=payload.model,
        raw_messages=raw_messages,
        gen_params=gen_params,
    )
    return JSONResponse(status_code=status_code, content=body)


@app.get("/omnichat.zip", include_in_schema=False)
async def download_project_zip() -> Response:
    """Build and serve a clean source-only ZIP archive of OmniChat."""
    buf = io.BytesIO()
    allowed_dirs = ("app", "static", "tests")
    allowed_files = ("README.md", "requirements.txt", ".env.example", ".gitignore")

    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel_file in allowed_files:
            file_path = BASE_DIR / rel_file
            if file_path.is_file():
                zf.write(file_path, arcname=f"OmniChat/{rel_file}")

        for rel_dir in allowed_dirs:
            dir_path = BASE_DIR / rel_dir
            if not dir_path.is_dir():
                continue
            for path in sorted(dir_path.rglob("*")):
                if not path.is_file():
                    continue
                if (
                    "__pycache__" in path.parts
                    or path.suffix in (".pyc", ".pyo", ".db", ".db-wal", ".db-shm")
                    or path.name == ".DS_Store"
                ):
                    continue
                rel_arc = path.relative_to(BASE_DIR).as_posix()
                zf.write(path, arcname=f"OmniChat/{rel_arc}")

    return Response(
        content=buf.getvalue(),
        media_type="application/zip",
        headers={
            "Content-Disposition": 'attachment; filename="OmniChat.zip"'
        },
    )
