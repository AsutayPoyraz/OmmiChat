# OmniChat

[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![SQLite WAL](https://img.shields.io/badge/SQLite-WAL%20Mode-003B57?style=for-the-badge&logo=sqlite&logoColor=white)](https://www.sqlite.org/wal.html)
[![Zero Build](https://img.shields.io/badge/Frontend-Zero%20Build-4285F4?style=for-the-badge)](https://tailwindcss.com/)
[![License: MIT](https://img.shields.io/badge/License-MIT-9b72cb?style=for-the-badge)](LICENSE)

**OmniChat** is an open-source, zero-build **Universal AI Router & Google Gemini-style Chat Interface** that unifies free and paid LLM providers worldwide (Google Gemini, Groq, NVIDIA NIM, OpenRouter, Cerebras, DeepSeek, Mistral, OpenAI, Anthropic Claude, and local Ollama / LM Studio) inside a single real-time workspace.

---

## Key Features

| Feature | Description |
| :--- | :--- |
| **Priority Routing & 429 Cooldowns** | If a provider fails before the first token (`401`, `403`, `429`, `500`, timeout, connection error, or missing API key), OmniChat seamlessly skips to the next candidate in milliseconds and places rate-limited (`429`) models into an automatic cooldown window. |
| **Multi-Provider Arena Mode** | Run 2–4 selected models side-by-side concurrently on the same prompt and compare output quality, latency (`ms`), and streaming speed (`tok/s`). |
| **Multimodal Attachments** | Drag-and-drop, paste, or upload images (`PNG/JPEG/WEBP/GIF`) and code/text files directly into Gemini, Claude, and OpenAI-compatible models. |
| **Three Routing Modes & Parameters** | Choose `Priority Order (Auto Fallback)`, `Free Models First`, or pin a specific model, with configurable per-model and per-chat `temperature`, `max_tokens`, and `top_p`. |
| **Chat Search, Edit & Regenerate** | Search across titles and message history, edit any user prompt in-place to re-run, or regenerate assistant replies with one click. |
| **OpenAI-Compatible Local Proxy (`/v1`)** | Point VS Code, Cursor, Continue, or any OpenAI SDK client to `http://localhost:8000/v1` to leverage OmniChat's fallback router externally. |
| **One-Click Health Probes & Telemetry** | Run live `"Reply with OK only"` latency checks, track average response times, token totals, and inspect skipped fallback models under assistant replies. |
| **Encrypted Keys & `/v1` Token** | Provider keys are encrypted at rest using a key supplied outside the database; OpenAI-compatible `/v1` access requires a bearer token. The browser UI and `/api` do not require a password. |
| **Chat Folders & Prompt Library** | Group chat history into folders and save reusable prompts for later use. |
| **Usage Estimates** | Configure per-model input/output prices and review approximate token usage and estimated USD costs. |
| **Database Backup & Restore** | Download a consistent SQLite backup and restore a validated backup from the interface. |
| **Drag-and-Drop & Arrow Ranking** | Reorder models by dragging handles or clicking `▲` / `▼` priority controls, with atomic SQLite persistence. |
| **Zero-Build Frontend** | No Node.js, Webpack, or Vite required. Runs directly with Tailwind CSS CDN, Marked.js, Highlight.js, and modular Vanilla ES6+ JavaScript. |
| **SQLite WAL Persistence & Export** | Stores chats, messages, attachments, folders, prompts, and model settings in local SQLite WAL mode, with Markdown/JSON exports. Provider keys are encrypted in SQLite. |

---

## Architecture

```
+-------------------------------------------------------------------+
|               Browser UI (static/index.html + app.js)             |
|   Gemini Dark Canvas (#131314) · SSE Reader · Drag-Drop Ranking   |
+---------------------------------+---------------------------------+
                                  | HTTP / REST + POST /api/chat/stream (SSE)
                                  v
+-------------------------------------------------------------------+
|                  FastAPI Application (app/main.py)                |
|  /api/presets · /api/models · /api/chats · /api/chat/stream       |
+-----------------+-------------------------------+-----------------+
                  |                               |
                  v                               v
+---------------------------------+   +-----------------------------+
|  Router Engine (router_engine)  |   |   SQLite3 WAL (database.py) |
|  - priority / free_first / pin  |   |   - models (priority_order) |
|  - pre-token zero-drop fallback |   |   - chats & messages        |
+-----------------+---------------+   +-----------------------------+
                  |
     +------------+--------------------+--------------------+
     v                                 v                    v
+-------------------+       +--------------------+   +-------------------+
|  GeminiProvider   |       | OpenAICompatProvider|   | AnthropicProvider |
| :streamGenerate   |       | /chat/completions  |   | /v1/messages SSE  |
| Content?alt=sse   |       | Groq/NIM/OpenRouter|   | Claude 3.7 Sonnet |
+-------------------+       +--------------------+   +-------------------+
```

---

## 3-Step Quickstart

### 1. Clone the Repository
```bash
git clone https://github.com/your-username/OmniChat.git
cd OmniChat
```

### 2. Install Dependencies (Python 3.10+)
```bash
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### 3. Configure encryption and API access
Copy `.env.example` to `.env` and replace the `OMNICHAT_MASTER_KEY` placeholder with a generated Fernet key:

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Set a unique random `OMNICHAT_API_TOKEN` if you will connect an OpenAI-compatible client to `/v1`; that token is required for `/v1` requests. Keep `OMNICHAT_MASTER_KEY` safe and backed up separately from the database: losing it makes encrypted provider keys unrecoverable. Do not commit `.env`.

### 4. Start the Server
```bash
uvicorn app.main:app --reload
```
Open **`http://127.0.0.1:8000`**; no browser password is required. The browser UI and `/api` routes are unauthenticated, so keep the server bound to localhost. For remote use, place it behind an HTTPS reverse proxy that provides authentication. The `/v1` bearer token protects only `/v1`, not the browser UI or `/api`.

To connect an OpenAI-compatible client, use `http://127.0.0.1:8000/v1` and send `Authorization: Bearer <OMNICHAT_API_TOKEN>`.

## Usage estimates and backups

Set each model's input and output price in USD per million tokens in **Model Sıralaması & API → Parametre**. OmniChat estimates text tokens from character count; prices are estimates, not provider billing records, and image-token charges may not be reflected. Open **Kullanım** for cumulative totals.

Use **Veritabanını Yedekle** to download a SQLite backup. **Yedekten Geri Yükle** replaces current data after validating the backup. Backups contain encrypted API keys, so keep them private and retain the matching `OMNICHAT_MASTER_KEY`.

---

## Where to Get Free API Keys

OmniChat comes pre-seeded with 5 free-tier cloud providers out of the box:

- **Google Gemini (AI Studio):** [https://aistudio.google.com/apikey](https://aistudio.google.com/apikey)
- **Groq Console (Llama 3.3 70B):** [https://console.groq.com/keys](https://console.groq.com/keys)
- **NVIDIA NIM (DeepSeek R1 & Llama):** [https://build.nvidia.com/](https://build.nvidia.com/)
- **OpenRouter (Auto Free):** [https://openrouter.ai/keys](https://openrouter.ai/keys)
- **Cerebras Cloud (Ultra-Fast Llama):** [https://cloud.cerebras.ai/](https://cloud.cerebras.ai/)
- **Local Models (No API Key Required):** [Ollama](https://ollama.com/) (`http://localhost:11434/v1`) or [LM Studio](https://lmstudio.ai/) (`http://localhost:1234/v1`)

---

## Running Tests

```bash
python -m unittest discover -s tests -v
```
