"""SQLite3 persistence layer with WAL mode, schema migrations, parameterized queries, and default seeding."""

import json
import os
import sqlite3
import time
from typing import Any, Optional

from app.schemas import mask_api_key

DEFAULT_SYSTEM_PROMPT = (
    "Sen yardımsever, net ve teknik açıdan güçlü bir yapay zeka asistanısın."
)

DEFAULT_MODELS: list[dict[str, Any]] = [
    {
        "display_name": "Gemini 2.5 Flash",
        "provider_type": "gemini",
        "model_id": "gemini-2.5-flash",
        "base_url": "https://generativelanguage.googleapis.com/v1beta",
        "env_key": "GEMINI_API_KEY",
        "tier": "free",
        "is_enabled": 1,
        "priority_order": 1,
    },
    {
        "display_name": "Groq Llama 3.3 70B",
        "provider_type": "openai_compat",
        "model_id": "llama-3.3-70b-versatile",
        "base_url": "https://api.groq.com/openai/v1",
        "env_key": "GROQ_API_KEY",
        "tier": "free",
        "is_enabled": 1,
        "priority_order": 2,
    },
    {
        "display_name": "NVIDIA NIM DeepSeek R1",
        "provider_type": "openai_compat",
        "model_id": "deepseek-ai/deepseek-r1",
        "base_url": "https://integrate.api.nvidia.com/v1",
        "env_key": "NVIDIA_API_KEY",
        "tier": "free",
        "is_enabled": 1,
        "priority_order": 3,
    },
    {
        "display_name": "OpenRouter Auto Free",
        "provider_type": "openai_compat",
        "model_id": "openrouter/auto",
        "base_url": "https://openrouter.ai/api/v1",
        "env_key": "OPENROUTER_API_KEY",
        "tier": "free",
        "is_enabled": 1,
        "priority_order": 4,
    },
    {
        "display_name": "Cerebras Llama 3.3 70B",
        "provider_type": "openai_compat",
        "model_id": "llama-3.3-70b",
        "base_url": "https://api.cerebras.ai/v1",
        "env_key": "CEREBRAS_API_KEY",
        "tier": "free",
        "is_enabled": 1,
        "priority_order": 5,
    },
    {
        "display_name": "OpenAI GPT-4o",
        "provider_type": "openai_compat",
        "model_id": "gpt-4o",
        "base_url": "https://api.openai.com/v1",
        "env_key": "OPENAI_API_KEY",
        "tier": "paid",
        "is_enabled": 0,
        "priority_order": 6,
    },
    {
        "display_name": "Claude 3.7 Sonnet",
        "provider_type": "anthropic",
        "model_id": "claude-3-7-sonnet-latest",
        "base_url": "https://api.anthropic.com/v1",
        "env_key": "ANTHROPIC_API_KEY",
        "tier": "paid",
        "is_enabled": 0,
        "priority_order": 7,
    },
    {
        "display_name": "Ollama Local Llama 3.2",
        "provider_type": "openai_compat",
        "model_id": "llama3.2",
        "base_url": "http://localhost:11434/v1",
        "env_key": "",
        "tier": "local",
        "is_enabled": 0,
        "priority_order": 8,
    },
]


def get_db_path(db_path: Optional[str] = None) -> str:
    return db_path or os.environ.get("OMNICHAT_DB_PATH", "omnichat.db")


