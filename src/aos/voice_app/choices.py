"""What the owner picked in the interface for the voice: microphone, camera and name sensitivity.

Kept in the environment's state folder like the other runtime choices, over the settings;
config.toml is never edited.
"""

from __future__ import annotations

import json
import logging
import os
import threading
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

FILE = "voice_choices.json"


class VoiceChoices:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path
        self._lock = threading.Lock()
        self._data: dict[str, Any] = {}
        if path is not None and path.is_file():
            try:
                found = json.loads(path.read_text(encoding="utf-8"))
                self._data = found if isinstance(found, dict) else {}
            except (OSError, ValueError):
                log.warning("the voice choices could not be read; using the settings")

    def input_device(self, default: str = "") -> str:
        """The chosen microphone's name; "" is the system default."""
        with self._lock:
            found = self._data.get("input_device")
        return found if isinstance(found, str) else default

    def camera(self, default: bool = True) -> bool:
        """Whether he wants the camera on."""
        with self._lock:
            found = self._data.get("camera")
        return found if isinstance(found, bool) else default

    def set_camera(self, on: bool) -> None:
        with self._lock:
            self._data["camera"] = on
            self._save()

    def talk(self) -> dict[str, Any]:
        """The picks about talking (interruption, follow-up time, sounds, quiet hours)."""
        with self._lock:
            found = self._data.get("talk")
        return dict(found) if isinstance(found, dict) else {}

    def set_talk(self, picks: dict[str, Any]) -> None:
        with self._lock:
            kept = self._data.get("talk")
            self._data["talk"] = {**(kept if isinstance(kept, dict) else {}), **picks}
            self._save()

    def sensitivity(self) -> dict[str, float]:
        with self._lock:
            found = self._data.get("sensitivity")
        if not isinstance(found, dict):
            return {}
        return {str(k): float(v) for k, v in found.items() if isinstance(v, int | float)}

    def set_input_device(self, name: str) -> None:
        with self._lock:
            self._data["input_device"] = name
            self._save()

    def set_sensitivity(self, name: str, value: float) -> None:
        with self._lock:
            picked = self._data.get("sensitivity")
            picked = dict(picked) if isinstance(picked, dict) else {}
            picked[name] = min(1.0, max(0.0, float(value)))
            self._data["sensitivity"] = picked
            self._save()

    def _save(self) -> None:
        if self.path is None:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.path.with_suffix(".tmp")
            temporary.write_text(json.dumps(self._data), encoding="utf-8")
            os.replace(temporary, self.path)
        except OSError:
            log.warning("the voice choice could not be saved", exc_info=True)
