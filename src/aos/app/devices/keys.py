"""This computer's own signing key, and checking what another computer signed.

An Ed25519 pair made here. The private half lives only in this computer's credential store and is
never sent, shown or logged. A computer's id is the hash of its public key, so an id cannot be
claimed without the key.
"""

from __future__ import annotations

import hashlib
import re
from typing import Protocol

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

from aos.common.logging_setup import register_secret

ID_CHARS = 32
PUBLIC = re.compile(r"[0-9a-f]{64}")
IDENT = re.compile(r"[0-9a-f]{32}")
SIGNATURE = re.compile(r"[0-9a-f]{128}")


class Secrets(Protocol):
    def get(self, name: str) -> str | None: ...
    def set(self, name: str, value: str) -> None: ...


class KeyUnavailable(RuntimeError):
    """The key could not be read or kept; nothing may be signed."""


def id_of(public: str) -> str:
    return hashlib.sha256(bytes.fromhex(public)).hexdigest()[:ID_CHARS]


def fingerprint(ident: str) -> str:
    """The first half of an id in groups of four: what he compares on the two screens."""
    return " ".join(ident[i : i + 4] for i in range(0, 16, 4))


class Identity:
    def __init__(self, private: Ed25519PrivateKey) -> None:
        self._private = private
        self.public = private.public_key().public_bytes_raw().hex()
        self.id = id_of(self.public)

    def sign(self, data: bytes) -> str:
        return self._private.sign(data).hex()

    def __repr__(self) -> str:
        return f"Identity({self.id})"


def signed_by(public: str, signature: str, data: bytes) -> bool:
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(public)).verify(
            bytes.fromhex(signature), data
        )
    except (InvalidSignature, ValueError):
        return False
    return True


def load(secrets: Secrets, name: str) -> Identity | None:
    """The kept key, or None when there is none (or the credential store does not answer)."""
    kept = secrets.get(name)
    if not kept:
        return None
    register_secret(kept)
    try:
        return Identity(Ed25519PrivateKey.from_private_bytes(bytes.fromhex(kept)))
    except ValueError:
        raise KeyUnavailable("This computer's key in the credential store is damaged.") from None


def create(secrets: Secrets, name: str) -> Identity:
    """A new key, written and read back before it is used."""
    private = Ed25519PrivateKey.generate()
    value = private.private_bytes_raw().hex()
    register_secret(value)
    try:
        secrets.set(name, value)
        kept = secrets.get(name)
    except Exception:
        kept = None  # no detail: it could carry the key
    if kept != value:
        raise KeyUnavailable("The key could not be kept in this computer's credential store.")
    return Identity(private)
