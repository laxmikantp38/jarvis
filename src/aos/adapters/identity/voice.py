"""Voice embeddings on this computer: CAM++ through sherpa-onnx. Loaded on first use only."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from aos.adapters.identity.models import VOICE_MODEL, Fetch, _fetch, checked, install
from aos.ports.identity import ModelMissing

RATE = 16_000


class SherpaVoice:
    model = VOICE_MODEL.file

    def __init__(self, folder: Path, fetch: Fetch = _fetch) -> None:
        self._folder = folder
        self._fetch = fetch
        self._extractor: Any = None
        self._lock = threading.Lock()

    def installed(self) -> bool:
        return (self._folder / VOICE_MODEL.file).is_file()

    def install(self) -> None:
        install(VOICE_MODEL, self._folder, self._fetch)

    def embed(self, pcm: bytes) -> tuple[float, ...]:
        import numpy as np

        samples = np.frombuffer(pcm[: len(pcm) // 2 * 2], np.int16).astype(np.float32) / 32768
        with self._lock:
            if self._extractor is None:
                self._extractor = self._load()
            stream = self._extractor.create_stream()
            stream.accept_waveform(RATE, samples)
            stream.input_finished()
            if not self._extractor.is_ready(stream):
                raise ModelMissing("The recording was too short to compare.")
            return tuple(float(x) for x in self._extractor.compute(stream))

    def _load(self) -> Any:
        path = checked(VOICE_MODEL, self._folder)
        try:
            import sherpa_onnx

            return sherpa_onnx.SpeakerEmbeddingExtractor(
                sherpa_onnx.SpeakerEmbeddingExtractorConfig(
                    model=str(path), num_threads=1, provider="cpu"
                )
            )
        except Exception as failure:
            raise ModelMissing("The voice recognition model could not be loaded.") from failure

    def release(self) -> None:
        with self._lock:
            self._extractor = None
