"""Provider-key encryption and OpenAI-compatible API token configuration."""

import os
from dataclasses import dataclass

from cryptography.fernet import Fernet, InvalidToken


ENCRYPTED_PREFIX = "enc:v1:"


class SecurityConfigurationError(RuntimeError):
    """Raised when required server-side security settings are missing or invalid."""


@dataclass(frozen=True)
class SecurityConfig:
    api_token: str
    fernet: Fernet


def get_security_config() -> SecurityConfig:
    master_key = os.environ.get("OMNICHAT_MASTER_KEY", "")
    if not master_key:
        raise SecurityConfigurationError("OMNICHAT_MASTER_KEY is required.")

    try:
        key_bytes = master_key.encode("ascii")
        fernet = Fernet(key_bytes)
    except (UnicodeEncodeError, ValueError) as exc:
        raise SecurityConfigurationError(
            "OMNICHAT_MASTER_KEY must be a valid Fernet key."
        ) from exc

    return SecurityConfig(
        api_token=os.environ.get("OMNICHAT_API_TOKEN", ""),
        fernet=fernet,
    )


def encrypt_api_key(value: str) -> str:
    if not value:
        return ""
    config = get_security_config()
    return ENCRYPTED_PREFIX + config.fernet.encrypt(value.encode("utf-8")).decode("ascii")


def decrypt_api_key(value: str) -> str:
    if not value:
        return ""
    if not value.startswith(ENCRYPTED_PREFIX):
        return value
    config = get_security_config()
    try:
        return config.fernet.decrypt(value[len(ENCRYPTED_PREFIX):].encode("ascii")).decode("utf-8")
    except (InvalidToken, UnicodeDecodeError) as exc:
        raise SecurityConfigurationError(
            "Could not decrypt a stored provider key; verify OMNICHAT_MASTER_KEY."
        ) from exc
