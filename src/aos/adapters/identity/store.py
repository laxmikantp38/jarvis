"""The enrolled people on disk: one encrypted file of their own, never the main database.

AES-256-GCM with a fresh nonce for every write; the format, the environment and the key's id are
authenticated with it. The random key lives only in the OS credential store. A missing key or a
file that fails its check leaves the store locked: it is never replaced by a new, empty one.

A deletion changes the key as well, so any older copy of the file (a backup, a synced folder, a
restored disk) can no longer be opened by anybody.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import secrets
import threading
import time
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol

from aos.common.logging_setup import register_secret
from aos.domain.identity.people import (
    Consent,
    Deletion,
    IdentityRefused,
    People,
    Profile,
    Role,
    Template,
)
from aos.ports.identity import StoreLocked

log = logging.getLogger(__name__)

FILE = "identity.enc"
MAGIC = b"AOSID1\n"
KID_BYTES = 8
NONCE_BYTES = 12
KEY_BYTES = 32
HEADER = len(MAGIC) + KID_BYTES + NONCE_BYTES
REPLACE_TRIES = 5
NO_KEY = (
    "The profiles are locked: their key is not in this computer's credential store. Nothing was "
    "changed. Restore the key, or delete all profiles and enrol again."
)
BAD_FILE = (
    "The profiles are locked: the file was changed or is damaged. Nothing was changed. Delete "
    "all profiles and enrol again."
)
NO_KEYRING = "The key could not be kept in this computer's credential store. Nothing was saved."

OLD_KEY_LEFT = (
    "The profiles were saved, but the old key could not be removed yet, so an older copy of the "
    "file could still be opened on this computer. It is tried again the next time they are read."
)
NOT_SAVED = "The profiles could not be saved. Nothing was changed. Try again."

_locks: dict[str, threading.RLock] = {}
_locks_guard = threading.Lock()


class Secrets(Protocol):
    def get(self, name: str) -> str | None: ...
    def set(self, name: str, value: str) -> None: ...
    def delete(self, name: str) -> None: ...


def _lock_for(path: Path) -> threading.RLock:
    """One lock per file, however many stores in this process point at it.

    By its plain absolute path: `resolve()` can answer differently before the folder exists.
    """
    with _locks_guard:
        return _locks.setdefault(os.path.normcase(path.absolute()), threading.RLock())


class EncryptedStore:
    def __init__(self, folder: Path, environment: str, keys: Secrets) -> None:
        self.path = folder / FILE
        self._environment = environment
        self._secrets = keys
        self.key_name = f"identity_key_{environment}"
        self._lock = _lock_for(self.path)

    def exists(self) -> bool:
        return self.path.is_file()

    def read(self) -> People:
        with self._lock:
            sealed = self._bytes()
            return self._open(sealed, self._keys()) if sealed is not None else People()

    def change(self, edit: Callable[[People], People], *, erase: bool = False) -> People:
        with self._lock:
            self._sweep()
            sealed = self._bytes()
            keys = self._keys()
            people = self._open(sealed, keys) if sealed is not None else People()
            changed = replace(edit(people), revision=people.revision + 1)
            if erase or not keys or sealed is None:
                self._write_with_new_key(changed, keys, sealed)
            else:
                kid = sealed[len(MAGIC) : len(MAGIC) + KID_BYTES].hex()
                self._write(self._seal(changed, kid, keys[kid]), sealed)
            return changed

    def start_over(self, people: People) -> None:
        with self._lock:
            self._sweep()
            self.path.unlink(missing_ok=True)
            self._secrets.delete(self.key_name)
            self._write_with_new_key(people, {}, None)

    # ------------------------------------------------------------------ keys

    def _keys(self) -> dict[str, bytes]:
        """Key id -> key. Two only between the steps of a change of key."""
        kept = self._secrets.get(self.key_name) or ""
        found: dict[str, bytes] = {}
        for entry in filter(None, kept.split(";")):
            kid, _, value = entry.partition(":")
            register_secret(value)
            with contextlib.suppress(ValueError):
                key = bytes.fromhex(value)
                if len(key) == KEY_BYTES:
                    found[kid] = key
        return found

    def _keep(self, keys: dict[str, bytes]) -> None:
        """Written, then read back: a file is never sealed with a key that was not kept."""
        for key in keys.values():
            register_secret(key.hex())
        try:
            self._secrets.set(
                self.key_name, ";".join(f"{kid}:{key.hex()}" for kid, key in keys.items())
            )
        except Exception:
            raise StoreLocked(NO_KEYRING) from None  # no detail: it could carry the key
        if self._keys() != keys:
            raise StoreLocked(NO_KEYRING)

    def _write_with_new_key(
        self, people: People, old: dict[str, bytes], sealed: bytes | None
    ) -> None:
        """Both keys are kept until the new file is in place, so a crash loses nothing; the old
        key goes last, and with it every older copy."""
        kid, key = secrets.token_hex(KID_BYTES), secrets.token_bytes(KEY_BYTES)
        current = {}
        if sealed is not None:
            used = sealed[len(MAGIC) : len(MAGIC) + KID_BYTES].hex()
            current = {used: old[used]}
        self._keep({**current, kid: key})
        self._write(self._seal(people, kid, key), sealed)
        try:
            self._keep({kid: key})
        except StoreLocked:
            raise StoreLocked(OLD_KEY_LEFT) from None

    # ------------------------------------------------------------------ the file

    def _bytes(self) -> bytes | None:
        try:
            return self.path.read_bytes()
        except FileNotFoundError:
            return None
        except OSError as failure:
            raise StoreLocked("The profiles could not be read. Try again.") from failure

    def _aad(self, kid: bytes) -> bytes:
        return MAGIC + kid + self._environment.encode()

    def _seal(self, people: People, kid: str, key: bytes) -> bytes:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        ident, nonce = bytes.fromhex(kid), secrets.token_bytes(NONCE_BYTES)
        plain = json.dumps(_to_dict(people), ensure_ascii=False).encode()
        return MAGIC + ident + nonce + AESGCM(key).encrypt(nonce, plain, self._aad(ident))

    def _open(self, sealed: bytes, keys: dict[str, bytes]) -> People:
        from cryptography.exceptions import InvalidTag
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        if len(sealed) <= HEADER or not sealed.startswith(MAGIC):
            raise StoreLocked(BAD_FILE)
        kid = sealed[len(MAGIC) : len(MAGIC) + KID_BYTES]
        nonce = sealed[len(MAGIC) + KID_BYTES : HEADER]
        key = keys.get(kid.hex())
        if key is None:
            raise StoreLocked(NO_KEY)
        try:
            plain = AESGCM(key).decrypt(nonce, sealed[HEADER:], self._aad(kid))
            people = _from_dict(json.loads(plain))
        except (InvalidTag, ValueError, KeyError, TypeError):
            raise StoreLocked(BAD_FILE) from None  # no detail: it could carry the contents
        if len(keys) > 1:  # a change of key was cut short: finish it
            self._keep({kid.hex(): key})
        return people

    def _write(self, sealed: bytes, before: bytes | None) -> None:
        """Beside the file first, on disk, then swapped in whole."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        part = self.path.with_name(f"{FILE}.{secrets.token_hex(4)}.part")
        try:
            with part.open("wb") as out:
                out.write(sealed)
                out.flush()
                os.fsync(out.fileno())
            if self._bytes() != before:
                raise IdentityRefused("The profiles were changed elsewhere. Try again.")
            self._swap(part)
        except OSError as failure:
            raise StoreLocked(NOT_SAVED) from failure
        finally:
            part.unlink(missing_ok=True)

    def _swap(self, part: Path) -> None:
        for attempt in range(REPLACE_TRIES):
            try:
                part.replace(self.path)
                return
            except PermissionError:  # Windows: a scanner holds the file for a moment
                if attempt == REPLACE_TRIES - 1:
                    raise
                time.sleep(0.05 * (attempt + 1))

    def _sweep(self) -> None:
        """Half-written files a crash left behind."""
        for part in self.path.parent.glob(f"{FILE}.*.part"):
            with contextlib.suppress(OSError):
                part.unlink()


