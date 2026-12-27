"""Speech to text for the wake gate (and the fallback turn): Groq's hosted Whisper.

Only speech segments are sent, never a continuous stream. Groq's firewall refuses requests
without a User-Agent, so one is always set. The key comes from the OS credential store and is
never logged.
"""

from __future__ import annotations

import io
import json
import time
import urllib.error
import urllib.request
import wave
from uuid import uuid4

from aos.voice_app.wake import SAMPLE_RATE

ENDPOINT = "https://api.groq.com/openai/v1/audio/transcriptions"
MODEL = "whisper-large-v3-turbo"
USER_AGENT = "aos-voice/1.0"
TIMEOUT_S = 6.0
RETRY_AFTER_S = 0.8
"""One retry after a rate limit, a server error or a dropped connection, this long later."""
RETRYABLE = frozenset({408, 429, 500, 502, 503, 504})
SPOKEN = frozenset({"english", "hindi", "en", "hi"})
"""Detected languages a wake can be in; any other transcript is treated as no wake."""


class TranscribeError(RuntimeError):
    """The transcript could not be had; the reason is safe to show."""


def wav_bytes(pcm: bytes, rate: int = SAMPLE_RATE) -> bytes:
    """16-bit mono PCM wrapped as a WAV file, in memory."""
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(pcm)
    return out.getvalue()


def multipart(fields: dict[str, str], audio: bytes) -> tuple[bytes, str]:
    """A multipart/form-data body with the fields and one `file` part; returns (body, type)."""
    boundary = uuid4().hex
    parts: list[bytes] = []
    for name, value in fields.items():
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n'
            f"{value}\r\n".encode()
        )
    parts.append(
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="speech.wav"\r\n'
        "Content-Type: audio/wav\r\n\r\n".encode()
    )
    parts.append(audio)
    parts.append(f"\r\n--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def whisper_language(setting: str) -> str:
    """The voice language setting as Whisper's code: hi for Hindi, en for auto and English."""
    return "hi" if setting.lower().startswith("hi") else "en"


class NoTranscriber:
    """No Groq key: the local wake word and the talk work; nothing can be transcribed here."""

    missing = True

    def transcribe(self, pcm: bytes) -> str:
        raise TranscribeError("no Groq key is set")


class GroqTranscriber:
    def __init__(
        self, key: str, prompt: str = "", endpoint: str = ENDPOINT, language: str = ""
    ) -> None:
        self._key = key
        self._prompt = prompt
        self._endpoint = endpoint
        self._language = language

    def transcribe(self, pcm: bytes) -> str:
        fields = {"model": MODEL, "response_format": "verbose_json", "temperature": "0"}
        if self._prompt:
            fields["prompt"] = self._prompt  # names the wake word, so Whisper spells it right
        if self._language:
            fields["language"] = self._language
        body, content_type = multipart(fields, wav_bytes(pcm))
        request = urllib.request.Request(  # noqa: S310 - a fixed https endpoint
            self._endpoint,
            data=body,
            method="POST",
            headers={
                "Authorization": f"Bearer {self._key}",
                "Content-Type": content_type,
                "User-Agent": USER_AGENT,
            },
        )
        answer = self._send(request)
        if not isinstance(answer, dict):
            return ""
        detected = str(answer.get("language") or "").lower()
        if detected and detected not in SPOKEN:
            return ""  # e.g. Spanish: neither English nor Hindi, so no wake
        return str(answer.get("text", "")).strip()

    def _send(self, request: urllib.request.Request) -> object:
        """The decoded answer; a busy or flaky service gets one more try before giving up."""
        for attempt in (1, 2):
            try:
                with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:  # noqa: S310
                    return json.loads(response.read().decode("utf-8"))
            except urllib.error.HTTPError as failure:
                if attempt == 1 and failure.code in RETRYABLE:
                    time.sleep(RETRY_AFTER_S)
                    continue
                raise TranscribeError(f"transcription refused (HTTP {failure.code})") from failure
            except (urllib.error.URLError, TimeoutError, OSError) as failure:
                if attempt == 1:
                    time.sleep(RETRY_AFTER_S)
                    continue
                raise TranscribeError("transcription service unreachable") from failure
            except json.JSONDecodeError as failure:
                raise TranscribeError("transcription answer unreadable") from failure
        raise TranscribeError("transcription service unreachable")  # not reached
