"""Abstract base provider interface and shared error/probe/parameter helpers."""

from abc import ABC, abstractmethod
import json
import time
from typing import Any, AsyncIterator, Optional

import httpx


class ProviderError(Exception):
    """Structured upstream failure raised before or during streaming."""

    def __init__(
        self,
        reason: str,
        status_code: Optional[int] = None,
        retryable: bool = True,
    ) -> None:
        super().__init__(reason)
        self.reason = reason
        self.status_code = status_code
        self.retryable = retryable


def require_api_key(model: dict[str, Any]) -> str:
    """Ensure non-local providers have a non-empty API key configured."""
    key = (model.get("api_key") or "").strip()
    if model.get("tier") != "local" and not key:
        raise ProviderError(
            reason="API anahtarı eksik",
            status_code=401,
            retryable=True,
        )
    return key


def resolve_gen_params(
    model: dict[str, Any], overrides: Optional[dict[str, Any]] = None
) -> tuple[float, int, float]:
    """Resolve effective (temperature, max_tokens, top_p) from model defaults + per-request overrides."""
    ov = overrides or {}
    temp = ov.get("temperature")
    if temp is None:
        temp = model.get("temperature", 0.7)
    max_tok = ov.get("max_tokens")
    if max_tok is None:
        max_tok = model.get("max_tokens", 4096)
    top_p = ov.get("top_p")
    if top_p is None:
        top_p = model.get("top_p", 1.0)
    return float(temp), int(max_tok), float(top_p)


def extract_error_detail(raw_body: bytes, status_code: int) -> str:
    """Extract concise human-readable error message from upstream JSON/text."""
    text = raw_body.decode("utf-8", errors="replace").strip()
    if not text:
        return f"HTTP {status_code}"
    try:
        payload = json.loads(text)
        if isinstance(payload, dict):
            err = payload.get("error")
            if isinstance(err, dict):
                msg = err.get("message") or err.get("status") or ""
                if msg:
                    return f"HTTP {status_code}: {str(msg)[:180]}"
            elif isinstance(err, str) and err:
                return f"HTTP {status_code}: {err[:180]}"
            msg = payload.get("message") or payload.get("detail")
            if msg:
                return f"HTTP {status_code}: {str(msg)[:180]}"
    except json.JSONDecodeError:
        pass
    return f"HTTP {status_code}: {text[:180]}"


class BaseProvider(ABC):
    """Abstract contract for all LLM provider adapters."""

    @abstractmethod
    async def stream_chat(
        self,
        client: httpx.AsyncClient,
        model: dict[str, Any],
        messages: list[dict[str, Any]],
        system_prompt: str,
        gen_params: Optional[dict[str, Any]] = None,
    ) -> AsyncIterator[str]:
        """Yield text token chunks from the upstream provider."""
        raise NotImplementedError

    async def test_connection(
        self,
        client: httpx.AsyncClient,
        model: dict[str, Any],
    ) -> tuple[bool, int, str]:
        """Send a lightweight health probe ('Reply with OK only') and measure latency."""
        started = time.perf_counter()
        try:
            chunks: list[str] = []
            async for chunk in self.stream_chat(
                client=client,
                model=model,
                messages=[{"role": "user", "content": "Reply with OK only"}],
                system_prompt="You are a health check probe. Reply with OK only.",
            ):
                chunks.append(chunk)
                if sum(len(c) for c in chunks) >= 32:
                    break
            latency_ms = max(1, int((time.perf_counter() - started) * 1000))
            output = "".join(chunks).strip()
            if not output:
                return False, latency_ms, "Bağlantı kuruldu ancak model boş yanıt döndürdü."
            return True, latency_ms, f"Bağlantı başarılı ({output[:24]})"
        except ProviderError as exc:
            latency_ms = max(1, int((time.perf_counter() - started) * 1000))
            return False, latency_ms, exc.reason
        except httpx.TimeoutException:
            latency_ms = max(1, int((time.perf_counter() - started) * 1000))
            return False, latency_ms, "Zaman aşımı (Timeout)"
        except httpx.RequestError as exc:
            latency_ms = max(1, int((time.perf_counter() - started) * 1000))
            return False, latency_ms, f"Ağ bağlantı hatası: {type(exc).__name__}"
        except Exception as exc:
            latency_ms = max(1, int((time.perf_counter() - started) * 1000))
            return False, latency_ms, f"Beklenmeyen hata: {str(exc)[:120]}"