def get_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    conn = sqlite3.connect(get_db_path(db_path), check_same_thread=False, timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


def _ensure_column(
    conn: sqlite3.Connection, table: str, column: str, definition: str
) -> None:
    cols = {
        row["name"]
        for row in conn.execute(f"PRAGMA table_info({table})").fetchall()
    }
    if column not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def init_db(db_path: Optional[str] = None) -> None:
    conn = get_connection(db_path)
    try:
        with conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS models (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    display_name TEXT NOT NULL,
                    provider_type TEXT NOT NULL,
                    model_id TEXT NOT NULL,
                    base_url TEXT NOT NULL,
                    api_key TEXT DEFAULT '',
                    tier TEXT DEFAULT 'free',
                    is_enabled INTEGER DEFAULT 1,
                    priority_order INTEGER NOT NULL,
                    avg_latency_ms INTEGER DEFAULT 0,
                    success_count INTEGER DEFAULT 0,
                    fail_count INTEGER DEFAULT 0,
                    temperature REAL DEFAULT 0.7,
                    max_tokens INTEGER DEFAULT 4096,
                    top_p REAL DEFAULT 1.0,
                    cooldown_until REAL DEFAULT 0,
                    total_tokens INTEGER DEFAULT 0
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS chats (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    system_prompt TEXT DEFAULT 'Sen yardımsever, net ve teknik açıdan güçlü bir yapay zeka asistanısın.',
                    created_at REAL NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    chat_id INTEGER NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    model_used TEXT DEFAULT '',
                    latency_ms INTEGER DEFAULT 0,
                    fallback_logs TEXT DEFAULT '[]',
                    attachments TEXT DEFAULT '[]',
                    token_count INTEGER DEFAULT 0,
                    created_at REAL NOT NULL,
                    FOREIGN KEY (chat_id) REFERENCES chats(id) ON DELETE CASCADE
                )
                """
            )

            # Safe schema migrations for existing omnichat.db files
            _ensure_column(conn, "models", "temperature", "REAL DEFAULT 0.7")
            _ensure_column(conn, "models", "max_tokens", "INTEGER DEFAULT 4096")
            _ensure_column(conn, "models", "top_p", "REAL DEFAULT 1.0")
            _ensure_column(conn, "models", "cooldown_until", "REAL DEFAULT 0")
            _ensure_column(conn, "models", "total_tokens", "INTEGER DEFAULT 0")
            _ensure_column(conn, "messages", "attachments", "TEXT DEFAULT '[]'")
            _ensure_column(conn, "messages", "token_count", "INTEGER DEFAULT 0")

            count = conn.execute("SELECT COUNT(*) FROM models").fetchone()[0]
            if count == 0:
                for item in DEFAULT_MODELS:
                    env_name = item["env_key"]
                    env_val = os.environ.get(env_name, "").strip() if env_name else ""
                    conn.execute(
                        """
                        INSERT INTO models (
                            display_name, provider_type, model_id, base_url,
                            api_key, tier, is_enabled, priority_order,
                            avg_latency_ms, success_count, fail_count,
                            temperature, max_tokens, top_p, cooldown_until, total_tokens
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, 0, 0, 0.7, 4096, 1.0, 0, 0)
                        """,
                        (
                            item["display_name"],
                            item["provider_type"],
                            item["model_id"],
                            item["base_url"],
                            env_val,
                            item["tier"],
                            item["is_enabled"],
                            item["priority_order"],
                        ),
                    )
    finally:
        conn.close()


def _serialize_model(row: sqlite3.Row, mask: bool = True) -> dict[str, Any]:
    raw_key = row["api_key"] or ""
    keys = row.keys()
    return {
        "id": row["id"],
        "display_name": row["display_name"],
        "provider_type": row["provider_type"],
        "model_id": row["model_id"],
        "base_url": row["base_url"],
        "api_key": mask_api_key(raw_key) if mask else raw_key,
        "has_api_key": bool(raw_key.strip()),
        "tier": row["tier"],
        "is_enabled": bool(row["is_enabled"]),
        "priority_order": row["priority_order"],
        "avg_latency_ms": row["avg_latency_ms"],
        "success_count": row["success_count"],
        "fail_count": row["fail_count"],
        "temperature": float(row["temperature"]) if "temperature" in keys and row["temperature"] is not None else 0.7,
        "max_tokens": int(row["max_tokens"]) if "max_tokens" in keys and row["max_tokens"] is not None else 4096,
        "top_p": float(row["top_p"]) if "top_p" in keys and row["top_p"] is not None else 1.0,
        "cooldown_until": float(row["cooldown_until"]) if "cooldown_until" in keys and row["cooldown_until"] is not None else 0.0,
        "total_tokens": int(row["total_tokens"]) if "total_tokens" in keys and row["total_tokens"] is not None else 0,
    }


def list_models(
    *, mask_keys: bool = True, db_path: Optional[str] = None
) -> list[dict[str, Any]]:
    conn = get_connection(db_path)
    try:
        rows = conn.execute(
            "SELECT * FROM models ORDER BY priority_order ASC, id ASC"
        ).fetchall()
        return [_serialize_model(row, mask=mask_keys) for row in rows]
    finally:
        conn.close()


def get_model(
    model_pk: int, *, mask_keys: bool = True, db_path: Optional[str] = None
) -> Optional[dict[str, Any]]:
    conn = get_connection(db_path)
    try:
        row = conn.execute("SELECT * FROM models WHERE id = ?", (model_pk,)).fetchone()
        return _serialize_model(row, mask=mask_keys) if row else None
    finally:
        conn.close()


def create_model(data: dict[str, Any], db_path: Optional[str] = None) -> dict[str, Any]:
    conn = get_connection(db_path)
    try:
        with conn:
            max_order_row = conn.execute(
                "SELECT COALESCE(MAX(priority_order), 0) FROM models"
            ).fetchone()
            next_order = int(max_order_row[0]) + 1
            cur = conn.execute(
                """
                INSERT INTO models (
                    display_name, provider_type, model_id, base_url,
                    api_key, tier, is_enabled, priority_order,
                    avg_latency_ms, success_count, fail_count,
                    temperature, max_tokens, top_p, cooldown_until, total_tokens
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, 0, 0, ?, ?, ?, 0, 0)
                """,
                (
                    data["display_name"],
                    data["provider_type"],
                    data["model_id"],
                    data["base_url"],
                    data.get("api_key", ""),
                    data.get("tier", "free"),
                    1 if data.get("is_enabled", True) else 0,
                    next_order,
                    float(data.get("temperature", 0.7)),
                    int(data.get("max_tokens", 4096)),
                    float(data.get("top_p", 1.0)),
                ),
            )
            new_id = cur.lastrowid
        row = conn.execute("SELECT * FROM models WHERE id = ?", (new_id,)).fetchone()
        return _serialize_model(row, mask=True)
    finally:
        conn.close()


def update_model(
    model_pk: int, updates: dict[str, Any], db_path: Optional[str] = None
) -> Optional[dict[str, Any]]:
    conn = get_connection(db_path)
    try:
        existing = conn.execute(
            "SELECT * FROM models WHERE id = ?", (model_pk,)
        ).fetchone()
        if not existing:
            return None

        fields: list[str] = []
        values: list[Any] = []

        for key in (
            "display_name",
            "provider_type",
            "model_id",
            "base_url",
            "tier",
            "temperature",
            "max_tokens",
            "top_p",
        ):
            if key in updates and updates[key] is not None:
                fields.append(f"{key} = ?")
                values.append(updates[key])

        if "is_enabled" in updates and updates["is_enabled"] is not None:
            fields.append("is_enabled = ?")
            values.append(1 if updates["is_enabled"] else 0)

        if updates.get("clear_cooldown"):
            fields.append("cooldown_until = 0")

        # Preserve existing API key if omitted or empty
        if "api_key" in updates and updates["api_key"] is not None:
            candidate_key = updates["api_key"].strip()
            if candidate_key:
                fields.append("api_key = ?")
                values.append(candidate_key)

        if fields:
            values.append(model_pk)
            with conn:
                conn.execute(
                    f"UPDATE models SET {', '.join(fields)} WHERE id = ?",
                    tuple(values),
                )

        row = conn.execute("SELECT * FROM models WHERE id = ?", (model_pk,)).fetchone()
        return _serialize_model(row, mask=True)
    finally:
        conn.close()


def delete_model(model_pk: int, db_path: Optional[str] = None) -> bool:
    conn = get_connection(db_path)
    try:
        with conn:
            cur = conn.execute("DELETE FROM models WHERE id = ?", (model_pk,))
            if cur.rowcount == 0:
                return False
            remaining = conn.execute(
                "SELECT id FROM models ORDER BY priority_order ASC, id ASC"
            ).fetchall()
            for idx, row in enumerate(remaining, start=1):
                conn.execute(
                    "UPDATE models SET priority_order = ? WHERE id = ?",
                    (idx, row["id"]),
                )
        return True
    finally:
        conn.close()


def reorder_models(
    ordered_ids: list[int], db_path: Optional[str] = None
) -> list[dict[str, Any]]:
    conn = get_connection(db_path)
    try:
        with conn:
            existing_rows = conn.execute(
                "SELECT id FROM models ORDER BY priority_order ASC, id ASC"
            ).fetchall()
            existing_ids = [int(r["id"]) for r in existing_rows]
            existing_set = set(existing_ids)

            seen: set[int] = set()
            final_order: list[int] = []
            for mid in ordered_ids:
                if mid in existing_set and mid not in seen:
                    final_order.append(mid)
                    seen.add(mid)
            for mid in existing_ids:
                if mid not in seen:
                    final_order.append(mid)
                    seen.add(mid)

            for idx, mid in enumerate(final_order, start=1):
                conn.execute(
                    "UPDATE models SET priority_order = ? WHERE id = ?",
                    (idx, mid),
                )

        rows = conn.execute(
            "SELECT * FROM models ORDER BY priority_order ASC, id ASC"
        ).fetchall()
        return [_serialize_model(row, mask=True) for row in rows]
    finally:
        conn.close()


def set_model_cooldown(
    model_pk: int, seconds: int = 60, db_path: Optional[str] = None
) -> None:
    until = time.time() + max(1, seconds)
    conn = get_connection(db_path)
    try:
        with conn:
            conn.execute(
                "UPDATE models SET cooldown_until = ? WHERE id = ?",
                (until, model_pk),
            )
    finally:
        conn.close()


def record_model_telemetry(
    model_pk: int,
    *,
    success: bool,
    latency_ms: int,
    tokens: int = 0,
    db_path: Optional[str] = None,
) -> None:
    conn = get_connection(db_path)
    try:
        with conn:
            row = conn.execute(
                "SELECT avg_latency_ms, success_count, fail_count FROM models WHERE id = ?",
                (model_pk,),
            ).fetchone()
            if not row:
                return
            if success:
                prev_count = int(row["success_count"])
                prev_avg = int(row["avg_latency_ms"])
                new_count = prev_count + 1
                new_avg = int(((prev_avg * prev_count) + latency_ms) / new_count)
                conn.execute(
                    """
                    UPDATE models
                    SET avg_latency_ms = ?, success_count = ?, total_tokens = total_tokens + ?, cooldown_until = 0
                    WHERE id = ?
                    """,
                    (new_avg, new_count, max(0, tokens), model_pk),
                )
            else:
                conn.execute(
                    "UPDATE models SET fail_count = fail_count + 1 WHERE id = ?",
                    (model_pk,),
                )
    finally:
        conn.close()


def list_chats(
    query: Optional[str] = None, db_path: Optional[str] = None
) -> list[dict[str, Any]]:
    conn = get_connection(db_path)
    try:
        cleaned = (query or "").strip()
        if cleaned:
            escaped = (
                cleaned.replace("\\", "\\\\")
                .replace("%", "\\%")
                .replace("_", "\\_")
            )
            pattern = f"%{escaped}%"
            rows = conn.execute(
                """
                SELECT c.id, c.title, c.system_prompt, c.created_at,
                       COUNT(m.id) AS message_count
                FROM chats c
                LEFT JOIN messages m ON m.chat_id = c.id
                WHERE c.title LIKE ? ESCAPE '\\'
                   OR EXISTS (
                       SELECT 1 FROM messages m2
                       WHERE m2.chat_id = c.id AND m2.content LIKE ? ESCAPE '\\'
                   )
                GROUP BY c.id
                ORDER BY c.created_at DESC, c.id DESC
                """,
                (pattern, pattern),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT c.id, c.title, c.system_prompt, c.created_at,
                       COUNT(m.id) AS message_count
                FROM chats c
                LEFT JOIN messages m ON m.chat_id = c.id
                GROUP BY c.id
                ORDER BY c.created_at DESC, c.id DESC
                """
            ).fetchall()
        return [
            {
                "id": row["id"],
                "title": row["title"],
                "system_prompt": row["system_prompt"],
                "created_at": row["created_at"],
                "message_count": int(row["message_count"]),
            }
            for row in rows
        ]
    finally:
        conn.close()


def create_chat(
    title: str,
    system_prompt: Optional[str] = None,
    db_path: Optional[str] = None,
) -> dict[str, Any]:
    now = time.time()
    prompt_val = (system_prompt or "").strip() or DEFAULT_SYSTEM_PROMPT
    cleaned_title = (title or "").strip()[:120] or "Yeni Sohbet"
    conn = get_connection(db_path)
    try:
        with conn:
            cur = conn.execute(
                "INSERT INTO chats (title, system_prompt, created_at) VALUES (?, ?, ?)",
                (cleaned_title, prompt_val, now),
            )
            chat_id = cur.lastrowid
        return {
            "id": chat_id,
            "title": cleaned_title,
            "system_prompt": prompt_val,
            "created_at": now,
            "message_count": 0,
        }
    finally:
        conn.close()


def update_chat_system_prompt(
    chat_id: int, system_prompt: str, db_path: Optional[str] = None
) -> Optional[dict[str, Any]]:
    conn = get_connection(db_path)
    try:
        with conn:
            cur = conn.execute(
                "UPDATE chats SET system_prompt = ? WHERE id = ?",
                (system_prompt.strip() or DEFAULT_SYSTEM_PROMPT, chat_id),
            )
            if cur.rowcount == 0:
                return None
        row = conn.execute("SELECT * FROM chats WHERE id = ?", (chat_id,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def get_chat(chat_id: int, db_path: Optional[str] = None) -> Optional[dict[str, Any]]:
    conn = get_connection(db_path)
    try:
        chat_row = conn.execute(
            "SELECT id, title, system_prompt, created_at FROM chats WHERE id = ?",
            (chat_id,),
        ).fetchone()
        if not chat_row:
            return None
        msg_rows = conn.execute(
            """
            SELECT id, chat_id, role, content, model_used, latency_ms,
                   fallback_logs, attachments, token_count, created_at
            FROM messages
            WHERE chat_id = ?
            ORDER BY id ASC
            """,
            (chat_id,),
        ).fetchall()
        messages = []
        for m in msg_rows:
            try:
                parsed_logs = json.loads(m["fallback_logs"] or "[]")
            except json.JSONDecodeError:
                parsed_logs = []
            try:
                parsed_att = json.loads(m["attachments"] or "[]")
            except json.JSONDecodeError:
                parsed_att = []
            messages.append(
                {
                    "id": m["id"],
                    "chat_id": m["chat_id"],
                    "role": m["role"],
                    "content": m["content"],
                    "model_used": m["model_used"],
                    "latency_ms": m["latency_ms"],
                    "fallback_logs": parsed_logs,
                    "attachments": parsed_att,
                    "token_count": int(m["token_count"] or 0),
                    "created_at": m["created_at"],
                }
            )
        return {
            "id": chat_row["id"],
            "title": chat_row["title"],
            "system_prompt": chat_row["system_prompt"],
            "created_at": chat_row["created_at"],
            "messages": messages,
        }
    finally:
        conn.close()


def delete_chat(chat_id: int, db_path: Optional[str] = None) -> bool:
    conn = get_connection(db_path)
    try:
        with conn:
            cur = conn.execute("DELETE FROM chats WHERE id = ?", (chat_id,))
            return cur.rowcount > 0
    finally:
        conn.close()


def add_message(
    chat_id: int,
    role: str,
    content: str,
    *,
    model_used: str = "",
    latency_ms: int = 0,
    fallback_logs: Optional[list[dict[str, Any]]] = None,
    attachments: Optional[list[dict[str, Any]]] = None,
    token_count: int = 0,
    db_path: Optional[str] = None,
) -> dict[str, Any]:
    now = time.time()
    logs_list = fallback_logs or []
    logs_json = json.dumps(logs_list, ensure_ascii=False)
    att_list = attachments or []
    att_json = json.dumps(att_list, ensure_ascii=False)
    conn = get_connection(db_path)
    try:
        with conn:
            cur = conn.execute(
                """
                INSERT INTO messages (
                    chat_id, role, content, model_used, latency_ms,
                    fallback_logs, attachments, token_count, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    chat_id,
                    role,
                    content,
                    model_used,
                    latency_ms,
                    logs_json,
                    att_json,
                    max(0, token_count),
                    now,
                ),
            )
            msg_id = cur.lastrowid
        return {
            "id": msg_id,
            "chat_id": chat_id,
            "role": role,
            "content": content,
            "model_used": model_used,
            "latency_ms": latency_ms,
            "fallback_logs": logs_list,
            "attachments": att_list,
            "token_count": max(0, token_count),
            "created_at": now,
        }
    finally:
        conn.close()


def prepare_message_regeneration(
    chat_id: int,
    message_id: int,
    *,
    new_content: Optional[str] = None,
    db_path: Optional[str] = None,
) -> Optional[dict[str, Any]]:
    """
    Prepare a chat for regeneration or user-message editing:
    - If target message is 'user', optionally update its content and delete all messages after it.
    - If target message is 'assistant', delete it and all messages after it.
    Returns updated chat detail, or None if chat/message not found.
    """
    conn = get_connection(db_path)
    try:
        target = conn.execute(
            "SELECT id, role FROM messages WHERE id = ? AND chat_id = ?",
            (message_id, chat_id),
        ).fetchone()
        if not target:
            return None

        with conn:
            if target["role"] == "user":
                if new_content is not None and new_content.strip():
                    conn.execute(
                        "UPDATE messages SET content = ? WHERE id = ?",
                        (new_content.strip(), message_id),
                    )
                conn.execute(
                    "DELETE FROM messages WHERE chat_id = ? AND id > ?",
                    (chat_id, message_id),
                )
            else:
                conn.execute(
                    "DELETE FROM messages WHERE chat_id = ? AND id >= ?",
                    (chat_id, message_id),
                )
    finally:
        conn.close()

    return get_chat(chat_id, db_path=db_path)
