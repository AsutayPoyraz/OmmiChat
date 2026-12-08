"""Pydantic v2 schemas, API key masking, and URL validation for OmniChat."""

import ipaddress
from typing import Literal, Optional
from urllib.parse import urlparse

from pydantic import BaseModel, Field, field_validator


ProviderType = Literal["gemini", "anthropic", "openai_compat"]
TierType = Literal["free", "paid", "local"]
RoutingMode = Literal["priority", "free_first", "pinned"]

_BLOCKED_METADATA_HOSTS = {
    "metadata.google.internal",
    "metadata",
    "169.254.169.254",
    "100.100.100.200",
}


def mask_api_key(api_key: str | None) -> str:
    """Return a masked representation of an API key (e.g. AIza...9xQp)."""
    if not api_key:
        return ""
    stripped = api_key.strip()
    if not stripped:
        return ""
    if len(stripped) <= 8:
        return "••••"
    return f"{stripped[:4]}...{stripped[-4:]}"


def validate_provider_base_url(value: str) -> str:
    """Validate that base_url uses HTTP(S) and does not point to cloud metadata endpoints."""
    cleaned = value.strip().rstrip("/")
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("Geçerli bir http:// veya https:// temel URL girilmelidir.")

    hostname = (parsed.hostname or "").lower()
    if not hostname:
        raise ValueError("URL içinde geçerli bir alan adı bulunamadı.")

    if hostname in _BLOCKED_METADATA_HOSTS:
        raise ValueError("Bu hedef adres güvenlik nedeniyle engellendi.")

    try:
        ip_obj = ipaddress.ip_address(hostname)
        if ip_obj.is_link_local or ip_obj.is_multicast:
            raise ValueError("Bağlantı-yerel veya multicast IP adreslerine izin verilmez.")
    except ValueError as exc:
        if "adreslerine izin verilmez" in str(exc):
            raise

    return cleaned


class ModelCreate(BaseModel):
    display_name: str = Field(..., min_length=1, max_length=120)
    provider_type: ProviderType
    model_id: str = Field(..., min_length=1, max_length=200)
    base_url: str = Field(..., min_length=4, max_length=500)
    api_key: str = Field(default="", max_length=500)
    tier: TierType = "free"
    is_enabled: bool = True

    @field_validator("display_name", "model_id")
    @classmethod
    def strip_required(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Bu alan boş bırakılamaz.")
        return cleaned

    @field_validator("base_url")
    @classmethod
    def check_base_url(cls, v: str) -> str:
        return validate_provider_base_url(v)

    @field_validator("api_key")
    @classmethod
    def strip_api_key(cls, v: str) -> str:
        return v.strip()


class ModelUpdate(BaseModel):
    display_name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    provider_type: Optional[ProviderType] = None
    model_id: Optional[str] = Field(default=None, min_length=1, max_length=200)
    base_url: Optional[str] = Field(default=None, min_length=4, max_length=500)
    api_key: Optional[str] = Field(default=None, max_length=500)
    tier: Optional[TierType] = None
    is_enabled: Optional[bool] = None

    @field_validator("display_name", "model_id")
    @classmethod
    def strip_optional(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Bu alan boş bırakılamaz.")
        return cleaned

    @field_validator("base_url")
    @classmethod
    def check_base_url(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        return validate_provider_base_url(v)

    @field_validator("api_key")
    @classmethod
    def strip_api_key(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        return v.strip()


class ModelOut(BaseModel):
    id: int
    display_name: str
    provider_type: ProviderType
    model_id: str
    base_url: str
    api_key: str
    has_api_key: bool
    tier: TierType
    is_enabled: bool
    priority_order: int
    avg_latency_ms: int
    success_count: int
    fail_count: int


class ReorderRequest(BaseModel):
    ordered_ids: list[int] = Field(..., min_length=1)


class TestResponse(BaseModel):
    ok: bool
    latency_ms: int
    message: str


class ChatStreamRequest(BaseModel):
    chat_id: Optional[int] = None
    message: str = Field(..., min_length=1, max_length=32000)
    routing_mode: RoutingMode = "priority"
    pinned_model_id: Optional[int] = None
    system_prompt: Optional[str] = Field(default=None, max_length=8000)

    @field_validator("message")
    @classmethod
    def strip_message(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Mesaj boş olamaz.")
        return cleaned


class ChatSummaryOut(BaseModel):
    id: int
    title: str
    system_prompt: str
    created_at: float
    message_count: int = 0


class FallbackLogItem(BaseModel):
    model_id: int
    display_name: str
    reason: str
    status_code: Optional[int] = None


class MessageOut(BaseModel):
    id: int
    chat_id: int
    role: Literal["user", "assistant"]
    content: str
    model_used: str
    latency_ms: int
    fallback_logs: list[FallbackLogItem]
    created_at: float


class ChatDetailOut(BaseModel):
    id: int
    title: str
    system_prompt: str
    created_at: float
    messages: list[MessageOut]


class SystemPromptUpdate(BaseModel):
    system_prompt: str = Field(..., min_length=1, max_length=8000)
