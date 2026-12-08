"""OmniChat FastAPI application, REST API endpoints, and static file server."""

from contextlib import asynccontextmanager
import io
from pathlib import Path
from typing import Literal
import zipfile

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import (
    FileResponse,
    JSONResponse,
    PlainTextResponse,
    Response,
    StreamingResponse,
)
from fastapi.staticfiles import StaticFiles
import httpx

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

from app.database import (
    create_model,
    delete_chat,
    delete_model,
    get_chat,
    get_model,
    init_db,
    list_chats,
    list_models,
    record_model_telemetry,
    reorder_models,
    update_chat_system_prompt,
    update_model,
)
from app.presets import PROVIDER_PRESETS
from app.providers import ProviderError, get_provider
from app.router_engine import stream_chat_with_fallback
from app.schemas import (
    ChatDetailOut,
    ChatStreamRequest,
    ChatSummaryOut,
    ModelCreate,
    ModelOut,
    ModelUpdate,
    ReorderRequest,
    SystemPromptUpdate,
    TestResponse,
)

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="OmniChat — Universal AI Router",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)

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
async def api_list_chats():
    return list_chats()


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
        if msg["role"] == "assistant" and msg["latency_ms"]:
            lines.append(f"*Gecikme: {msg['latency_ms']} ms*")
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
    generator = stream_chat_with_fallback(
        chat_id=payload.chat_id,
        user_message=payload.message,
        routing_mode=payload.routing_mode,
        pinned_model_id=payload.pinned_model_id,
        system_prompt=payload.system_prompt,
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
                if "__pycache__" in path.parts or path.suffix in (".pyc", ".pyo", ".db"):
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
