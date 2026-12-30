"""media.play and media.control in his own default browser.

A song opens once, as a tab in the browser he uses, with his own sign-in; no second browser is
started. "Done" still means proven: Windows' media controls show it playing. A song opens as
YouTube's mix, so more like it follow and "another one" works in the same tab.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

import httpx

from aos.adapters.browser.base import DONE, OFF, UNVERIFIED, answer, fail
from aos.adapters.browser.system_player import MOVES, Playing, SystemPlayer
from aos.adapters.browser.youtube_search import search
from aos.app.execution.media_pick import KINDS, Result, ranked, unmet
from aos.ports.execution import Tool, ToolResult

SITE = "https://www.youtube.com/watch"
START_S = 25.0
MOVE_S = 6.0
STEP_S = 0.5
VOLUME_STEP = 20
FULL = 100
AD_NOTE = "an advertisement plays first; it is skipped as soon as YouTube allows it"
NOT_CONFIRMED = "it is open in his browser but not playing yet: he may have to press play there"


def address(result: Result, kind: str) -> str:
    listed = result.playlist or (f"RD{result.video}" if kind == "song" else "")
    return f"{SITE}?v={result.video}" + (f"&list={listed}" if listed else "")


def same(title: str, chosen: Result) -> bool:
    """Whether the player shows what was chosen: an advertisement shows its own name."""
    words = set(re.findall(r"\w{3,}", title.lower()))
    return bool(words & set(re.findall(r"\w{3,}", f"{chosen.title} {chosen.channel}".lower())))


@dataclass
class OwnPlayer:
    """The player he asked for last. Only that program is lowered, paused and skipped; before
    any, "pause" means whatever is playing on this computer."""

    system: SystemPlayer
    open_address: Callable[[str], None]
    quiet: int = 0
    """The loudness while he talks: one left behind by a talk is put right again."""
    watch: Callable[[str], None] = lambda _app: None
    """Told which player started: it presses Skip on the advertisements (`ad_skipper`)."""
    sleep: Callable[[float], None] = time.sleep
    clock: Callable[[], float] = time.monotonic
    app: str = field(default="", init=False)
    others: list[Result] = field(default_factory=list, init=False)
    """The other results of his last search, for "another one" when the player cannot skip."""
    kind: str = field(default="song", init=False)

    def now(self) -> Playing | None:
        found = self.system.all()
        if self.app:
            return next((p for p in found if p.app == self.app), None)
        return next((p for p in found if p.playing), found[0] if found else None)

    def wait(self, good: Callable[[Playing], bool], seconds: float) -> Playing | None:
        until = self.clock() + seconds
        while True:
            found = next((p for p in self.system.all() if good(p)), None)
            if found is not None or self.clock() >= until:
                return found
            self.sleep(STEP_S)

    def start(self, url: str, title: str) -> Playing | None:
        """Open it and wait until it plays; None when that was not seen."""
        old = self.now()
        if old is not None and old.playing:  # two songs at once are none
            self.system.do(old.app, "pause")
            self.wait(lambda p: p.app == old.app and not p.playing, MOVE_S)
        before = {(p.app, p.title) for p in self.system.all()}
        self.open_address(url)

        def new(p: Playing) -> bool:
            return bool(p.title) and ((p.app, p.title) not in before or p.title == title)

        found = self.wait(new, START_S)
        if found is not None and not found.playing:
            self.system.do(found.app, "resume")
            found = self.wait(lambda p: new(p) and p.playing, MOVE_S)
        if found is not None:
            self.app = found.app
            self.audible()
            self.watch(self.app)
        return found

    def audible(self) -> None:
        loud = self.system.loudness(self.app)
        if loud is not None and loud[0] <= self.quiet:
            self.system.set_loudness(self.app, FULL)

    def is_open(self) -> bool:
        return bool(self.app) and self.system.loudness(self.app) is not None

    def silence(self) -> str:
        """The Stop button: pause it, wherever it was started."""
        current = self.now()
        if current is None or not current.playing:
            return ""
        self.system.do(current.app, "pause")
        if self.app:
            self.audible()
        return "Paused the music."


def play(player: OwnPlayer, chosen: Result, note: str = "") -> ToolResult:
    url = address(chosen, player.kind)
    playing = player.start(url, chosen.title)
    about = {"title": chosen.title, "channel": chosen.channel, "url": url}
    if playing is None:
        note = "; ".join(n for n in (note, NOT_CONFIRMED) if n)
        return answer(UNVERIFIED, note=note, **about)
    if not same(playing.title, chosen):
        note = "; ".join(n for n in (note, AD_NOTE) if n)
    return answer(DONE, f"playing {chosen.title}", note=note, **about)


@dataclass(frozen=True)
class PlayInHisBrowser:
    player: OwnPlayer
    enabled: bool = True
    find: Callable[[str, str], list[Result]] = search
    name = "media.play"

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        query = inputs.get("query", "").strip()
        kind = inputs.get("kind", "").strip().lower() or "song"
        if not self.enabled:
            return fail(OFF, "switched_off")
        if not query:
            return fail("nothing to play", "inputs")
        if kind not in KINDS:
            return fail(f"kind must be one of {', '.join(KINDS)}", "inputs")
        try:
            found = self._search(query, kind)
        except httpx.HTTPError as failure:
            return fail(f"YouTube could not be reached ({type(failure).__name__})", "network")
        if not found:
            return fail(f"the search showed no {kind} I can play", "no_results")
        chosen, *self.player.others = ranked(found, query)
        self.player.kind = kind
        return play(self.player, chosen, unmet(chosen, query))

    def _search(self, query: str, kind: str) -> list[Result]:
        try:
            return self.find(query, kind)
        except httpx.TransportError:  # a dropped line: once more is enough
            return self.find(query, kind)


@dataclass(frozen=True)
class ControlHisBrowser:
    player: OwnPlayer
    enabled: bool = True
    name = "media.control"

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        if not self.enabled:
            return fail(OFF, "switched_off")
        action = inputs.get("action", "").strip().lower()
        value = inputs.get("value", "").strip().lower().rstrip("%")
        does: Mapping[str, Callable[[str, str], ToolResult]] = {
            "volume": self._volume, "mute": self._mute, "status": self._status
        }  # fmt: skip
        if action not in MOVES and action not in does:
            actions = "pause, resume, next, previous, volume, mute or status"
            return fail(f"action must be {actions}", "inputs")
        current = self.player.now()
        app = current.app if current is not None else self.player.app
        if not app or (current is None and action != "volume"):
            return fail("nothing is playing", "no_player")
        if action in MOVES and current is not None:
            return self._move(current, action)
        return does[action](app, value)

    def _move(self, current: Playing, action: str) -> ToolResult:
        others = self.player.others if action == "next" else []
        taken = self.player.system.do(current.app, action)
        if not taken and not others:
            return fail(f"the player did not take {action}", "refused", title=current.title)

        def moved(p: Playing) -> bool:
            if p.app != current.app:
                return False
            if action in ("pause", "resume"):
                return p.playing == (action == "resume")
            return p.playing and bool(p.title) and p.title != current.title

        seen = self.player.wait(moved, MOVE_S) if taken else None
        if seen is None and others:  # an advertisement does not let itself be skipped
            return play(self.player, others.pop(0))
        if seen is None:
            note = f"asked for {action}, but the player does not show it"
            return answer(UNVERIFIED, note=note, title=current.title)
        if action != "pause":
            self.player.watch(current.app)
        said = "paused" if action == "pause" else f"playing {seen.title}"
        return answer(DONE, said, title=seen.title, channel=seen.artist)

    def _status(self, app: str, _value: str) -> ToolResult:
        current, loud = self.player.now(), self.player.system.loudness(app)
        return answer(
            DONE,
            playing="yes" if current is not None and current.playing else "no",
            title=current.title if current is not None else "",
            channel=current.artist if current is not None else "",
            volume=str(loud[0]) if loud else "",
            muted="yes" if loud and loud[1] else "no",
        )

    def _volume(self, app: str, value: str) -> ToolResult:
        loud = self.player.system.loudness(app)
        if loud is None:
            return fail("the browser makes no sound now", "no_player")
        if value in ("up", "down"):
            wanted = loud[0] + (VOLUME_STEP if value == "up" else -VOLUME_STEP)
        elif value.isdigit():
            wanted = int(value)
        else:
            return fail("give a volume from 0 to 100, up or down", "inputs")
        self.player.system.set_loudness(app, max(0, min(FULL, wanted)))
        got = (self.player.system.loudness(app) or loud)[0]
        return answer(DONE, f"volume {got}", volume=str(got))

    def _mute(self, app: str, value: str) -> ToolResult:
        loud = self.player.system.loudness(app)
        if loud is None:
            return fail("the browser makes no sound now", "no_player")
        if value not in ("", "on", "off"):
            return fail("mute takes on, off or nothing", "inputs")
        wanted = not loud[1] if not value else value == "on"
        self.player.system.set_muted(app, wanted)
        said = "yes" if wanted else "no"
        return answer(DONE, f"muted: {said}", muted=said)


def own_browser_tools(player: OwnPlayer, *, enabled: bool = True) -> list[Tool]:
    return [PlayInHisBrowser(player, enabled), ControlHisBrowser(player, enabled)]
