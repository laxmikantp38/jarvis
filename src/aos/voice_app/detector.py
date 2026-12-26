"""The keyword detector: sherpa-onnx on this computer, one thread, fed 16 kHz chunks.

Nothing leaves the machine. The libraries load on the first build only, so a voice that is off
(or set to the cloud gate) never pays for them.
"""

from __future__ import annotations

import logging
import tempfile
from array import array
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Protocol

from aos.voice_app import kws_model
from aos.voice_app.keywords import Name, tuning
from aos.voice_app.wake import SAMPLE_RATE

log = logging.getLogger(__name__)


class DetectorUnavailable(RuntimeError):
    """No local detection; the message says why and what to do."""


class Detector(Protocol):
    def feed(self, chunk: bytes) -> str | None:
        """The name heard in the audio so far, or None."""
        ...

    def reset(self) -> None:
        """Forget what was heard."""
        ...


class SherpaDetector:
    def __init__(self, spotter: Any, labels: dict[str, str]) -> None:
        self._spotter = spotter
        self._labels = labels
        self._stream = spotter.create_stream()

    def feed(self, chunk: bytes) -> str | None:
        samples = array("h")
        samples.frombytes(chunk[: len(chunk) - len(chunk) % 2])
        self._stream.accept_waveform(SAMPLE_RATE, array("f", [s / 32768 for s in samples]))
        found: str | None = None
        while self._spotter.is_ready(self._stream):
            self._spotter.decode_stream(self._stream)
            label = self._spotter.get_result(self._stream)
            if label:
                found = found or self._labels.get(label)
                self._spotter.reset_stream(self._stream)
        return found

    def reset(self) -> None:
        self._stream = self._spotter.create_stream()


def keyword_lines(
    names: Sequence[Name], sensitivity: dict[str, float], encode: Any, known: set[str]
) -> tuple[str, dict[str, str]]:
    """The detector's keyword file and label -> name. A name the model cannot spell is left out."""
    lines: list[str] = []
    labels: dict[str, str] = {}
    for name in names:
        score, threshold = tuning(sensitivity.get(name.name, 0.5))
        for phrase in name.phrases:
            pieces = encode(phrase.upper())
            if not pieces or any(piece not in known for piece in pieces):
                log.warning("the wake word model cannot spell %r; it is not listened for", phrase)
                continue
            label = f"k{len(labels)}"
            labels[label] = name.name
            lines.append(f"{' '.join(pieces)} :{score} #{threshold} @{label}\n")
    return "".join(lines), labels


def build_detector(
    names: Sequence[Name], sensitivity: dict[str, float], folder: Path | None = None
) -> SherpaDetector:
    folder = folder or kws_model.model_dir()
    if kws_model.missing(folder):
        raise DetectorUnavailable(f"model not installed, {kws_model.SETUP_HINT}")
    try:
        import sentencepiece
        import sherpa_onnx

        speller = sentencepiece.SentencePieceProcessor(model_file=str(folder / kws_model.BPE))
        table = (folder / kws_model.TOKENS).read_text(encoding="utf-8").splitlines()
        known = {line.rsplit(maxsplit=1)[0] for line in table if line.strip()}
        text, labels = keyword_lines(
            names, sensitivity, lambda p: speller.encode(p, out_type=str), known
        )
        if not labels:
            raise DetectorUnavailable("none of the configured names can be spotted")
        with tempfile.TemporaryDirectory() as scratch:
            keywords = Path(scratch) / "keywords.txt"
            keywords.write_text(text, encoding="utf-8")
            spotter = sherpa_onnx.KeywordSpotter(
                tokens=str(folder / kws_model.TOKENS),
                encoder=str(folder / kws_model.ENCODER),
                decoder=str(folder / kws_model.DECODER),
                joiner=str(folder / kws_model.JOINER),
                keywords_file=str(keywords),
                num_threads=1,
            )
        return SherpaDetector(spotter, labels)
    except DetectorUnavailable:
        raise
    except Exception as failure:  # a missing library or a broken model file
        log.warning("the wake word detector could not load", exc_info=True)
        raise DetectorUnavailable(f"the detector could not load ({failure})") from failure
