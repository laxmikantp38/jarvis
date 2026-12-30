"""Songs in the owner's own browser: opened once, proven to play, advertisements skipped."""

from __future__ import annotations

from types import SimpleNamespace

import httpx

from aos.adapters.browser.ad_skipper import is_skip, skip_once
from aos.adapters.browser.own_browser import OwnPlayer, address, own_browser_tools
from aos.adapters.browser.system_player import Playing
from aos.app.execution.media_pick import Result

SONG = Result("BddP6PYo2gs", "Kesariya Brahmastra", "Sony Music India")
OTHER = Result("Aaaaaaaaaa1", "Kabira", "T-Series")


class Computer:
    """Windows' media controls and one browser."""

    def __init__(self, ad: str = "") -> None:
        self.playing: list[Playing] = []
        self.opened: list[str] = []
        self.done: list[tuple[str, str]] = []
        self.volume, self.muted, self.ad, self.takes = 100, False, ad, True

    def open(self, url: str) -> None:
        self.opened.append(url)
        title = OTHER.title if OTHER.video in url else SONG.title
        self.playing = [Playing("edge", self.ad or title, "", True)]

    def all(self) -> list[Playing]:
        return list(self.playing)

    def do(self, app: str, move: str) -> bool:
        self.done.append((app, move))
        if move in ("pause", "resume"):
            self.playing = [
                Playing(p.app, p.title, p.artist, move == "resume") if p.app == app else p
                for p in self.playing
            ]
        return self.takes

    def loudness(self, app: str) -> tuple[int, bool] | None:
        return (self.volume, self.muted) if self.playing else None

    def set_loudness(self, _app: str, percent: int) -> None:
        self.volume = percent

    def set_muted(self, _app: str, muted: bool) -> None:
        self.muted = muted


def tools(computer: Computer, find=lambda _q, _k: [SONG, OTHER], **more):
    ticks = iter(range(10_000))
    player = OwnPlayer(
        computer, computer.open, sleep=lambda _s: None, clock=lambda: float(next(ticks)), **more
    )
    play, control = own_browser_tools(player)
    object.__setattr__(play, "find", find)
    return player, play, control


def test_a_song_opens_once_and_plays() -> None:
    computer, watched = Computer(), []
    player, play, _ = tools(computer, watch=watched.append)
    result = play.invoke({"query": "kesariya"})
    assert result.ok
    assert result.outputs["status"] == "done"
    assert computer.opened == [address(SONG, "song")]
    assert watched == ["edge"]  # the skipper is told
    assert player.is_open()


def test_nothing_seen_playing_is_not_called_done() -> None:
    computer = Computer()
    computer.open = computer.opened.append  # type: ignore[method-assign]
    _, play, _ = tools(computer)
    assert play.invoke({"query": "kesariya"}).outputs["status"] == "unverified"


def test_the_old_song_is_paused_first() -> None:
    computer = Computer()
    computer.playing = [Playing("spotify", "Old", "", True)]
    _, play, _ = tools(computer)
    play.invoke({"query": "kesariya"})
    assert computer.done[0] == ("spotify", "pause")


def test_an_advertisement_is_told_and_next_still_works() -> None:
    computer = Computer(ad="Shortened: BSW")
    _, play, control = tools(computer)
    assert "advertisement" in play.invoke({"query": "kesariya"}).outputs["note"]
    computer.ad = ""
    result = control.invoke({"action": "next"})  # the ad does not let itself be skipped so
    assert result.outputs["title"] == OTHER.title


def test_a_dropped_line_is_tried_once_more() -> None:
    asked: list[str] = []

    def find(query: str, _kind: str) -> list[Result]:
        asked.append(query)
        if len(asked) == 1:
            raise httpx.ReadError("dropped")
        return [SONG]

    _, play, _ = tools(Computer(), find=find)
    assert play.invoke({"query": "kesariya"}).ok
    assert len(asked) == 2


def test_volume_mute_pause_and_status() -> None:
    computer = Computer()
    player, play, control = tools(computer)
    assert control.invoke({"action": "pause"}).stage == "no_player"
    play.invoke({"query": "kesariya"})
    assert control.invoke({"action": "volume", "value": "down"}).outputs["volume"] == "80"
    assert control.invoke({"action": "mute"}).outputs["muted"] == "yes"
    assert control.invoke({"action": "pause"}).ok
    assert control.invoke({"action": "status"}).outputs["playing"] == "no"
    assert control.invoke({"action": "resume"}).ok
    assert player.silence() == "Paused the music."
    assert player.silence() == ""


def test_the_skip_button_is_found_in_any_language() -> None:
    assert is_skip("ytp-skip-ad-button")
    assert is_skip("ytp-ad-skip-button-modern ytp-button")
    assert not is_skip("ytp-next-button ytp-button")


def test_skip_is_pressed_with_the_own_pointer_and_only_when_offered() -> None:
    did: list[object] = []
    place = SimpleNamespace(left=100, right=140, top=10, bottom=30)
    button = SimpleNamespace(CurrentBoundingRectangle=place)
    pointer = SimpleNamespace(go=lambda *at: did.append(at), pressed=lambda: did.append("ring"))
    shown = {1: None, 2: button}
    pages = SimpleNamespace(
        windows=lambda: [1, 2], skip_button=shown.get, press=lambda _b: did.append("press")
    )
    assert skip_once(pages, pointer)
    assert did == [(2, 120, 20), "press", "ring"]
    shown[2] = None
    assert not skip_once(pages, pointer)
