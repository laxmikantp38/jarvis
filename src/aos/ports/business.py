"""The read-only Business API of a store: a port, so a fixture can stand in until the server has a key."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Protocol

ENDPOINTS = ("summary", "orders", "products", "margin", "health", "stock")
"""The only six things Kabir may ask. All are GET."""


class BusinessApiError(RuntimeError):
    """The Business API could not answer. The message never contains the key."""


class NotConfigured(BusinessApiError):
    """No key is stored here, or the server says the Business API is not configured (503)."""


class Refused(BusinessApiError):
    """The server refused the key or this machine (401, 403)."""


class Unavailable(BusinessApiError):
    """The server could not be reached, was slow, rate limited, or answered with nonsense."""


class BusinessApi(Protocol):
    def get(self, endpoint: str, params: Mapping[str, str] | None = None) -> dict[str, Any]:
        """The whole reply envelope `{ok, generated_at, period, source, data, warnings}`."""
        ...
