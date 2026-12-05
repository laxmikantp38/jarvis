"""NVIDIA's hosted speech models over gRPC, through the `nvidia-riva-client` package.

This is the only module that touches the network for speech, and the only one
that holds the key. The key is read per call (so one stored this morning works
without a restart), goes into one request header, and is scrubbed from every
message that leaves here.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

from aos.ports.media import MediaError

log = logging.getLogger(__name__)

SERVER = "grpc.nvcf.nvidia.com:443"
TTS_FUNCTION = "877104f7-e885-42b9-8de8-f6e4c6303969"
PARAKEET_FUNCTION = "71203149-d3b7-4460-8231-1be2543a1fca"
WHISPER_FUNCTION = "b702f636-f60c-4a3d-a6f4-f3568c13bd7d"
FUNCTIONS = {"parakeet": PARAKEET_FUNCTION, "whisper": WHISPER_FUNCTION}
TTS_RATE = 22_050
SYNTH_TIMEOUT = 90.0
RECOGNISE_TIMEOUT = 120.0
CONFIG_TIMEOUT = 20.0
STREAM_CHUNK = 8192
ASR_LANGUAGE = {"parakeet": {"hi-IN": "hi-IN", "en-US": "en-US", "": "multi"}}
WHISPER_LANGUAGE = {"hi-IN": "hi", "en-US": "en", "": "multi"}


class RivaBackend:
    """Implements SpeechBackend (see nvidia_speech)."""

    def __init__(self, key: Callable[[], str]) -> None:
        self._key = key
        self._clients: dict[tuple[str, str], Any] = {}

    # --- text to speech ----------------------------------------------------------

    def synthesize(self, text: str, voice: str, language: str) -> bytes:
        """Raw 16-bit mono PCM at TTS_RATE for one chunk of text."""
        riva = _riva()
        service = self._service("tts", TTS_FUNCTION)
        pending: Any = None
        try:
            pending = service.synthesize(
                text,
                voice_name=voice,
                language_code=language,
                sample_rate_hz=TTS_RATE,
                encoding=riva.client.AudioEncoding.LINEAR_PCM,
                future=True,
            )
            return bytes(pending.result(timeout=SYNTH_TIMEOUT).audio)
        except Exception as failure:
            _cancel(pending)
            raise self._fail("speech synthesis", failure) from None

    def voices(self) -> list[tuple[str, str]]:
        """(full voice name, language) for every voice the server offers."""
        from riva.client.proto import riva_tts_pb2  # noqa: PLC0415 - heavy, and only here

        service = self._service("tts", TTS_FUNCTION)
        try:
            config = service.stub.GetRivaSynthesisConfig(
                riva_tts_pb2.RivaSynthesisConfigRequest(),
                metadata=service.auth.get_auth_metadata(),
                timeout=CONFIG_TIMEOUT,
            )
        except Exception as failure:
            raise self._fail("listing voices", failure) from None
        found: list[tuple[str, str]] = []
        for model in config.model_config:
            parameters = model.parameters
            prefix = parameters.get("voice_name", "")
            for entry in parameters.get("subvoices", "").split(","):
                name = entry.split(":", 1)[0].strip()
                if not name or "." not in name:
                    continue
                found.append((f"{prefix}.{name}", _language_of(name)))
        return found

    # --- speech to text ----------------------------------------------------------

    def recognize(
        self, model: str, wav: Path, language: str, timeout: float | None = None
    ) -> tuple[str, float | None]:
        """(words, average confidence or None) of a 16 kHz mono WAV; 'parakeet' or 'whisper'."""
        riva = _riva()
        code = (WHISPER_LANGUAGE if model == "whisper" else ASR_LANGUAGE["parakeet"]).get(
            language, "multi"
        )
        config = riva.client.RecognitionConfig(
            language_code=code, max_alternatives=1, enable_automatic_punctuation=True
        )
        riva.client.add_audio_file_specs_to_config(config, str(wav))
        service = self._service("asr", FUNCTIONS[model])
        data = wav.read_bytes()
        pending: Any = None
        try:
            pending = service.offline_recognize(data, config, future=True)
            reply = pending.result(timeout=timeout or RECOGNISE_TIMEOUT)
        except Exception as failure:
            _cancel(pending)
            raise self._fail(f"{model} transcription", failure) from None
        best = [r.alternatives[0] for r in reply.results if r.alternatives]
        text = " ".join(a.transcript.strip() for a in best).strip()
        scores = [a.confidence for a in best if a.confidence > 0]
        return text, (sum(scores) / len(scores) if scores else None)

    # --- cheap reachability checks, for the capability report -----------------------

    def check(self, what: str) -> str:
        """Ask a service for its own configuration; raises MediaError if it will not answer."""
        if what == "tts":
            return f"{len(self.voices())} voices listed"
        from riva.client.proto import riva_asr_pb2  # noqa: PLC0415

        service = self._service("asr", FUNCTIONS[what])
        try:
            reply = service.stub.GetRivaSpeechRecognitionConfig(
                riva_asr_pb2.RivaSpeechRecognitionConfigRequest(),
                metadata=service.auth.get_auth_metadata(),
                timeout=CONFIG_TIMEOUT,
            )
        except Exception as failure:
            raise self._fail(f"{what} check", failure) from None
        return f"{len(reply.model_config)} model configurations listed"

    # --- plumbing ---------------------------------------------------------------

    def _service(self, kind: str, function: str) -> Any:
        key = self._key()
        if not key:
            msg = "no NVIDIA key is stored; add nvidia_api_key on the AI Control Center"
            raise MediaError(msg)
        cached = self._clients.get((kind, function))
        if cached is not None and cached[0] == key:
            return cached[1]
        if cached is not None:  # the key changed: let go of the old connection
            _close(cached[1])
        riva = _riva()
        auth = riva.client.Auth(
            None, True, SERVER, [["function-id", function], ["authorization", f"Bearer {key}"]]
        )
        service = (
            riva.client.SpeechSynthesisService(auth)
            if kind == "tts"
            else riva.client.ASRService(auth)
        )
        self._clients[(kind, function)] = (key, service)
        return service

    def _fail(self, what: str, failure: Exception) -> MediaError:
        """A plain error that never carries the key, whatever gRPC put in it."""
        detail = _detail(failure).replace(self._key() or "\0", "[hidden]")
        log.warning("%s failed: %s", what, detail)
        return MediaError(f"{what} failed: {detail}")


def _cancel(pending: Any) -> None:
    """Stop a request that timed out or failed so it does not keep running server-side."""
    if pending is not None:
        try:
            pending.cancel()
        except Exception:  # best effort
            log.debug("could not cancel a speech request", exc_info=True)


def _close(service: Any) -> None:
    try:
        service.auth.channel.close()
    except Exception:  # best effort
        log.debug("could not close a speech channel", exc_info=True)


def _detail(failure: Exception) -> str:
    code = getattr(failure, "code", None)
    details = getattr(failure, "details", None)
    if callable(code) and callable(details):
        return f"{code().name}: {details()}"[:300]
    if type(failure).__name__ == "FutureTimeoutError":
        return "the service did not answer in time"
    return str(failure)[:300] or type(failure).__name__


def _language_of(voice: str) -> str:
    """'HI-IN.Aria' -> 'hi-IN'."""
    head = voice.split(".", 1)[0]
    language, _, region = head.partition("-")
    return f"{language.lower()}-{region}" if region else head


def _riva() -> Any:
    import riva.client  # noqa: PLC0415 - imports grpc; only wanted when a call is made

    return riva
