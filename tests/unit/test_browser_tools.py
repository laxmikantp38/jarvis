"""browser.* and media.* over a fake page and a fake window: honest results, the session's
thread, idle close, a window closed by hand, and what is written down."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest

from aos.adapters.browser import media, page_scripts
from aos.adapters.browser.controls import PagePin
from aos.adapters.browser.media import media_tools
from aos.adapters.browser.reading import Blocked, wall_in
from aos.adapters.browser.session import BrowserSession, BrowserTimeout, NoBrowser, NoWindow
from aos.adapters.browser.tools import browser_tools, full_url
from aos.app.execution.browser_guard import AddressGuard
from aos.app.execution.catalogue import build_registry
from aos.app.execution.executor import Executor, Pending
from aos.domain.execution.action import Result
from aos.domain.execution.approval import Channel
from aos.entrypoints.service.browser_wiring import hold_screen
from tests.unit.test_approvals_api import Approvals
from tests.unit.test_exact_publish_approval import Log

NOW = datetime(2026, 12, 27, 10, 0, tzinfo=UTC)
GUARD = AddressGuard(resolve=lambda *_: ["93.184.216.34"])
ROWS = [
    {"video": "vid00000001", "title": "Bollywood Songs 2011", "channel": "Label"},
    {"video": "vid00000002", "title": "More 2011 hits", "channel": "Other"},
]


class Element:
    def __init__(self, page: FakePage, facts: dict[str, str]) -> None:
        self.page, self.facts, self.value = page, facts, ""

    def is_visible(self) -> bool:
        return True

    def evaluate(self, script: str) -> dict[str, str]:
        return self.facts

    def click(self) -> None:
        self.page.clicked.append(self.facts["shown"])
        self.page.text += " clicked"

    def fill(self, text: str) -> None:
        self.value = text
        self.page.filled.append(text)

    def input_value(self) -> str:
        return self.value


class Found:
    def __init__(self, items: list[Element]) -> None:
        self.items = items

    def count(self) -> int:
        return len(self.items)

    def nth(self, i: int) -> Element:
        return self.items[i]


class FakePage:
    """A page with a video player that behaves as told."""

    def __init__(self) -> None:
        self.url, self.text = "about:blank", "hello"
        self.paused, self.time, self.volume, self.muted = False, 0.0, 100, False
        self.ad, self.present, self.stuck = False, True, False
        self.walls: dict[str, str] = {}
        self.rows: list[dict[str, str]] = list(ROWS)
        self.elements: list[Element] = []
        self.clicked: list[str] = []
        self.filled: list[str] = []
        self.scroll_y = 0

    def is_closed(self) -> bool:
        return False

    def title(self) -> str:
        return "A title"

    def goto(self, url: str, **_: object) -> None:
        self.url, self.time = url, 0.0

    def wait_for_timeout(self, ms: int) -> None:
        if not self.paused and not self.stuck:
            self.time += ms / 1000

    def wait_for_selector(self, *_: object, **__: object) -> None:
        return None

    def locator(self, _: str) -> Any:
        class Nothing:
            first = property(lambda self: self)

            def is_visible(self) -> bool:
                return False

            def count(self) -> int:
                return 0

        return Nothing()

    def get_by_role(self, role: str, name: Any, exact: bool = False) -> Found:
        if not isinstance(name, str):
            return Found([])
        return self._matching(name, exact) if role == "button" else Found([])

    def get_by_text(self, name: str, exact: bool = False) -> Found:
        return Found([])

    def get_by_label(self, name: str, exact: bool = False) -> Found:
        return self._matching(name, exact)

    get_by_placeholder = get_by_label

    def _matching(self, name: str, exact: bool) -> Found:
        return Found(
            [
                e
                for e in self.elements
                if (e.facts["shown"].lower() == name.lower() if exact
                    else name.lower() in e.facts["shown"].lower())
            ]
        )  # fmt: skip

    def evaluate(self, script: str, arg: Any = None) -> Any:
        if script == page_scripts.BLOCK_FACTS:
            return {"length": "9999", "text": self.text, **self.walls}
        if script == page_scripts.YOUTUBE_RESULTS:
            return self.rows
        if script == page_scripts.PLAYER_STATE:
            return {
                "present": self.present, "paused": self.paused, "time": self.time,
                "volume": self.volume, "muted": self.muted, "ad": self.ad,
                "title": "Player title", "channel": "Label",
            }  # fmt: skip
        if script == page_scripts.PLAYER_DO:
            what, value = arg
            if what in ("play", "pause"):
                self.paused = what == "pause"
            else:
                setattr(self, what, value)
            return True
        if script == page_scripts.BODY_TEXT:
            return self.text
        if script == page_scripts.SCROLL:
            before, self.scroll_y = self.scroll_y, self.scroll_y + 500
            return before
        if script == page_scripts.SCROLL_Y:
            return self.scroll_y
        raise AssertionError("a script that is not one of the fixed ones")


class FakeBrowsing:
    def __init__(self, page: FakePage) -> None:
        self.page = page
        self.results: list[Any] = []
        self.played: list[Any] = []
        self.media_page: Any = None
        self.refused: list[str] = []

    @property
    def pages(self) -> list[FakePage]:
        return [self.page]

    def clear_notes(self) -> None:
        self.refused.clear()

    def refusals(self) -> list[str]:
        return list(self.refused)


class FakeWindow:
    def __init__(self, page: FakePage | None = None) -> None:
        self.browsing = FakeBrowsing(page or FakePage())
        self.living, self.playing, self.closed, self.pumps = True, False, 0, 0

    def alive(self) -> bool:
        return self.living

    def pump(self, milliseconds: int) -> None:
        self.pumps += 1
        time.sleep(0.005)

    def media_playing(self) -> bool:
        return self.playing

    def close(self) -> None:
        self.closed += 1


class Rig:
    def __init__(self, idle: float = 600, clock: Callable[[], float] = time.monotonic) -> None:
        self.page = FakePage()
        self.windows: list[FakeWindow] = []

        def launch() -> FakeWindow:
            self.windows.append(FakeWindow(self.page))
            return self.windows[-1]

        self.session = BrowserSession(launch, idle, clock)
        found = [*browser_tools(self.session, GUARD), *media_tools(self.session, GUARD)]
        self.tools = {t.name: t for t in found}

    def call(self, tool: str, **inputs: str) -> Any:
        return self.tools[tool].invoke(inputs)


@pytest.fixture
def rig() -> Any:
    made = Rig()
    yield made
    made.session.shutdown()


def wait_until(check: Callable[[], bool], seconds: float = 3.0) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if check():
            return True
        time.sleep(0.01)
    return False


# --- the session -------------------------------------------------------------------


def test_nothing_starts_until_a_call_that_may_open(rig: Rig) -> None:
    assert rig.call("media.control", action="status").stage == "not_open"
    assert rig.call("browser.read").stage == "not_open"
    assert rig.call("browser.close").outputs["note"] == "the browser was not open"
    assert rig.windows == []
    assert rig.call("browser.open", url="example.com").outputs["status"] == "done"
    assert len(rig.windows) == 1


def test_a_window_closed_by_hand_is_replaced(rig: Rig) -> None:
    rig.call("browser.open", url="example.com")
    rig.windows[0].living = False
    assert wait_until(lambda: rig.windows[0].closed == 1)
    assert rig.call("browser.read").stage == "not_open"
    assert rig.call("browser.open", url="example.com").ok
    assert len(rig.windows) == 2


def test_idle_closes_the_window_unless_something_is_playing() -> None:
    now = [0.0]
    rig = Rig(idle=60, clock=lambda: now[0])
    rig.call("browser.open", url="example.com")
    window = rig.windows[0]
    window.playing = True
    now[0] = 1000
    seen = window.pumps
    assert wait_until(lambda: window.pumps > seen + 3) and window.closed == 0
    window.playing = False
    now[0] = 2000
    assert wait_until(lambda: window.closed == 1) and not rig.session.open
    rig.session.shutdown()


def test_a_slow_job_times_out_and_shutdown_closes_the_window() -> None:
    rig = Rig()
    let_go = threading.Event()
    with pytest.raises(BrowserTimeout):
        rig.session.run(lambda _: let_go.wait(5), 0.05, opens=True)
    let_go.set()
    with pytest.raises(NoWindow):
        BrowserSession(FakeWindow, 1).run(lambda _: 1, 1)
    rig.session.shutdown()
    assert rig.windows[0].closed == 1


def test_no_browser_is_a_plain_failure() -> None:
    def none() -> FakeWindow:
        raise NoBrowser("no browser could be started")

    session = BrowserSession(none, 60)
    tool = {t.name: t for t in browser_tools(session, GUARD)}["browser.open"]
    result = tool.invoke({"url": "https://example.com"})
    assert not result.ok and result.stage == "no_browser"
    session.shutdown()


# --- browser.* ---------------------------------------------------------------------


def test_open_refuses_local_addresses_before_starting_a_browser(rig: Rig) -> None:
    for url in ("http://127.0.0.1:8420", "localhost:8420", "file:///C:/x", "javascript:1"):
        result = rig.call("browser.open", url=url)
        assert not result.ok and result.stage == "address", url
    assert rig.windows == []
    assert full_url("example.com:8080/a") == "https://example.com:8080/a"


def test_scroll_and_read_report_what_happened(rig: Rig) -> None:
    rig.call("browser.open", url="example.com")
    assert rig.call("browser.scroll", direction="down").outputs["status"] == "done"
    assert rig.call("browser.read").outputs["text"] == "hello"


def element(rig: Rig, shown: str, **facts: str) -> None:
    base = {"tag": "button", "type": "", "shown": shown, "href": ""}
    rig.page.elements.append(Element(rig.page, {**base, **facts}))


def test_a_click_is_judged_on_what_the_control_says(rig: Rig) -> None:
    rig.call("browser.open", url="example.com")
    element(rig, "Buy now")
    element(rig, "Videos")
    assert rig.call("browser.click", name="now").stage == "needs_approval"
    assert rig.page.clicked == []
    assert rig.call("browser.click", name="Videos").outputs["status"] == "done"
    assert rig.call("browser.click", name="Nothing").stage == "not_found"
    element(rig, "Continue", secret_form="yes")  # noqa: S106 - a page fact
    assert rig.call("browser.click", name="Continue").stage == "sensitive"


def test_fill_refuses_secret_fields_and_never_reports_the_text(rig: Rig) -> None:
    rig.call("browser.open", url="example.com")
    element(rig, "Search", tag="input", type="search")
    element(rig, "Code", tag="input", type="text", autocomplete="one-time-code")
    assert rig.call("browser.fill", field="Password", text="x").stage == "sensitive"
    assert rig.call("browser.fill", field="Code", text="123456").stage == "sensitive"
    assert rig.page.filled == []
    result = rig.call("browser.fill", field="Search", text="private\nwords")
    assert result.outputs["status"] == "done" and rig.page.filled == ["private words"]
    assert "private" not in str(result.outputs) + str(result.landed)


def test_walls_are_failures_with_a_reason(rig: Rig) -> None:
    rig.page.walls = {"captcha": "yes"}
    result = rig.call("browser.open", url="example.com")
    assert not result.ok and result.outputs["blocked"] == "captcha"
    assert "not try to get past" in result.error
    bot = {"error": "Sign in to confirm you're not a bot"}
    assert wall_in("https://youtube.com/watch", bot) == "bot check"
    region = {"error": "The uploader has not made this video available in your country"}
    assert wall_in("https://youtube.com/watch", region) == "region block"
    assert wall_in("https://accounts.google.com/x", {}) == "sign-in wall"
    article = {"length": "20000", "text": "how a captcha knows you are a robot: unusual traffic"}
    assert wall_in("https://news.example/a", article) is None
    assert str(Blocked("captcha")).startswith("captcha")


# --- media.* -------------------------------------------------------------------------


def test_play_is_done_only_when_the_time_moves(rig: Rig) -> None:
    result = rig.call("media.play", query="Bollywood songs 2011")
    assert result.outputs["status"] == "done" and result.outputs["title"] == "Player title"
    assert result.outputs["url"] == "https://www.youtube.com/watch?v=vid00000001"
    rig.page.stuck = True
    stuck = rig.call("media.play", query="Bollywood songs 2011")
    assert stuck.outputs["status"] == "unverified" and stuck.landed == ()


def test_an_advertisement_is_reported_not_skipped(rig: Rig) -> None:
    rig.page.ad = True
    result = rig.call("media.play", query="songs")
    assert result.outputs["status"] == "unverified"
    assert media.AD_NOTE in result.outputs["note"]
    assert rig.page.clicked == []


def test_pause_resume_next_previous_volume_mute(rig: Rig) -> None:
    rig.call("media.play", query="Bollywood songs 2011")
    assert rig.call("media.control", action="pause").outputs["status"] == "done"
    assert rig.call("media.control", action="status").outputs["playing"] == "no"
    assert rig.call("media.control", action="resume").outputs["status"] == "done"
    after = rig.call("media.control", action="next")
    assert after.outputs["url"].endswith("vid00000002")
    assert rig.call("media.control", action="next").stage == "no_next"
    back = rig.call("media.control", action="previous")
    assert back.outputs["url"].endswith("vid00000001")
    assert rig.call("media.control", action="volume", value="40%").outputs["volume"] == "40"
    assert rig.call("media.control", action="volume", value="up").outputs["volume"] == "60"
    assert rig.call("media.control", action="mute").outputs["muted"] == "yes"
    assert rig.call("media.control", action="mute", value="off").outputs["muted"] == "no"


def test_no_results_and_no_player_fail(rig: Rig) -> None:
    rig.page.rows = []
    assert rig.call("media.play", query="x").stage == "no_results"
    rig.page.rows, rig.page.present = list(ROWS), False
    assert rig.call("media.play", query="x").stage == "no_player"
    assert rig.call("media.control", action="pause").stage == "no_player"


# --- through the executor --------------------------------------------------------------


class Role:
    said: str | None = None

    def refusal(self) -> str | None:
        return self.said


class Switch:
    paused = False


def test_the_record_hides_what_was_typed_and_holds_apply(rig: Rig) -> None:
    log, role, switch = Log(), Role(), Switch()
    executor = Executor(
        registry=build_registry(),
        tools=rig.tools,
        approvals=Approvals(),  # type: ignore[arg-type]
        actions=log,
        now=lambda: NOW,
    )
    hold_screen(executor, role, switch)  # type: ignore[arg-type]
    executor.run("browser.open", {"url": "https://example.com/a?key=SECRET"}, target="x")
    element(rig, "Search", tag="input", type="text")
    element(rig, "Subscribe")
    typed = executor.run("browser.fill", {"field": "Search", "text": "SECRET"}, target="x")
    assert typed.result is Result.SUCCEEDED  # type: ignore[union-attr]
    assert "SECRET" not in str([(a.inputs, a.outputs, a.error) for a in log.rows])

    switch.paused = True
    held = executor.run("media.play", {"query": "songs"}, target="x")
    assert held.result is Result.REFUSED  # type: ignore[union-attr]
    switch.paused, role.said = False, "standby"
    refused = executor.run("browser.open", {"url": "https://example.com"}, target="x")
    assert refused.error == "standby"  # type: ignore[union-attr]
    closed = executor.run("browser.close", {}, target="x")
    assert closed.result is Result.SUCCEEDED  # type: ignore[union-attr]


def test_an_approved_click_is_tied_to_the_page_it_was_asked_on(rig: Rig) -> None:
    executor = Executor(
        registry=build_registry(),
        tools=rig.tools,
        approvals=Approvals(),  # type: ignore[arg-type]
        actions=Log(),
        now=lambda: NOW,
    )
    executor.snapshots["browser.click"] = PagePin(rig.session)
    rig.call("browser.open", url="https://shop.example/cart?s=1")
    element(rig, "Buy now")
    inputs = {"name": "Buy now"}
    request = executor.request("browser.click", inputs, target="Buy now")
    assert "On page: https://shop.example/cart" in request.consequences
    assert "s=1" not in request.consequences
    waiting = executor.run("browser.click", inputs, target="x", approval_id=request.id)
    assert isinstance(waiting, Pending) and rig.page.clicked == []
    executor.decide(request.id, granted=True, via=Channel.LOCAL_UI)
    rig.page.url = "https://other.example/pay"
    moved = executor.run("browser.click", inputs, target="x", approval_id=request.id)
    assert moved.result is Result.REFUSED and rig.page.clicked == []  # type: ignore[union-attr]
    rig.page.url = "https://shop.example/cart?s=1"
    done = executor.run("browser.click", inputs, target="x", approval_id=request.id)
    assert done.result is Result.SUCCEEDED and rig.page.clicked == ["Buy now"]  # type: ignore[union-attr]