# ---------------------------------------------------------------------- the contents


def _template(raw: dict[str, Any] | None) -> Template | None:
    if raw is None:
        return None
    vector = tuple(float(x) for x in raw["vector"])
    return Template(vector, float(raw["spread"]), int(raw["samples"]), str(raw["model"]))


def _raw_template(template: Template | None) -> dict[str, Any] | None:
    if template is None:
        return None
    return {
        "vector": list(template.vector),
        "spread": template.spread,
        "samples": template.samples,
        "model": template.model,
    }


def _to_dict(people: People) -> dict[str, Any]:
    return {
        "revision": people.revision,
        "deletions": [{"at": d.at.isoformat(), "what": d.what} for d in people.deletions],
        "profiles": [
            {
                "id": p.id,
                "name": p.name,
                "role": p.role.value,
                "consent": {
                    "given_by": p.consent.given_by,
                    "at": p.consent.at.isoformat(),
                    "version": p.consent.version,
                    "voice": p.consent.voice,
                    "face": p.consent.face,
                },
                "enrolled_at": p.enrolled_at.isoformat(),
                "voice": _raw_template(p.voice),
                "face": _raw_template(p.face),
                "note": p.note,
            }
            for p in people.profiles
        ],
    }


def _profile(raw: dict[str, Any]) -> Profile:
    consent = raw["consent"]
    return Profile(
        id=str(raw["id"]),
        name=str(raw["name"]),
        role=Role(raw["role"]),
        consent=Consent(
            str(consent["given_by"]),
            datetime.fromisoformat(consent["at"]),
            str(consent["version"]),
            consent["voice"] is True,
            consent["face"] is True,
        ),
        enrolled_at=datetime.fromisoformat(raw["enrolled_at"]),
        voice=_template(raw["voice"]),
        face=_template(raw["face"]),
        note=str(raw["note"]),
    )


def _from_dict(raw: dict[str, Any]) -> People:
    return People(
        profiles=tuple(_profile(p) for p in raw["profiles"]),
        deletions=tuple(
            Deletion(datetime.fromisoformat(d["at"]), str(d["what"])) for d in raw["deletions"]
        ),
        revision=int(raw["revision"]),
    )
