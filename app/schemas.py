"""Pydantic v2 schemas, API key masking, attachment validation, and URL validation for OmniChat."""

import ipaddress
from typing import Any, Literal, Optional
from urllib.parse import urlparse

from pydantic import BaseModel, Field, field_validator, model_validator


ProviderType = Literal["gemini", "anthropic", "openai_compat"]
TierType = Literal["free", "paid", "local"]
RoutingMode = Literal["priority", "free_first", "pinned"]

_BLOCKED_METADATA_HOSTS = {
    "metadata.google.internal",
    "metadata",
    "169.254.169.254",
    "100.100.100.200",
}

ALLOWED_IMAGE_MIMES = {
    "image/png",
    "image/jpeg",
    "image/webp",
    "image/gif",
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


class AttachmentIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    mime_type: str = Field(..., min_length=3, max_length=120)
    kind: Literal["image", "text"]
    data: str = Field(..., min_length=1, max_length=7_000_000)

    @field_validator("mime_type")
    @classmethod
    def check_mime(cls, v: str) -> str:
        cleaned = v.strip().lower()
        return cleaned

    @field_validator("data")
    @classmethod
    def check_payload(cls, v: str, info) -> str:
        kind = info.data.get("kind")
        if kind == "image":
            mime = (info.data.get("mime_type") or "").lower()
            if mime not in ALLOWED_IMAGE_MIMES:
                raise ValueError("Desteklenmeyen görsel formatı (PNG, JPEG, WEBP, GIF).")
            if len(v) > 6_800_000:
                raise ValueError("Görsel eki 5 MB sınırını aşıyor.")
        else:
            if len(v) > 260_000:
                raise ValueError("Metin/kod dosyası 250 KB sınırını aşıyor.")
        return v


class ModelCreate(BaseModel):
    display_name: str = Field(..., min_length=1, max_length=120)
    provider_type: ProviderType
    model_id: str = Field(..., min_length=1, max_length=200)
    base_url: str = Field(..., min_length=4, max_length=500)
    api_key: str = Field(default="", max_length=500)
    tier: TierType = "free"
    is_enabled: bool = True
    temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    max_tokens: int = Field(default=4096, ge=64, le=128000)
    top_p: float = Field(default=1.0, ge=0.0, le=1.0)
    input_cost_per_million: float = Field(default=0.0, ge=0.0, le=100000.0)
    output_cost_per_million: float = Field(default=0.0, ge=0.0, le=100000.0)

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
    temperature: Optional[float] = Field(default=None, ge=0.0, le=2.0)
    max_tokens: Optional[int] = Field(default=None, ge=64, le=128000)
    top_p: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    input_cost_per_million: Optional[float] = Field(default=None, ge=0.0, le=100000.0)
    output_cost_per_million: Optional[float] = Field(default=None, ge=0.0, le=100000.0)
    clear_cooldown: Optional[bool] = None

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
    temperature: float = 0.7
    max_tokens: int = 4096
    top_p: float = 1.0
    input_cost_per_million: float = 0.0
    output_cost_per_million: float = 0.0
    total_prompt_tokens: int = 0
    total_estimated_cost_usd: float = 0.0
    cooldown_until: float = 0.0
    total_tokens: int = 0


class ReorderRequest(BaseModel):
    ordered_ids: list[int] = Field(..., min_length=1)


class TestResponse(BaseModel):
    ok: bool
    latency_ms: int
    message: str


class ChatStreamRequest(BaseModel):
    chat_id: Optional[int] = None
    message: str = Field(default="", max_length=32000)
    routing_mode: RoutingMode = "priority"
    pinned_model_id: Optional[int] = None
    system_prompt: Optional[str] = Field(default=None, max_length=8000)
    attachments: list[AttachmentIn] = Field(default_factory=list, max_length=4)
    temperature: Optional[float] = Field(default=None, ge=0.0, le=2.0)
    max_tokens: Optional[int] = Field(default=None, ge=64, le=128000)
    top_p: Optional[float] = Field(default=None, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def ensure_message_or_attachment(self):
        self.message = self.message.strip()
        if not self.message:
            if not self.attachments:
                raise ValueError("Mesaj veya dosya eki boş olamaz.")
            self.message = "Eklenen dosyaları incele."
        return self


class RegenerateRequest(BaseModel):
    routing_mode: RoutingMode = "priority"
    pinned_model_id: Optional[int] = None
    system_prompt: Optional[str] = Field(default=None, max_length=8000)
    new_content: Optional[str] = Field(default=None, max_length=32000)
    temperature: Optional[float] = Field(default=None, ge=0.0, le=2.0)
    max_tokens: Optional[int] = Field(default=None, ge=64, le=128000)
    top_p: Optional[float] = Field(default=None, ge=0.0, le=1.0)


class ArenaStreamRequest(BaseModel):
    message: str = Field(default="", max_length=32000)
    model_ids: list[int] = Field(..., min_length=2, max_length=4)
    system_prompt: Optional[str] = Field(default=None, max_length=8000)
    attachments: list[AttachmentIn] = Field(default_factory=list, max_length=4)
    temperature: Optional[float] = Field(default=None, ge=0.0, le=2.0)
    max_tokens: Optional[int] = Field(default=None, ge=64, le=128000)
    top_p: Optional[float] = Field(default=None, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def ensure_message_or_attachment(self):
        self.message = self.message.strip()
        if not self.message:
            if not self.attachments:
                raise ValueError("Mesaj veya dosya eki boş olamaz.")
            self.message = "Eklenen dosyaları incele."
        return self


class ChatSummaryOut(BaseModel):
    id: int
    title: str
    system_prompt: str
    created_at: float
    message_count: int = 0
    folder: str = ""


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
    attachments: list[dict[str, Any]] = Field(default_factory=list)
    token_count: int = 0
    prompt_token_count: int = 0
    estimated_cost_usd: float = 0.0
    created_at: float


class ChatDetailOut(BaseModel):
    id: int
    title: str
    system_prompt: str
    created_at: float
    folder: str = ""
    messages: list[MessageOut]


class SystemPromptUpdate(BaseModel):
    system_prompt: str = Field(..., min_length=1, max_length=8000)


class ChatFolderUpdate(BaseModel):
    folder: str = Field(default="", max_length=80)

    @field_validator("folder")
    @classmethod
    def strip_folder(cls, value: str) -> str:
        return value.strip()


class PromptTemplateCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    content: str = Field(..., min_length=1, max_length=8000)

    @field_validator("name", "content")
    @classmethod
    def strip_template_fields(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Bu alan boş bırakılamaz.")
        return cleaned


class PromptTemplateOut(BaseModel):
    id: int
    name: str
    content: str
    created_at: float


class ModelCostOut(BaseModel):
    id: int
    display_name: str
    prompt_tokens: int
    completion_tokens: int
    estimated_cost_usd: float


class UsageSummaryOut(BaseModel):
    prompt_tokens: int
    completion_tokens: int
    estimated_cost_usd: float
    models: list[ModelCostOut]


class OpenAIMessageIn(BaseModel):
    role: str
    content: Any


class OpenAIChatCompletionRequest(BaseModel):
    model: str = "priority"
    messages: list[OpenAIMessageIn] = Field(..., min_length=1)
    stream: bool = False
    temperature: Optional[float] = Field(default=None, ge=0.0, le=2.0)
    max_tokens: Optional[int] = Field(default=None, ge=1, le=128000)
    top_p: Optional[float] = Field(default=None, ge=0.0, le=1.0)
