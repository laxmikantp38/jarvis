"""Audio plumbing for the voice features, done with ffmpeg and the standard library."""

from __future__ import annotations

import wave
from pathlib import Path

from aos.adapters.media.ffmpeg_tools import run
from aos.ports.media import MediaError

SPEECH_RATE = 16_000
"""What the speech recogniser wants: 16 kHz, mono, 16-bit."""
MIN_TEMPO, MAX_TEMPO = 0.5, 2.0


def write_wav(pcm: bytes, out: Path, sample_rate: int) -> Path:
    """Raw 16-bit mono PCM wrapped as a WAV file."""
    out.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out), "wb") as target:
        target.setnchannels(1)
        target.setsampwidth(2)
        target.setframerate(sample_rate)
        target.writeframes(pcm)
    return out


def set_tempo(wav: Path, rate: float) -> None:
    """Speed a WAV up or slow it down in place, keeping the pitch."""
    tempo = min(MAX_TEMPO, max(MIN_TEMPO, rate))
    if abs(tempo - 1.0) < 0.01:  # noqa: PLR2004 - indistinguishable from normal
        return
    scratch = wav.with_name(f"{wav.stem}.tempo{wav.suffix}")
    try:
        run("-i", str(wav), "-filter:a", f"atempo={tempo:.3f}", str(scratch), speech=True)
        scratch.replace(wav)
    finally:
        scratch.unlink(missing_ok=True)


def _convert(source: Path, out: Path, *options: str) -> Path:
    """ffmpeg to a scratch file, moved into place only on success, so no half file is ever left."""
    out.parent.mkdir(parents=True, exist_ok=True)
    scratch = out.with_name(f"{out.stem}.part{out.suffix}")
    try:
        run("-i", str(source), "-vn", *options, str(scratch), speech=True)
        scratch.replace(out)
    finally:
        scratch.unlink(missing_ok=True)
    return out


def mp3_to_wav(source: Path, out: Path, rate: float = 1.0) -> Path:
    """A downloaded MP3 as 24 kHz mono 16-bit WAV, at the speaking rate."""
    _convert(source, out, "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le")
    set_tempo(out, rate)
    return out


class FfmpegAudio:
    """Implements AudioTools."""

    def to_speech_wav(self, source: Path, out: Path) -> Path:
        if not source.is_file() or source.stat().st_size == 0:
            msg = "there is no audio to read"
            raise MediaError(msg)
        return _convert(source, out, "-ac", "1", "-ar", str(SPEECH_RATE), "-c:a", "pcm_s16le")

    def to_voice_note(self, source: Path, out: Path) -> Path:
        return _convert(source, out, "-c:a", "libopus", "-b:a", "32k", "-ar", "48000")
