"""media.play and media.control: YouTube in the browser window, checked on the player itself.

"Done" means the video is not paused and its time moves forward. Advertisements are neither
blocked nor skipped; one playing first is reported.
"""

from __future__ import annotations

from collections.abc import Mapping
from contextlib import suppress
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qs, quote_plus, urlsplit

from aos.adapters.browser.base import (
    DONE,
    UNVERIFIED,
    BrowserTool,
    address_of,
    answer,
    fail,
)
from aos.adapters.browser.page_scripts import PLAYER_DO, PLAYER_STATE, YOUTUBE_RESULTS
from aos.adapters.browser.reading import check_walls, settle
from aos.app.execution.media_pick import KINDS, Result, ranked, results_from, unmet
from aos.ports.execution import Tool, ToolResult

SITE = "https://www.youtube.com"
AD_NOTE = "an advertisement is playing first"
_FILTER = {"song": "EgIQAQ%253D%253D", "video": "EgIQAQ%253D%253D", "playlist": "EgIQAw%253D%253D"}
_RESULT_ITEMS = "ytd-video-renderer, ytd-playlist-renderer, yt-lockup-view-model"
_START_TRIES = 12
_STEP_MS = 1000
_VOLUME_STEP = 20
MEDIA_TIMEOUT_S = 100.0
STOP_TIMEOUT_S = 5.0


def state_of(page: Any) -> dict[str, Any]:
    state: dict[str, Any] = {"present": False}
    with suppress(Exception):  # between pages there is no player to ask
        state = dict(page.evaluate(PLAYER_STATE))
    return state


def moving(page: Any) -> tuple[bool, dict[str, Any]]:
    """Read the player twice, a second apart: playing means not paused and time gone on."""
    first = state_of(page)
    page.wait_for_timeout(_STEP_MS)
    second = state_of(page)
    playing = bool(
        first.get("present")
        and second.get("present")
        and not second.get("paused")
        and second.get("time", 0) > first.get("time", 0)
    )
    return playing, second


def watch_url(result: Result) -> str:
    listed = f"&list={result.playlist}" if result.playlist else ""
    return f"{SITE}/watch?v={result.video}{listed}"


def _video_of(url: str) -> str:
    return parse_qs(urlsplit(url).query).get("v", [""])[0]


def _report(page: Any, result: Result | None, state: Mapping[str, Any]) -> dict[str, str]:
    title = str(state.get("title") or (result.title if result else "") or page.title())
    title = title.removesuffix(" - YouTube")
    channel = str(state.get("channel") or (result.channel if result else ""))
    return {"title": title, "channel": channel, "url": address_of(page)}


def start(page: Any, result: Result | None, said: str = "") -> ToolResult:
    """Get the loaded watch page playing, and prove it."""
    playing = False
    state: dict[str, Any] = {}
    for attempt in range(_START_TRIES):
        playing, state = moving(page)
        if playing:
            break
        if attempt % 4 == 3:  # noqa: PLR2004 - a wall can appear a few seconds in
            check_walls(page)
        if state.get("present") and state.get("paused"):
            page.evaluate(PLAYER_DO, ["play", None])
    check_walls(page)
    notes = [said]
    if playing and state.get("ad"):
        notes.append(AD_NOTE)
        fields = _report(page, result, {})
        return answer(UNVERIFIED, note="; ".join(n for n in notes if n), **fields)
    if playing:
        fields = _report(page, result, state)
        return answer(
            DONE, f"playing {fields['title']}", note="; ".join(n for n in notes if n), **fields
        )
    if not state.get("present"):
        return fail("no video player appeared on the page", "no_player", url=address_of(page))
    notes.append("the video is loaded but is not moving")
    return answer(
        UNVERIFIED, note="; ".join(n for n in notes if n), **_report(page, result, state)
    )


@dataclass(frozen=True)
class PlayTool(BrowserTool):
    name = "media.play"
    opens = True
    timeout = MEDIA_TIMEOUT_S

    def check(self, inputs: Mapping[str, str]) -> ToolResult | None:
        if not inputs.get("query", "").strip():
            return fail("nothing to play", "inputs")
        if (inputs.get("kind", "").strip().lower() or "song") not in KINDS:
            return fail(f"kind must be one of {', '.join(KINDS)}", "inputs")
        return None

    def run(self, browsing: Any, inputs: Mapping[str, str]) -> ToolResult:
        query = inputs["query"].strip()
        kind = inputs.get("kind", "").strip().lower() or "song"
        page = browsing.page
        browsing.media_page = page
        url = f"{SITE}/results?search_query={quote_plus(query)}&sp={_FILTER[kind]}"
        page.goto(url, wait_until="domcontentloaded")
        note = settle(page)
        with suppress(Exception):  # none appearing is reported below
            page.wait_for_selector(_RESULT_ITEMS, state="attached", timeout=15_000)
        found = results_from(page.evaluate(YOUTUBE_RESULTS))
        if kind == "playlist":
            found = [r for r in found if r.playlist]
        if not found:
            check_walls(page)
            return fail(f"the search showed no {kind} I can play", "no_results")
        ordered = ranked(found, query)
        chosen = ordered[0]
        browsing.results = ordered
        browsing.played = [chosen]
        page.goto(watch_url(chosen), wait_until="domcontentloaded")
        note = "; ".join(n for n in (note, settle(page), unmet(chosen, query)) if n)
        return start(page, chosen, note)


