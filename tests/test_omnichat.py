"""Automated integration and routing unit tests for OmniChat."""

import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from fastapi.testclient import TestClient

from app import database
from app.main import app
from app.router_engine import select_candidates


class MockLLMHandler(BaseHTTPRequestHandler):
    """Mock HTTP server simulating failing (429) and succeeding SSE providers."""

    def log_message(self, format, *args):  # noqa: A002
        return

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        _ = self.rfile.read(length) if length else b""

        if self.path.startswith("/fail429"):
            body = json.dumps({"error": {"message": "Rate limit exceeded"}}).encode("utf-8")
            self.send_response(429)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if self.path.startswith("/ok/chat/completions"):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            chunks = [
                'data: {"choices":[{"delta":{"content":"Merhaba "}}]}\n\n',
                'data: {"choices":[{"delta":{"content":"OmniChat!"}}]}\n\n',
                "data: [DONE]\n\n",
            ]
            for c in chunks:
                self.wfile.write(c.encode("utf-8"))
                self.wfile.flush()
            return

        if self.path.startswith("/gemini_ok/models/"):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            frame = json.dumps(
                {"candidates": [{"content": {"parts": [{"text": "OK"}]}}]}
            )
            self.wfile.write(f"data: {frame}\n\n".encode("utf-8"))
            self.wfile.flush()
            return

        self.send_response(404)
        self.end_headers()


class OmniChatTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mock_server = ThreadingHTTPServer(("127.0.0.1", 0), MockLLMHandler)
        cls.mock_port = cls.mock_server.server_address[1]
        cls.mock_thread = threading.Thread(
            target=cls.mock_server.serve_forever, daemon=True
        )
        cls.mock_thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.mock_server.shutdown()
        cls.mock_server.server_close()

    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp_dir.name, "test_omnichat.db")
        self.previous_env = {
            key: os.environ.get(key)
            for key in (
                "OMNICHAT_DB_PATH",
                "OMNICHAT_PASSWORD",
                "OMNICHAT_MASTER_KEY",
                "OMNICHAT_API_TOKEN",
            )
        }
        os.environ["OMNICHAT_DB_PATH"] = self.db_path
        os.environ.pop("OMNICHAT_PASSWORD", None)
        os.environ["OMNICHAT_MASTER_KEY"] = (
            "MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA="
        )
        os.environ["OMNICHAT_API_TOKEN"] = "test-api-token"
        database.init_db(self.db_path)
        self.client = TestClient(app)

    def tearDown(self):
        self.tmp_dir.cleanup()
        for key, value in self.previous_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def test_seeded_models_and_presets(self):
        presets_res = self.client.get("/api/presets")
        self.assertEqual(presets_res.status_code, 200)
        self.assertGreaterEqual(len(presets_res.json()), 11)

        models_res = self.client.get("/api/models")
        self.assertEqual(models_res.status_code, 200)
        models = models_res.json()
        self.assertEqual(len(models), 8)
        self.assertEqual([m["priority_order"] for m in models], list(range(1, 9)))
        self.assertEqual(models[0]["display_name"], "Gemini 2.5 Flash")

    def test_api_does_not_allow_cross_origin_browser_access(self):
        response = self.client.get(
            "/api/models", headers={"Origin": "https://untrusted.example"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("access-control-allow-origin", response.headers)

    def test_web_api_is_open_and_v1_requires_bearer_token(self):
        unauthenticated = TestClient(app)
        self.assertEqual(unauthenticated.get("/api/models").status_code, 200)
        self.assertEqual(unauthenticated.get("/api/auth/status").status_code, 404)
        self.assertEqual(unauthenticated.get("/v1/models").status_code, 401)

        bearer = TestClient(app)
        self.assertEqual(
            bearer.get(
                "/v1/models", headers={"Authorization": "Bearer invalid-token"}
            ).status_code,
            401,
        )
        response = bearer.get(
            "/v1/models", headers={"Authorization": "Bearer test-api-token"}
        )
        self.assertEqual(response.status_code, 200)

        configured_token = os.environ.pop("OMNICHAT_API_TOKEN")
        try:
            self.assertEqual(bearer.get("/v1/models").status_code, 503)
        finally:
            os.environ["OMNICHAT_API_TOKEN"] = configured_token

    def test_api_keys_are_encrypted_and_legacy_keys_migrate(self):
        model_id = self.client.get("/api/models").json()[0]["id"]
        secret = "plain-test-secret"
        conn = database.get_connection(self.db_path)
        try:
            conn.execute(
                "UPDATE models SET api_key = ? WHERE id = ?", (secret, model_id)
            )
            conn.commit()
        finally:
            conn.close()

        database.init_db(self.db_path)
        conn = database.get_connection(self.db_path)
        try:
            stored = conn.execute(
                "SELECT api_key FROM models WHERE id = ?", (model_id,)
            ).fetchone()["api_key"]
        finally:
            conn.close()
        self.assertTrue(stored.startswith("enc:v1:"))
        self.assertNotIn(secret, stored)
        self.assertEqual(
            database.get_model(model_id, mask_keys=False, db_path=self.db_path)["api_key"],
            secret,
        )

    def test_chat_folders_prompt_templates_usage_and_backup_restore(self):
        created_chat = database.create_chat("Organized chat", db_path=self.db_path)
        folder_response = self.client.patch(
            f"/api/chats/{created_chat['id']}/folder",
            json={"folder": "Projects"},
        )
        self.assertEqual(folder_response.status_code, 200)
        self.assertEqual(folder_response.json()["folder"], "Projects")
        self.assertEqual(
            self.client.get("/api/chats").json()[0]["folder"], "Projects"
        )

        prompt = self.client.post(
            "/api/prompts",
            json={"name": "Code review", "content": "Review this code carefully."},
        )
        self.assertEqual(prompt.status_code, 201)
        self.assertEqual(self.client.get("/api/prompts").json()[0]["name"], "Code review")

        model_id = self.client.get("/api/models").json()[0]["id"]
        self.client.patch(
            f"/api/models/{model_id}",
            json={"input_cost_per_million": 2, "output_cost_per_million": 4},
        )
        database.record_model_telemetry(
            model_id,
            success=True,
            latency_ms=10,
            tokens=100,
            prompt_tokens=200,
            db_path=self.db_path,
        )
        usage = self.client.get("/api/usage").json()
        self.assertEqual(usage["prompt_tokens"], 200)
        self.assertEqual(usage["completion_tokens"], 100)
        self.assertAlmostEqual(usage["estimated_cost_usd"], 0.0008)
        self.assertEqual(self.client.delete(f"/api/models/{model_id}").status_code, 200)
        self.assertAlmostEqual(
            self.client.get("/api/usage").json()["estimated_cost_usd"], 0.0008
        )

        backup = self.client.get("/api/backup")
        self.assertEqual(backup.status_code, 200)
        self.assertEqual(backup.content[:16], b"SQLite format 3\x00")
        later_chat = database.create_chat("Must be removed by restore", db_path=self.db_path)
        restore = self.client.post(
            "/api/backup/restore",
            files={"file": ("omnichat.db", backup.content, "application/vnd.sqlite3")},
        )
        self.assertEqual(restore.status_code, 200)
        restored_chats = self.client.get("/api/chats").json()
        self.assertIn(created_chat["id"], [chat["id"] for chat in restored_chats])
        self.assertNotIn(later_chat["id"], [chat["id"] for chat in restored_chats])
        invalid_restore = self.client.post(
            "/api/backup/restore",
            files={"file": ("invalid.db", b"not a database", "application/octet-stream")},
        )
        self.assertEqual(invalid_restore.status_code, 400)

    def test_api_key_masking_and_preservation(self):
        models = self.client.get("/api/models").json()
        first_id = models[0]["id"]

        res = self.client.patch(
            f"/api/models/{first_id}",
            json={"api_key": "AIzaSyTestSecretKey9xQp"},
        )
        self.assertEqual(res.status_code, 200)
        updated = res.json()
        self.assertEqual(updated["api_key"], "AIza...9xQp")
        self.assertTrue(updated["has_api_key"])

        # Empty api_key in PATCH must preserve existing key
        res2 = self.client.patch(
            f"/api/models/{first_id}",
            json={"display_name": "Gemini 2.5 Flash Custom", "api_key": ""},
        )
        self.assertEqual(res2.status_code, 200)
        self.assertEqual(res2.json()["api_key"], "AIza...9xQp")
        self.assertTrue(res2.json()["has_api_key"])

    def test_create_reorder_and_delete_normalizes_priority(self):
        created = self.client.post(
            "/api/models",
            json={
                "display_name": "Custom Local",
                "provider_type": "openai_compat",
                "model_id": "local-test",
                "base_url": f"http://127.0.0.1:{self.mock_port}/ok",
                "api_key": "",
                "tier": "local",
                "is_enabled": True,
            },
        )
        self.assertEqual(created.status_code, 201)
        new_id = created.json()["id"]
        self.assertEqual(created.json()["priority_order"], 9)

        models = self.client.get("/api/models").json()
        reversed_ids = [new_id] + [m["id"] for m in models if m["id"] != new_id]
        reordered = self.client.post(
            "/api/models/reorder", json={"ordered_ids": reversed_ids}
        )
        self.assertEqual(reordered.status_code, 200)
        self.assertEqual(reordered.json()[0]["id"], new_id)
        self.assertEqual(reordered.json()[0]["priority_order"], 1)

        deleted = self.client.delete(f"/api/models/{new_id}")
        self.assertEqual(deleted.status_code, 200)

        after_delete = self.client.get("/api/models").json()
        self.assertEqual(len(after_delete), 8)
        self.assertEqual([m["priority_order"] for m in after_delete], list(range(1, 9)))

    def test_select_candidates_free_first_and_pinned(self):
        sample = [
            {"id": 1, "tier": "paid", "is_enabled": True, "priority_order": 1},
            {"id": 2, "tier": "local", "is_enabled": True, "priority_order": 2},
            {"id": 3, "tier": "free", "is_enabled": True, "priority_order": 3},
            {"id": 4, "tier": "free", "is_enabled": False, "priority_order": 4},
        ]
        free_first = select_candidates(sample, "free_first")
        self.assertEqual([m["id"] for m in free_first], [3, 2, 1])

        pinned = select_candidates(sample, "pinned", pinned_model_id=4)
        self.assertEqual([m["id"] for m in pinned], [4])

    def test_probe_test_and_pre_token_fallback_streaming(self):
        # Disable seeded models so only our deterministic test models run
        for m in self.client.get("/api/models").json():
            self.client.patch(f"/api/models/{m['id']}", json={"is_enabled": False})

        # Model A: fails with 429
        m_fail = self.client.post(
            "/api/models",
            json={
                "display_name": "Failing Upstream",
                "provider_type": "openai_compat",
                "model_id": "fail-model",
                "base_url": f"http://127.0.0.1:{self.mock_port}/fail429",
                "api_key": "sk-test-fail-1234",
                "tier": "free",
                "is_enabled": True,
            },
        ).json()

        # Model B: succeeds via mock SSE
        m_ok = self.client.post(
            "/api/models",
            json={
                "display_name": "Healthy Mock LLM",
                "provider_type": "openai_compat",
                "model_id": "ok-model",
                "base_url": f"http://127.0.0.1:{self.mock_port}/ok",
                "api_key": "sk-test-ok-1234",
                "tier": "local",
                "is_enabled": True,
                "input_cost_per_million": 2,
                "output_cost_per_million": 4,
            },
        ).json()

        # Test probe endpoint
        probe_res = self.client.post(f"/api/models/{m_ok['id']}/test")
        self.assertEqual(probe_res.status_code, 200)
        self.assertTrue(probe_res.json()["ok"])

        # Stream chat -> should skip m_fail (429) seamlessly and stream from m_ok
        with self.client.stream(
            "POST",
            "/api/chat/stream",
            json={
                "chat_id": None,
                "message": "Selam",
                "routing_mode": "priority",
                "pinned_model_id": None,
                "system_prompt": "Test system prompt",
            },
        ) as resp:
            self.assertEqual(resp.status_code, 200)
            raw_sse = resp.read().decode("utf-8")

        self.assertIn("event: meta", raw_sse)
        self.assertIn("Healthy Mock LLM", raw_sse)
        self.assertIn("Failing Upstream", raw_sse)
        self.assertIn("Merhaba ", raw_sse)
        self.assertIn("OmniChat!", raw_sse)
        self.assertIn("event: done", raw_sse)

        # Verify persistence and export
        chats = self.client.get("/api/chats").json()
        self.assertEqual(len(chats), 1)
        chat_id = chats[0]["id"]
        detail = self.client.get(f"/api/chats/{chat_id}").json()
        self.assertEqual(len(detail["messages"]), 2)
        self.assertEqual(detail["messages"][1]["content"], "Merhaba OmniChat!")
        self.assertGreater(detail["messages"][1]["prompt_token_count"], 0)
        self.assertGreater(detail["messages"][1]["estimated_cost_usd"], 0)
        self.assertEqual(detail["messages"][1]["fallback_logs"][0]["model_id"], m_fail["id"])

        md_export = self.client.get(f"/api/chats/{chat_id}/export?format=markdown")
        self.assertEqual(md_export.status_code, 200)
        self.assertIn("Merhaba OmniChat!", md_export.text)

        del_res = self.client.delete(f"/api/chats/{chat_id}")
        self.assertEqual(del_res.status_code, 200)

    def test_download_project_zip(self):
        import io
        import zipfile

        res = self.client.get("/omnichat.zip")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.headers.get("content-type"), "application/zip")
        with zipfile.ZipFile(io.BytesIO(res.content), "r") as zf:
            names = set(zf.namelist())
            self.assertIn("OmniChat/app/main.py", names)
            self.assertIn("OmniChat/static/index.html", names)
            self.assertIn("OmniChat/requirements.txt", names)
            self.assertIn("OmniChat/README.md", names)
            self.assertFalse(any(".db" in n or "__pycache__" in n for n in names))

    def test_arena_cooldown_search_regenerate_and_openai_proxy(self):
        for m in self.client.get("/api/models").json():
            self.client.patch(f"/api/models/{m['id']}", json={"is_enabled": False})

        m_fail429 = self.client.post(
            "/api/models",
            json={
                "display_name": "Rate Limited Model",
                "provider_type": "openai_compat",
                "model_id": "rl-model",
                "base_url": f"http://127.0.0.1:{self.mock_port}/fail429",
                "api_key": "sk-rl-1234",
                "tier": "free",
                "is_enabled": True,
                "temperature": 0.4,
                "max_tokens": 1024,
            },
        ).json()

        m_ok_a = self.client.post(
            "/api/models",
            json={
                "display_name": "Mock Alpha",
                "provider_type": "openai_compat",
                "model_id": "alpha-model",
                "base_url": f"http://127.0.0.1:{self.mock_port}/ok",
                "api_key": "",
                "tier": "local",
                "is_enabled": True,
            },
        ).json()

        m_ok_b = self.client.post(
            "/api/models",
            json={
                "display_name": "Mock Beta",
                "provider_type": "openai_compat",
                "model_id": "beta-model",
                "base_url": f"http://127.0.0.1:{self.mock_port}/ok",
                "api_key": "",
                "tier": "local",
                "is_enabled": True,
            },
        ).json()

        # 1. Chat stream with attachment -> triggers 429 cooldown on m_fail429, succeeds on m_ok_a
        with self.client.stream(
            "POST",
            "/api/chat/stream",
            json={
                "chat_id": None,
                "message": "Analiz et",
                "routing_mode": "priority",
                "attachments": [
                    {
                        "name": "app.py",
                        "mime_type": "text/x-python",
                        "kind": "text",
                        "data": "print('hello')",
                    }
                ],
                "temperature": 0.2,
            },
        ) as resp:
            self.assertEqual(resp.status_code, 200)
            sse1 = resp.read().decode("utf-8")
        self.assertIn("Mock Alpha", sse1)
        self.assertIn("token_count", sse1)

        # Verify cooldown_until was set on m_fail429
        models_after = {m["id"]: m for m in self.client.get("/api/models").json()}
        self.assertGreater(models_after[m_fail429["id"]]["cooldown_until"], 0)

        # 2. Chat search endpoint
        found = self.client.get("/api/chats?q=Analiz").json()
        self.assertEqual(len(found), 1)
        not_found = self.client.get("/api/chats?q=BulunamayanKelimeXYZ").json()
        self.assertEqual(len(not_found), 0)

        # 3. Edit & Regenerate user message
        chat_id = found[0]["id"]
        detail = self.client.get(f"/api/chats/{chat_id}").json()
        user_msg_id = detail["messages"][0]["id"]
        with self.client.stream(
            "POST",
            f"/api/chats/{chat_id}/messages/{user_msg_id}/regenerate",
            json={"routing_mode": "priority", "new_content": "Yeni soru"},
        ) as regen_resp:
            self.assertEqual(regen_resp.status_code, 200)
            regen_sse = regen_resp.read().decode("utf-8")
        self.assertIn("event: done", regen_sse)
        updated_detail = self.client.get(f"/api/chats/{chat_id}").json()
        self.assertEqual(updated_detail["messages"][0]["content"], "Yeni soru")

        # 4. Concurrent Arena comparison stream
        with self.client.stream(
            "POST",
            "/api/arena/stream",
            json={
                "message": "Kıyasla",
                "model_ids": [m_ok_a["id"], m_ok_b["id"]],
            },
        ) as arena_resp:
            self.assertEqual(arena_resp.status_code, 200)
            arena_sse = arena_resp.read().decode("utf-8")
        self.assertIn("event: arena_start", arena_sse)
        self.assertIn("event: arena_done", arena_sse)
        self.assertIn("event: arena_complete", arena_sse)

        # 5. OpenAI-compatible local proxy (/v1/models & /v1/chat/completions)
        v1_headers = {"Authorization": "Bearer test-api-token"}
        v1_models = self.client.get("/v1/models", headers=v1_headers)
        self.assertEqual(v1_models.status_code, 200)
        self.assertEqual(v1_models.json()["object"], "list")

        v1_chat = self.client.post(
            "/v1/chat/completions",
            json={
                "model": "auto",
                "messages": [{"role": "user", "content": "Hi"}],
                "stream": False,
            },
            headers=v1_headers,
        )
        self.assertEqual(v1_chat.status_code, 200)
        self.assertEqual(
            v1_chat.json()["choices"][0]["message"]["content"], "Merhaba OmniChat!"
        )

    def test_chat_created_event_attachment_only_and_anthropic_params(self):
        from app.providers.anthropic import AnthropicProvider

        # Attachment-only chat request should auto-caption safely and emit chat_created
        for m in self.client.get("/api/models").json():
            self.client.patch(f"/api/models/{m['id']}", json={"is_enabled": False})

        self.client.post(
            "/api/models",
            json={
                "display_name": "Mock Local",
                "provider_type": "openai_compat",
                "model_id": "ok-local",
                "base_url": f"http://127.0.0.1:{self.mock_port}/ok",
                "api_key": "",
                "tier": "local",
                "is_enabled": True,
            },
        )

        with self.client.stream(
            "POST",
            "/api/chat/stream",
            json={
                "chat_id": None,
                "message": "   ",
                "routing_mode": "priority",
                "attachments": [
                    {
                        "name": "note.txt",
                        "mime_type": "text/plain",
                        "kind": "text",
                        "data": "hello",
                    }
                ],
            },
        ) as resp:
            self.assertEqual(resp.status_code, 200)
            sse = resp.read().decode("utf-8")
        self.assertIn("event: chat_created", sse)
        self.assertIn("user_message_id", sse)
        self.assertIn("event: done", sse)

        # Verify Anthropic provider module imports cleanly and avoids sending both params
        import inspect

        src = inspect.getsource(AnthropicProvider.stream_chat)
        self.assertIn("if top_p < 1.0 and temperature == 0.7:", src)


if __name__ == "__main__":
    unittest.main()
