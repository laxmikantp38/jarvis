"""Reading and checking what the owner types into the registry forms."""

from __future__ import annotations

import re
import urllib.parse

from aos.domain.ai.registry import AiError, Capability, Kind

_RESERVED = ("meta_token_", "youtube_")
_SECRET = re.compile(r"^[a-z0-9_]{2,64}$")


def kind_of(value: str) -> Kind:
    try:
        return Kind(value)
    except ValueError:
        raise AiError(f"unknown provider kind {value!r}") from None


def capability_of(value: str) -> Capability:
    try:
        return Capability(value)
    except ValueError:
        raise AiError(f"unknown capability {value!r}") from None


def clean_url(value: str) -> str:
    parsed = urllib.parse.urlparse(value.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise AiError("the base URL must start with http:// or https://")
    return value.strip().rstrip("/")


def secret_name_for(value: str, slug: str, taken: set[str]) -> str:
    name = value.strip() or f"{slug.replace('-', '_')}_api_key"
    if not _SECRET.match(name):
        raise AiError("the key name may use lowercase letters, digits and underscores only")
    if not name.endswith(("_api_key", "_key")):
        raise AiError("the key name must end in _api_key or _key")
    if name == "telegram_token" or name.startswith(_RESERVED):
        raise AiError(f"{name} is reserved for another integration")
    if name in taken:
        raise AiError(f"another provider already uses the key name {name}")
    return name
