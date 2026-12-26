"""Credentials for the composition root: an environment variable, else the OS keychain."""

from __future__ import annotations

import os

from aos.adapters.system.keyring_secrets import KeyringSecretStore
from aos.common.logging_setup import register_secret


def secret(name: str) -> str:
    """An environment variable of the same name in capitals wins over the keychain."""
    if value := os.environ.get(name.upper(), "").strip():
        register_secret(value)
        return value
    return KeyringSecretStore().get(name) or ""
