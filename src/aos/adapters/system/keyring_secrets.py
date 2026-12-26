"""Credentials in the OS store — Windows DPAPI via keyring.

Nothing here ever writes a value to a file, a log or an event. Reads are
registered with the log redactor so a leak downstream is masked on the way out.
"""

from __future__ import annotations

import logging

import keyring
from keyring.errors import KeyringError

from aos.common.logging_setup import register_secret

log = logging.getLogger(__name__)

SERVICE = "aos"
_MAX_SINGLE = 1000
_CHUNK_MARKER = "aos-chunked:"


class KeyringSecretStore:
    def __init__(self, service: str = SERVICE) -> None:
        self._service = service

    def get(self, name: str) -> str | None:
        try:
            value = keyring.get_password(self._service, name)
            if value is not None and value.startswith(_CHUNK_MARKER):
                value = self._read_chunks(name, int(value[len(_CHUNK_MARKER):]))
        except KeyringError:
            log.exception("credential store unavailable while reading %s", name)
            return None
        register_secret(value)
        return value

    def set(self, name: str, value: str) -> None:
        # Windows Credential Manager refuses a value over about 1,280 characters
        # (a Google service-account key is longer), so a long value is stored in
        # pieces under name.part0, name.part1, ... with a marker under the name.
        self._drop_chunks(name)
        if len(value) <= _MAX_SINGLE:
            keyring.set_password(self._service, name, value)
        else:
            pieces = [value[i : i + _MAX_SINGLE] for i in range(0, len(value), _MAX_SINGLE)]
            for index, piece in enumerate(pieces):
                keyring.set_password(self._service, f"{name}.part{index}", piece)
            keyring.set_password(self._service, name, f"{_CHUNK_MARKER}{len(pieces)}")
        register_secret(value)
        log.info("stored credential %s", name)

    def delete(self, name: str) -> None:
        self._drop_chunks(name)
        try:
            keyring.delete_password(self._service, name)
        except KeyringError:
            log.info("credential %s was not present", name)
            return
        log.info("revoked credential %s", name)

    def _read_chunks(self, name: str, count: int) -> str | None:
        parts = [keyring.get_password(self._service, f"{name}.part{i}") for i in range(count)]
        if any(part is None for part in parts):
            return None
        return "".join(p for p in parts if p is not None)

    def _drop_chunks(self, name: str) -> None:
        try:
            current = keyring.get_password(self._service, name)
        except KeyringError:
            return
        if current is None or not current.startswith(_CHUNK_MARKER):
            return
        for i in range(int(current[len(_CHUNK_MARKER):])):
            try:
                keyring.delete_password(self._service, f"{name}.part{i}")
            except KeyringError:
                pass
