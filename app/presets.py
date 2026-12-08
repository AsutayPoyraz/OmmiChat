"""Ready-to-use provider presets for OmniChat."""

from typing import TypedDict


class ProviderPreset(TypedDict):
    id: str
    name: str
    provider_type: str
    base_url: str
    tier: str
    default_model_id: str
    popular_models: list[str]
    requires_api_key: bool
    docs_url: str


PROVIDER_PRESETS: list[ProviderPreset] = [
    {
        "id": "gemini",
        "name": "Google Gemini",
        "provider_type": "gemini",
        "base_url": "https://generativelanguage.googleapis.com/v1beta",
        "tier": "free",
        "default_model_id": "gemini-3.5-flash-lite",
        "popular_models": [
            "gemini-3.5-flash-lite",
            "gemini-flash-latest",
            "gemini-2.5-pro",
            "gemini-2.5-flash",
        ],
        "requires_api_key": True,
        "docs_url": "https://aistudio.google.com/apikey",
    },
    {
        "id": "groq",
        "name": "Groq",
        "provider_type": "openai_compat",
        "base_url": "https://api.groq.com/openai/v1",
        "tier": "free",
        "default_model_id": "llama-3.3-70b-versatile",
        "popular_models": [
            "llama-3.3-70b-versatile",
            "llama-3.1-8b-instant",
            "qwen/qwen3-32b",
        ],
        "requires_api_key": True,
        "docs_url": "https://console.groq.com/keys",
    },
    {
        "id": "nvidia",
        "name": "NVIDIA NIM",
        "provider_type": "openai_compat",
        "base_url": "https://integrate.api.nvidia.com/v1",
        "tier": "free",
        "default_model_id": "deepseek-ai/deepseek-r1",
        "popular_models": [
            "deepseek-ai/deepseek-r1",
            "meta/llama-3.3-70b-instruct",
            "qwen/qwen2.5-coder-32b-instruct",
        ],
        "requires_api_key": True,
        "docs_url": "https://build.nvidia.com/",
    },
    {
        "id": "openrouter",
        "name": "OpenRouter",
        "provider_type": "openai_compat",
        "base_url": "https://openrouter.ai/api/v1",
        "tier": "free",
        "default_model_id": "openrouter/auto",
        "popular_models": [
            "openrouter/auto",
            "meta-llama/llama-3.3-70b-instruct:free",
            "deepseek/deepseek-r1:free",
        ],
        "requires_api_key": True,
        "docs_url": "https://openrouter.ai/keys",
    },
    {
        "id": "cerebras",
        "name": "Cerebras",
        "provider_type": "openai_compat",
        "base_url": "https://api.cerebras.ai/v1",
        "tier": "free",
        "default_model_id": "llama-3.3-70b",
        "popular_models": [
            "llama-3.3-70b",
            "llama3.1-8b",
            "qwen-3-32b",
        ],
        "requires_api_key": True,
        "docs_url": "https://cloud.cerebras.ai/",
    },
    {
        "id": "deepseek",
        "name": "DeepSeek",
        "provider_type": "openai_compat",
        "base_url": "https://api.deepseek.com/v1",
        "tier": "paid",
        "default_model_id": "deepseek-chat",
        "popular_models": [
            "deepseek-chat",
            "deepseek-reasoner",
        ],
        "requires_api_key": True,
        "docs_url": "https://platform.deepseek.com/api_keys",
    },
    {
        "id": "mistral",
        "name": "Mistral AI",
        "provider_type": "openai_compat",
        "base_url": "https://api.mistral.ai/v1",
        "tier": "free",
        "default_model_id": "mistral-large-latest",
        "popular_models": [
            "mistral-large-latest",
            "mistral-small-latest",
            "codestral-latest",
        ],
        "requires_api_key": True,
        "docs_url": "https://console.mistral.ai/api-keys/",
    },
    {
        "id": "openai",
        "name": "OpenAI",
        "provider_type": "openai_compat",
        "base_url": "https://api.openai.com/v1",
        "tier": "paid",
        "default_model_id": "gpt-4o",
        "popular_models": [
            "gpt-4o",
            "gpt-4o-mini",
            "o3-mini",
        ],
        "requires_api_key": True,
        "docs_url": "https://platform.openai.com/api-keys",
    },
    {
        "id": "anthropic",
        "name": "Anthropic Claude",
        "provider_type": "anthropic",
        "base_url": "https://api.anthropic.com/v1",
        "tier": "paid",
        "default_model_id": "claude-3-7-sonnet-latest",
        "popular_models": [
            "claude-3-7-sonnet-latest",
            "claude-3-5-haiku-latest",
            "claude-3-5-sonnet-latest",
        ],
        "requires_api_key": True,
        "docs_url": "https://console.anthropic.com/settings/keys",
    },
    {
        "id": "ollama",
        "name": "Ollama (Yerel)",
        "provider_type": "openai_compat",
        "base_url": "http://localhost:11434/v1",
        "tier": "local",
        "default_model_id": "llama3.2",
        "popular_models": [
            "llama3.2",
            "qwen2.5-coder:7b",
            "deepseek-r1:8b",
        ],
        "requires_api_key": False,
        "docs_url": "https://ollama.com/",
    },
    {
        "id": "lmstudio",
        "name": "LM Studio (Yerel)",
        "provider_type": "openai_compat",
        "base_url": "http://localhost:1234/v1",
        "tier": "local",
        "default_model_id": "local-model",
        "popular_models": [
            "local-model",
            "qwen2.5-7b-instruct",
            "llama-3.2-3b-instruct",
        ],
        "requires_api_key": False,
        "docs_url": "https://lmstudio.ai/",
    },
]
