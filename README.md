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
| **Priority Routing & Auto Fallback** | If a provider fails before the first token (`401`, `403`, `429`, `500`, timeout, connection error, or missing API key), OmniChat seamlessly skips to the next candidate in milliseconds without breaking the SSE stream. |
| **Three Routing Modes** | Choose between `Priority Order (Auto Fallback)`, `Free Models First` (`FREE -> LOCAL -> PAID`), or pin a specific model directly from the top bar. |
| **One-Click Health Probes & Telemetry** | Run live `"Reply with OK only"` latency checks, track average response times and success/failure counts, and inspect skipped fallback models directly under assistant replies. |
| **Drag-and-Drop & Arrow Ranking** | Reorder models by dragging handles or clicking `▲` / `▼` priority controls, with atomic SQLite persistence. |
| **Unified Multi-Provider Adapters** | Dedicated async SSE adapters for Google Gemini (`:streamGenerateContent`), Anthropic Claude (`Messages SSE`), and all OpenAI-compatible endpoints. |
| **Zero-Build Frontend** | No Node.js, Webpack, or Vite required. Runs directly with Tailwind CSS CDN, Marked.js, Highlight.js, and modular Vanilla ES6+ JavaScript. |
| **SQLite WAL Persistence & Export** | Stores models (with masked API key responses), chats, messages, and system prompts in local SQLite WAL mode, with one-click Markdown and JSON chat exports. |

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

### 3. Start the Server
```bash
uvicorn app.main:app --reload
```
Open **`http://127.0.0.1:8000`** in your browser. Click **"⚡ Model Sıralaması & API"** at the bottom of the sidebar to enter your API keys, test connections, and start chatting.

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