@dataclass(frozen=True)
class ControlTool(BrowserTool):
    name = "media.control"
    timeout = MEDIA_TIMEOUT_S

    def run(self, browsing: Any, inputs: Mapping[str, str]) -> ToolResult:
        action = inputs.get("action", "").strip().lower()
        value = inputs.get("value", "").strip().lower().rstrip("%")
        page = browsing.media_page
        if page is None or page.is_closed():
            page = browsing.page
        if action == "next":
            return self._next(browsing, page)
        if action == "previous":
            return self._previous(browsing, page)
        state = state_of(page)
        if not state.get("present"):
            return fail("nothing is playing in the browser", "no_player")
        if action == "status":
            return self._status(browsing, page)
        if action == "pause":
            return self._pause(page)
        if action == "resume":
            page.evaluate(PLAYER_DO, ["play", None])
            return start(page, browsing.played[-1] if browsing.played else None)
        if action == "volume":
            return self._volume(page, value, int(state.get("volume", 0)))
        if action == "mute":
            return self._mute(page, value, bool(state.get("muted")))
        actions = "pause, resume, next, previous, volume, mute or status"
        return fail(f"action must be {actions}", "inputs")

    def _status(self, browsing: Any, page: Any) -> ToolResult:
        playing, state = moving(page)
        current = browsing.played[-1] if browsing.played else None
        return answer(
            DONE,
            playing="yes" if playing else "no",
            volume=str(state.get("volume", "")),
            muted="yes" if state.get("muted") else "no",
            note=AD_NOTE if state.get("ad") else "",
            **_report(page, current, {} if state.get("ad") else state),
        )

    def _pause(self, page: Any) -> ToolResult:
        page.evaluate(PLAYER_DO, ["pause", None])
        playing, state = moving(page)
        if not playing and state.get("paused"):
            return answer(DONE, "paused")
        return answer(UNVERIFIED, note="asked to pause, but the player does not show it")

    def _volume(self, page: Any, value: str, now: int) -> ToolResult:
        if value in ("up", "down"):
            wanted = now + (_VOLUME_STEP if value == "up" else -_VOLUME_STEP)
        elif value.isdigit():
            wanted = int(value)
        else:
            return fail("give a volume from 0 to 100, up or down", "inputs")
        wanted = max(0, min(100, wanted))
        page.evaluate(PLAYER_DO, ["volume", wanted])
        page.wait_for_timeout(500)
        got = int(state_of(page).get("volume", -10))
        status = DONE if abs(got - wanted) <= 1 else UNVERIFIED
        return answer(status, f"volume {got}", volume=str(got))

    def _mute(self, page: Any, value: str, muted: bool) -> ToolResult:
        if value not in ("", "on", "off"):
            return fail("mute takes on, off or nothing", "inputs")
        wanted = not muted if not value else value == "on"
        page.evaluate(PLAYER_DO, ["muted", wanted])
        page.wait_for_timeout(500)
        got = bool(state_of(page).get("muted"))
        said = "yes" if got else "no"
        return answer(DONE if got == wanted else UNVERIFIED, f"muted: {said}", muted=said)

    def _next(self, browsing: Any, page: Any) -> ToolResult:
        seen = {r.video for r in browsing.played}
        current = browsing.played[-1] if browsing.played else None
        if current is not None and current.playlist:
            return self._skip_in_list(browsing, page, current)
        chosen = next((r for r in browsing.results if r.video not in seen), None)
        if chosen is None:
            return fail("there is no other result to skip to; ask me to play something", "no_next")
        page.goto(watch_url(chosen), wait_until="domcontentloaded")
        note = settle(page)
        browsing.played.append(chosen)
        return start(page, chosen, note)

    def _skip_in_list(self, browsing: Any, page: Any, current: Result) -> ToolResult:
        before = _video_of(str(page.url))
        page.locator("#movie_player .ytp-next-button").first.click()
        for _ in range(_START_TRIES):
            page.wait_for_timeout(500)
            if _video_of(str(page.url)) not in ("", before):
                new = Result(_video_of(str(page.url)), "next in the playlist", "", current.playlist)
                browsing.played.append(new)
                return start(page, None)
        return fail("the playlist did not move to another video", "no_next")

    def _previous(self, browsing: Any, page: Any) -> ToolResult:
        if len(browsing.played) < 2:  # noqa: PLR2004 - the current one and one before
            return fail("nothing was played before this one", "no_previous")
        browsing.played.pop()
        chosen = browsing.played[-1]
        page.goto(watch_url(chosen), wait_until="domcontentloaded")
        note = settle(page)
        return start(page, chosen, note)


def silence(session: Any) -> str:
    """Stop now: end a running browser call, else pause whatever plays in any tab."""
    if session.cancel():
        return "Cancelled the running browser call and closed its window."
    if not session.open:
        return ""

    def pause_all(browsing: Any) -> int:
        paused = 0
        for page in browsing.pages:
            state = state_of(page)
            if state.get("present") and not state.get("paused"):
                page.evaluate(PLAYER_DO, ["pause", None])
                paused += 1
        return paused

    return "Paused the music." if session.run(pause_all, STOP_TIMEOUT_S) else ""


def has_player(session: Any) -> bool:
    """Whether something was played in the open window; asks without starting anything."""
    if not session.open:
        return False

    def look(browsing: Any) -> bool:
        return browsing.media_page is not None and not browsing.media_page.is_closed()

    return bool(session.run(look, STOP_TIMEOUT_S))


def media_tools(session: Any, guard: Any, *, enabled: bool = True) -> list[Tool]:
    return [PlayTool(session, guard, enabled), ControlTool(session, guard, enabled)]
