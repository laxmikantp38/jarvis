"""What the AI media features can do on this key right now, and why.

Each row says works, unavailable, needs request or needs local GPU, names the
provider and model, and says when it was last checked and why. Probes are cheap
live checks (they generate nothing), cached for a day, and run only when asked
for the report, when the cache is stale, or on demand - never at import and never
in tests, which pass fakes. A capability is never reported as working on hope.
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from pathlib import Path
from typing import Protocol

from aos.ports.media import ProbeOutcome

log = logging.getLogger(__name__)

CACHE_FOR = timedelta(days=1)
KNOWN_ON = datetime(2026, 11, 29, tzinfo=UTC)
"""The day the access-gated and hardware-gated rows were last looked into by hand."""
NVIDIA = "NVIDIA"


class Status(StrEnum):
    WORKS = "works"
    UNAVAILABLE = "unavailable"
    NEEDS_REQUEST = "needs request"
    NEEDS_GPU = "needs local GPU"


@dataclass(frozen=True, slots=True)
class Row:
    id: str
    label: str
    status: Status
    provider: str
    model: str
    checked_at: datetime | None
    reason: str

    def as_json(self) -> dict[str, str]:
        return {
            "id": self.id,
            "label": self.label,
            "status": self.status.value,
            "provider": self.provider,
            "model": self.model,
            "checked_at": self.checked_at.isoformat() if self.checked_at else "",
            "reason": self.reason,
        }


class Probes(Protocol):
    def tts(self) -> ProbeOutcome: ...

    def asr(self) -> ProbeOutcome: ...

    def vision(self) -> ProbeOutcome: ...

    def video(self) -> ProbeOutcome: ...

    def tools(self) -> ProbeOutcome: ...


type Found = tuple[datetime, ProbeOutcome]
PARTS = ("tts", "asr", "vision", "video", "tools")
FAILED_FOR = timedelta(minutes=10)
"""A failed check is looked at again soon: the key or the network may have just been fixed."""


class Capabilities:
    def __init__(
        self,
        probes: Probes,
        clock: Callable[[], datetime],
        cache_file: Path | None = None,
        extra: Callable[[], list[Row]] = list,
    ) -> None:
        """`extra` adds rows that need no probe (a paid provider's state, read from a file)."""
        self._extra = extra
        self._probes = probes
        self._clock = clock
        self._cache_file = cache_file
        self._found: dict[str, Found] = self._load()
        self._lock = threading.Lock()
        """Guards `_found` only; it is never held while a probe talks to the network."""

    def report(self) -> list[Row]:
        """The rows, probing whatever has never been checked or has gone stale."""
        with self._lock:
            due = [part for part in PARTS if self._stale(part)]
        self._probe(due)
        with self._lock:
            return self._rows() + self._extra()

    def check_again(self) -> list[Row]:
        """Every probe again, now."""
        self._probe(list(PARTS))
        with self._lock:
            return self._rows() + self._extra()

    def ai_video_works(self) -> bool:
        """Whether the Cosmos probe last succeeded; looks again when it has gone stale."""
        with self._lock:
            stale = self._stale("video")
        if stale:
            self._probe(["video"])
        with self._lock:
            found = self._found.get("video")
            return bool(found and found[1].ok)

    # --- internals ---------------------------------------------------------------

    def _stale(self, part: str) -> bool:
        found = self._found.get(part)
        if found is None:
            return True
        return self._clock() - found[0] >= (CACHE_FOR if found[1].ok else FAILED_FOR)

    def _probe(self, parts: list[str]) -> None:
        results = {part: (self._clock(), self._run(part)) for part in parts}
        if not results:
            return
        with self._lock:
            self._found.update(results)
            self._save()

    def _run(self, part: str) -> ProbeOutcome:
        try:
            outcome: ProbeOutcome = getattr(self._probes, part)()
        except Exception as failure:  # a probe must never take the page down
            log.warning("capability probe %s failed", part, exc_info=True)
            return ProbeOutcome(ok=False, why=f"the check itself failed: {type(failure).__name__}")
        return outcome

    def _load(self) -> dict[str, Found]:
        if self._cache_file is None or not self._cache_file.is_file():
            return {}
        try:
            body = json.loads(self._cache_file.read_text("utf-8"))
            return {
                part: (datetime.fromisoformat(v["at"]), ProbeOutcome(bool(v["ok"]), str(v["why"])))
                for part, v in body.items()
                if part in PARTS
            }
        except (OSError, ValueError, KeyError, TypeError):
            return {}

    def _save(self) -> None:
        if self._cache_file is None:
            return
        body = {
            part: {"at": at.isoformat(), "ok": outcome.ok, "why": outcome.why}
            for part, (at, outcome) in self._found.items()
        }
        try:
            self._cache_file.parent.mkdir(parents=True, exist_ok=True)
            self._cache_file.write_text(json.dumps(body), "utf-8")
        except OSError:
            log.warning("could not keep the capability results on disk", exc_info=True)

    def _rows(self) -> list[Row]:
        def seen(part: str) -> tuple[datetime | None, ProbeOutcome | None]:
            found = self._found.get(part)
            return (found[0], found[1]) if found else (None, None)

        def row(ident: str, label: str, part: str, who: tuple[str, str]) -> Row:
            at, outcome = seen(part)
            if outcome is None:
                return Row(ident, label, Status.UNAVAILABLE, *who, None, "not checked yet")
            status = Status.WORKS if outcome.ok else Status.UNAVAILABLE
            return Row(ident, label, status, *who, at, outcome.why)

        vision_at, vision = seen("vision")
        tools_at, tools = seen("tools")
        frames_ok = bool(vision and vision.ok and tools and tools.ok)
        frames_at = max((t for t in (vision_at, tools_at) if t), default=None)
        frames_why = (
            "samples frames with ffmpeg and sends them to the vision model"
            if frames_ok
            else "needs both the vision model and ffmpeg to work"
        )
        return [
            row(
                "tts",
                "Text to speech",
                "tts",
                (
                    "ElevenLabs (primary), NVIDIA Magpie (fallback)",
                    "ElevenLabs multilingual v2; Magpie TTS Multilingual (hi-IN, en-US)",
                ),
            ),
            row(
                "asr",
                "Speech to text",
                "asr",
                (NVIDIA, "Parakeet 1.1B RNNT multilingual, Whisper large-v3"),
            ),
            Row(
                "voice_cloning",
                "Voice cloning",
                Status.NEEDS_REQUEST,
                NVIDIA,
                "Magpie Zero-Shot",
                KNOWN_ON,
                "an access request to NVIDIA is needed; not probed",
            ),
            row(
                "image_understanding",
                "Image understanding",
                "vision",
                (NVIDIA, "Nemotron 3.5 Super VL"),
            ),
            Row(
                "video_understanding",
                "Video understanding",
                Status.WORKS if frames_ok else Status.UNAVAILABLE,
                NVIDIA,
                "Nemotron 3.5 Super VL on sampled frames",
                frames_at,
                frames_why,
            ),
            row("ai_video", "AI video generation", "video", (NVIDIA, "Cosmos3 Nano")),
            row("template_video", "Template video", "tools", ("ffmpeg", "template pipeline")),
            Row(
                "avatar",
                "Avatar animation",
                Status.NEEDS_GPU,
                NVIDIA,
                "Audio2Face-3D",
                KNOWN_ON,
                "outputs blendshapes only and needs a 3D renderer and a local GPU; not probed",
            ),
        ]
