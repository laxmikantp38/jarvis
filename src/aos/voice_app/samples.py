"""The owner's own recordings of a wake word, kept so it can be recognised in his voice.

One encrypted file on this computer (AES-256-GCM, a new key at every write, the key only in the
OS credential store). They serve the wake word alone: they identify nobody and are never sent
anywhere. Forgetting a word replaces the key too, so an older copy of the file stays shut.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import secrets
from collections.abc import Sequence
from pathlib import Path
from typing import Protocol

from aos.adapters.system.keyring_secrets import KeyringSecretStore
from aos.common.logging_setup import register_secret
from aos.common.paths import data_dir
from aos.voice_app.detector import Detector
from aos.voice_app.match import LEAST_SAMPLES, Matcher, SampleDetector, limit_of

log = logging.getLogger(__name__)

FILE = "samples.enc"
MAGIC = b"AOSWAKE1\n"
NONCE_BYTES = 12
MOST_SAMPLES = 20


class SamplesLocked(RuntimeError):
    """The file is there but cannot be opened, or could not be saved."""


class Secrets(Protocol):
    def get(self, name: str) -> str | None: ...
    def set(self, name: str, value: str) -> None: ...
    def delete(self, name: str) -> None: ...


class WakeSamples:
    def __init__(self, folder: Path, environment: str, keys: Secrets) -> None:
        self.path = folder / FILE
        self._secrets = keys
        self._key_name = f"wake_key_{environment}"
        self._aad = MAGIC + environment.encode()

    @classmethod
    def of(cls, environment: str) -> WakeSamples:
        return cls(data_dir(environment) / "wake", environment, KeyringSecretStore())

    def read(self) -> dict[str, list[bytes]]:
        """word -> its recordings, 16 kHz mono 16-bit."""
        from cryptography.exceptions import InvalidTag
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        try:
            sealed = self.path.read_bytes()
        except FileNotFoundError:
            return {}
        except OSError as failure:
            raise SamplesLocked("The voice samples could not be read.") from failure
        kept = self._secrets.get(self._key_name) or ""
        register_secret(kept)
        start = len(MAGIC) + NONCE_BYTES
        try:
            plain = AESGCM(bytes.fromhex(kept)).decrypt(
                sealed[len(MAGIC) : start], sealed[start:], self._aad
            )
            words = json.loads(plain)
            return {w: [base64.b64decode(s) for s in held] for w, held in words.items()}
        except (InvalidTag, ValueError):
            raise SamplesLocked("The voice samples cannot be opened. Record them again.") from None

    def learn(self, word: str, recordings: Sequence[bytes]) -> None:
        """Replaces what was kept for this word."""
        try:
            words = self.read()
        except SamplesLocked:
            words = {}  # nothing in it can be had back
        words[word] = list(recordings)[:MOST_SAMPLES]
        self._write(words)

    def forget(self, word: str) -> bool:
        """False when there was nothing for it. A file that cannot be opened goes whole."""
        try:
            words = self.read()
        except SamplesLocked:
            words = {word: []}
        if words.pop(word, None) is None:
            return False
        if words:
            self._write(words)
        else:
            try:
                self.path.unlink(missing_ok=True)
            except OSError as failure:
                raise SamplesLocked("The voice samples could not be deleted.") from failure
            self._secrets.delete(self._key_name)
        return True

    def _write(self, words: dict[str, list[bytes]]) -> None:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        key, nonce = secrets.token_bytes(32), secrets.token_bytes(NONCE_BYTES)
        register_secret(key.hex())
        plain = json.dumps({w: [base64.b64encode(s).decode() for s in r] for w, r in words.items()})
        sealed = MAGIC + nonce + AESGCM(key).encrypt(nonce, plain.encode(), self._aad)
        part = self.path.with_name(FILE + ".part")
        before = self._secrets.get(self._key_name)
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            part.write_bytes(sealed)
            self._secrets.set(self._key_name, key.hex())
            os.replace(part, self.path)
        except Exception:
            if before:
                self._secrets.set(self._key_name, before)
            raise SamplesLocked("The voice samples could not be saved.") from None
        finally:
            part.unlink(missing_ok=True)


def with_samples(spotter: Detector, store: WakeSamples, levels: dict[str, float]) -> Detector:
    """The spotter, and beside it his samples of any name that is listened for."""
    try:
        words = store.read()
    except SamplesLocked as failure:
        log.warning("%s The wake word works without them.", failure)
        return spotter
    detector = spotter
    for word, recordings in words.items():
        if word in levels and len(recordings) >= LEAST_SAMPLES:
            detector = SampleDetector(detector, Matcher(recordings), word, limit_of(levels[word]))
    return detector
