"""What he chose for his personal assistant, and what she said lately.

One small JSON file in the environment's state folder, shared by the voice, the chat and the
settings page (config.toml is never edited). Without a path it lives in memory only.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any, ClassVar

from aos.common.paths import state_dir
from aos.domain.notification.policy import TimeWindow
from aos.domain.team import companion as rules
from aos.domain.team.business_stories import beside, named, real_story, wanted
from aos.domain.team.companion import Mode, Reply
from aos.domain.team.stories import telling

log = logging.getLogger(__name__)

FILE = "companion.json"
NAMES_MAX = 8
_NAME = re.compile(r"^[^\W\d_][\w '-]{0,19}$")


def _defaults() -> dict[str, Any]:
    return {
        "mode": Mode.COMPANION.value,
        "flirting": True,
        "greetings": False,
        "greet_hours": "09:00-21:00",
        "pet_names": list(rules.PET_NAMES),
        "playfulness": "medium",
        "voice": "",
    }


def _window(value: object) -> bool:
    try:
        TimeWindow.parse(str(value))
    except ValueError:
        return False
    return True


def _names(value: object) -> bool:
    return (
        isinstance(value, list)
        and len(value) <= NAMES_MAX
        and all(isinstance(v, str) and _NAME.match(v) for v in value)
    )


_CHECKS: dict[str, Callable[[Any], bool]] = {
    "mode": lambda v: v in {m.value for m in Mode},
    "flirting": lambda v: isinstance(v, bool),
    "greetings": lambda v: isinstance(v, bool),
    "greet_hours": lambda v: isinstance(v, str) and _window(v),
    "pet_names": _names,
    "playfulness": lambda v: isinstance(v, str) and v in rules.PLAYFULNESS,
    "voice": lambda v: isinstance(v, str),
}


class Companion:
    _shared: ClassVar[dict[Path, Companion]] = {}
    _shared_lock: ClassVar[threading.Lock] = threading.Lock()

    def __init__(self, path: Path | None = None) -> None:
        self.path = path
        self._lock = threading.Lock()
        self._data = _defaults()
        self._recent: list[Reply] = []
        self._stories = 0
        self._real_asked = False
        self._read_at = 0
        self._load()

    @classmethod
    def of(cls, environment: str) -> Companion:
        """One object per environment, so every channel sees a change at once."""
        path = state_dir(environment) / FILE
        with cls._shared_lock:
            found = cls._shared.get(path)
            if found is None:
                found = cls._shared[path] = cls(path)
            return found

    def settings(self) -> dict[str, Any]:
        with self._lock:
            self._refresh()
            return {**self._data, "pet_names": list(self._data["pet_names"])}

    @property
    def mode(self) -> Mode:
        return Mode(self.settings()["mode"])

    def update(self, picks: dict[str, Any]) -> bool:
        """All or nothing; False when a value is not allowed."""
        if not picks or not all(k in _CHECKS and _CHECKS[k](v) for k, v in picks.items()):
            return False
        with self._lock:
            self._refresh()
            self._data.update(picks)
            self._save()
        return True

    def heard(self, text: str, name: str = "") -> str:
        """Apply "be professional", "quiet mode", "be yourself" or "stop flirting"."""
        what = rules.asked(text, name)
        if what == "no_flirting":
            self.update({"flirting": False})
        elif what == Mode.COMPANION.value:
            self.update({"mode": what, "flirting": True})
        elif what:
            self.update({"mode": what})
        return what

    def effective(self, *, on_call: bool = False, owner_speaking: bool = True) -> Mode:
        return rules.effective(self.mode, on_call=on_call, owner_speaking=owner_speaking)

    def manner(
        self, *, on_call: bool = False, owner_speaking: bool = True, private: bool = True
    ) -> str:
        """Without `private`, her earlier replies (they can name his plans) are left out."""
        chosen = self.settings()
        with self._lock:
            recent = list(self._recent) if private else []
        how = rules.manner(
            self.effective(on_call=on_call, owner_speaking=owner_speaking),
            pet_names=chosen["pet_names"],
            playfulness=chosen["playfulness"],
            flirting=chosen["flirting"],
            recent=recent,
        )
        return f"{how} {telling(alone=owner_speaking)}"

    def next_story(self) -> str:
        """A real story with its true facts; the one after it is another."""
        with self._lock:
            self._refresh()
            told = real_story(self._stories).told()
            self._stories += 1
            self._save()
        return told

    def beside(self, text: str) -> str:
        """What goes beside his request: the next real story when he asks for one, else nothing."""
        self._real_asked = wanted(text, before=self._real_asked)
        if not self._real_asked:
            return ""
        story = named(text)
        if story is not None:
            return beside(story)
        with self._lock:
            self._refresh()
            story = real_story(self._stories)
            self._stories += 1
            self._save()
        return beside(story)

    def replied(self, text: str) -> None:
        """One of her replies, so the next one does not open or joke the same way."""
        reply = Reply.of(text, self.settings()["pet_names"])
        if reply is None:
            return
        with self._lock:
            self._recent = [*self._recent, reply][-rules.RECENT_KEPT :]
            self._save()

    def _stamp(self) -> int:
        try:
            return self.path.stat().st_mtime_ns if self.path is not None else 0
        except OSError:
            return 0

    def _refresh(self) -> None:
        """The voice and the service each have this object: take what the other one wrote."""
        if self._stamp() != self._read_at:
            self._load()

    def _load(self) -> None:
        self._read_at = self._stamp()
        if self.path is None or not self.path.is_file():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            for key, value in data.get("settings", {}).items():
                if key in _CHECKS and _CHECKS[key](value):
                    self._data[key] = value
            self._stories = int(data.get("stories", 0))
            self._recent = [
                Reply(str(r["opener"]), str(r["line"]), str(r["pet"])) for r in data["recent"]
            ][-rules.RECENT_KEPT :]
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            log.warning("the companion file could not be read; using the defaults", exc_info=True)

    def _save(self) -> None:
        """Called with the lock held; a failed write is logged, never raised."""
        if self.path is None:
            return
        body = {
            "settings": self._data,
            "recent": [r.to_dict() for r in self._recent],
            "stories": self._stories,
        }
        temporary = self.path.with_suffix(".tmp")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary.write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")
            os.replace(temporary, self.path)
            self._read_at = self._stamp()
        except OSError:
            log.warning("the companion file could not be written", exc_info=True)
