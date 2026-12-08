# OmniChat

[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![SQLite WAL](https://img.shields.io/badge/SQLite-WAL%20Mode-003B57?style=for-the-badge&logo=sqlite&logoColor=white)](https://www.sqlite.org/wal.html)
[![Zero Build](https://img.shields.io/badge/Frontend-Zero%20Build-4285F4?style=for-the-badge)](https://tailwindcss.com/)
[![License: MIT](https://img.shields.io/badge/License-MIT-9b72cb?style=for-the-badge)](LICENSE)

**OmniChat**, dünya genelindeki tüm ücretsiz ve ücretli yapay zeka sağlayıcılarını (Google Gemini, Groq, NVIDIA NIM, OpenRouter, Cerebras, DeepSeek, Mistral, OpenAI, Anthropic Claude ve yerel Ollama / LM Studio) tek bir **Google Gemini tarzı** koyu arayüzde birleştiren, açık kaynaklı ve sıfır derleme (zero-build) gereksinimli **Evrensel Yapay Zeka Yönlendiricisi**dir.

---

## Temel Özellikler

| Özellik | Açıklama |
| :--- | :--- |
| **Akıllı Öncelik ve Otomatik Yedekleme (Auto Fallback)** | Bir model `401`, `403`, `429`, `500`, bağlantı hatası veya eksik API anahtarı nedeniyle yanıt veremezse, ilk token akışı başlamadan milisaniyeler içinde sıradaki modele geçer. |
| **Üçlü Yönlendirme Stratejisi** | `Öncelik Sırası (Auto Fallback)`, `Önce Ücretsiz Modeller` (`FREE -> LOCAL -> PAID`) veya tek bir modele sabitleme (`Pinned`). |
| **Canlı Sağlık Testi ve Telemetri** | Tek tıkla `"Reply with OK only"` sağlık testi, milisaniye cinsinden gecikme ölçümü, başarı/hata sayaçları ve mesaj altı atlanan model raporları. |
| **Sürükle-Bırak & Ok Tuşlarıyla Sıralama** | Modelleri öncelik sırasına göre sürükleyip bırakın veya `▲` / `▼` düğmeleriyle anında yeniden sıralayın. |
| **Tek Adaptörlü Çoklu Sağlayıcı Mimarisi** | Google Gemini (`:streamGenerateContent`), Anthropic Claude (`Messages SSE`) ve tüm OpenAI-uyumlu uç noktalar için birleşik asenkron SSE istemcisi. |
| **Sıfır Derleme (Zero-Build) Arayüz** | Node.js, Webpack veya Vite gerekmez. Marked.js, Highlight.js ve Tailwind CDN ile tek `uvicorn` komutuyla anında çalışır. |
| **SQLite WAL Kalıcılığı & Dışa Aktarma** | Tüm sohbetler, mesajlar, sistem komutları ve maskelenmiş API anahtarları yerel SQLite WAL veritabanında saklanır; Markdown/JSON olarak indirilebilir. |

---

## Sistem Mimarisi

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

## 3 Adımda Hızlı Başlangıç

### 1. Depoyu Klonlayın
```bash
git clone https://github.com/your-username/OmniChat.git
cd OmniChat
```

### 2. Bağımlılıkları Yükleyin (Python 3.10+)
```bash
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### 3. Uygulamayı Başlatın
```bash
uvicorn app.main:app --reload
```
Tarayıcınızda **`http://127.0.0.1:8000`** adresini açın. Sol alt menüdeki **"⚡ Model Sıralaması & API"** düğmesinden API anahtarlarınızı ekleyip hemen sohbete başlayabilirsiniz.

---

## Ücretsiz API Anahtarı Kaynakları

OmniChat varsayılan olarak 5 ücretsiz bulut modelini önceden yapılandırılmış şekilde sunar:

- **Google Gemini (AI Studio):** [https://aistudio.google.com/apikey](https://aistudio.google.com/apikey)
- **Groq Console (Llama 3.3 70B):** [https://console.groq.com/keys](https://console.groq.com/keys)
- **NVIDIA NIM (DeepSeek R1 & Llama):** [https://build.nvidia.com/](https://build.nvidia.com/)
- **OpenRouter (Auto Free):** [https://openrouter.ai/keys](https://openrouter.ai/keys)
- **Cerebras Cloud (Ultra Hızlı Llama):** [https://cloud.cerebras.ai/](https://cloud.cerebras.ai/)
- **Yerel Modeller (Anahtar Gerektirmez):** [Ollama](https://ollama.com/) (`http://localhost:11434/v1`) veya [LM Studio](https://lmstudio.ai/) (`http://localhost:1234/v1`)

---

## Testleri Çalıştırma

```bash
python -m unittest discover -s tests -v
```
