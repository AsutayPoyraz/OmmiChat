"""Provider adapters package."""

from app.providers.anthropic import AnthropicProvider
from app.providers.base import BaseProvider, ProviderError
from app.providers.gemini import GeminiProvider
from app.providers.openai_compat import OpenAICompatProvider

PROVIDERS: dict[str, BaseProvider] = {
    "gemini": GeminiProvider(),
    "anthropic": AnthropicProvider(),
    "openai_compat": OpenAICompatProvider(),
}


def get_provider(provider_type: str) -> BaseProvider:
    provider = PROVIDERS.get(provider_type)
    if not provider:
        raise ProviderError(
            reason=f"Desteklenmeyen sağlayıcı türü: {provider_type}",
            status_code=400,
        )
    return provider


__all__ = [
    "BaseProvider",
    "ProviderError",
    "GeminiProvider",
    "AnthropicProvider",
    "OpenAICompatProvider",
    "get_provider",
]
