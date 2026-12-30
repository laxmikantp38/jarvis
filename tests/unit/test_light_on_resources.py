"""One heavy job at a time, memory limits, and a restart that opens everything again."""

from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import psutil
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from aos.adapters.media import motion_edit, render_worker
from aos.app.system import limits as limits_module
from aos.app.system.limits import HEAVY_MB, MISSES, SERVICE_MB, VOICE_MB, Limits
from aos.app.system.quit import QuitSwitch
from aos.common.company import ENV, FILE, company
from aos.common.timeutil import utc_now
from aos.common.workhold import HEAVY_CORES, Hold, run_heavy
from aos.desktop import again
from aos.entrypoints.api.system_api import register_system_api

SLEEP = [sys.executable, "-c", "import time; time.sleep(0.6)"]


def test_a_reel_is_drawn_by_its_own_process() -> None:
    assert motion_edit.render is render_worker.render


def test_heavy_work_takes_turns_and_the_wait_is_not_its_time() -> None:
    hold, spans = Hold(), []

    def work() -> None:
        with hold.working("Zoya"):
            assert run_heavy(SLEEP, 30, "a test", hold).returncode == 0
        spans.append(time.monotonic())

    began = time.monotonic()
    threads = [threading.Thread(target=work) for _ in range(3)]
    for each in threads:
        each.start()
    time.sleep(0.3)
    assert len(hold.helpers()) <= 1
    for each in threads:
        each.join(30)
    assert len(spans) == 3
    assert max(spans) - began >= 1.8, "one after another"


@pytest.mark.skipif(not hasattr(psutil.Process, "cpu_affinity"), reason="macOS cannot")
def test_heavy_work_gets_at_most_half_of_the_computer() -> None:
    code = "import psutil, time; time.sleep(0.5); print(len(psutil.Process().cpu_affinity()))"
    done = run_heavy([sys.executable, "-c", code], 30, "a test", Hold())
    assert int(done.stdout) <= HEAVY_CORES


# --- memory ------------------------------------------------------------------------------------


def limits(size: float, **more: object) -> tuple[Limits, list[str]]:
    done: list[str] = []
    made = Limits(
        voice_pid=os.getpid,
        restart_voice=lambda: done.append("voice"),
        restart_all=lambda: done.append("all"),
        hold=Hold(),
        size=lambda _process: size,
    )
    for key, value in more.items():
        setattr(made, key, value)
    return made, done


def test_a_voice_of_normal_size_that_answers_is_left_alone() -> None:
    made, done = limits(VOICE_MB - 1)
    assert made() == []
    assert done == []


def test_a_voice_that_grew_is_started_again_but_not_in_a_talk() -> None:
    made, done = limits(VOICE_MB + 1)
    made.hold.close()
    assert made() == []
    made.hold.open()
    assert [key for key, _, _ in made()] == ["voice-limit"]
    assert done == ["voice"]


def test_a_voice_that_stopped_answering_is_started_again_after_three_looks() -> None:
    made, done = limits(1, voice_answers=lambda: False)
    for _ in range(MISSES - 1):
        assert made() == []
    assert "did not answer" in made()[0][2]
    assert done == ["voice"]


def test_heavy_work_that_grew_is_ended() -> None:
    made, _ = limits(HEAVY_MB + 1, voice_pid=lambda: None)
    result: list[int] = []
    long = [sys.executable, "-c", "import time; time.sleep(60)"]
    worker = threading.Thread(
        target=lambda: result.append(run_heavy(long, 90, "a reel", made.hold).returncode)
    )
    worker.start()
    while not made.hold.helpers():
        time.sleep(0.02)
    assert [key for key, _, _ in made()] == ["heavy-limit"]
    worker.join(10)
    assert result and result[0] != 0


def test_the_service_restarts_only_when_quiet_and_not_again_and_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    grown = SimpleNamespace(rss=(SERVICE_MB + 1) * 1024 * 1024)
    monkeypatch.setattr(
        limits_module.psutil, "Process", lambda _pid: SimpleNamespace(memory_info=lambda: grown)
    )
    made, done = limits(1, voice_pid=lambda: None)
    assert made() == []
    made.quiet = lambda: True
    assert [key for key, _, _ in made()] == ["service-limit"]
    assert made() == []
    assert done == ["all"]


# --- restart -----------------------------------------------------------------------------------


def client(switch: QuitSwitch) -> TestClient:
    app = FastAPI()
    runtime = SimpleNamespace(
        quit=switch, settings=SimpleNamespace(agent_name="Bravo", server=SimpleNamespace(port=8420))
    )
    register_system_api(app, runtime)  # type: ignore[arg-type]
    address = "http://127.0.0.1:8420"
    return TestClient(app, base_url=address, headers={"Origin": address})


def test_a_restart_quits_and_has_everything_opened_again(tmp_path: Path) -> None:
    stopped, opened = threading.Event(), []
    switch = QuitSwitch(
        tmp_path / "flag",
        lambda *a, **k: None,
        utc_now,
        stop_after_s=0.01,
        hard_exit=lambda _c: None,
    )
    switch.bind(stopped.set, opened.append)
    web = client(switch)
    assert web.post("/api/system/restart", json={}).status_code == 400
    assert not switch.flag.exists()
    answer = web.post("/api/system/restart", json={"confirm": True})
    assert "Bravo is restarting" in answer.json()["message"]
    assert stopped.wait(3)
    assert opened == [os.getpid()]
    web.post("/api/system/restart", json={"confirm": True})
    assert opened == [os.getpid()], "asked twice, opened once"


def test_nothing_stops_when_it_could_not_be_opened_again(tmp_path: Path) -> None:
    def broken(_pid: int) -> None:
        raise OSError

    switch = QuitSwitch(tmp_path / "flag", lambda *a, **k: None, utc_now)
    switch.bind(lambda: pytest.fail("stopped"), broken)
    assert client(switch).post("/api/system/restart", json={"confirm": True}).status_code == 503
    assert not switch.requested
    assert not switch.flag.exists()


def test_the_opener_runs_apart_and_waits_for_the_window(tmp_path: Path) -> None:
    asked: list[tuple[list[str], dict[str, object]]] = []
    again.spawn(42, lambda command, **options: asked.append((command, options)))
    command, options = asked[0]
    assert command[1:] == ["-m", "aos.desktop.again", "42"]
    assert options["creationflags" if sys.platform == "win32" else "start_new_session"]
    assert again.window_closed(tmp_path)
    with again.SingleInstance(tmp_path):
        assert not again.window_closed(tmp_path)


def test_a_quit_ends_a_render_that_is_still_going_and_the_process(tmp_path: Path) -> None:
    hold, left = Hold(), []
    long = [sys.executable, "-c", "import time; time.sleep(60)"]
    work = threading.Thread(target=lambda: run_heavy(long, 90, "a test", hold), daemon=True)
    work.start()
    while not hold.helpers():
        time.sleep(0.02)
    process = hold.helpers()[0][1]
    switch = QuitSwitch(
        tmp_path / "flag", lambda *a, **k: None, utc_now, stop_after_s=60, hard_exit=left.append
    )
    switch.leave(hold)
    assert process.is_running(), "an ordinary stop leaves it to its own end"
    assert not left
    switch.request("app")
    switch.leave(hold)
    work.join(10)
    assert not work.is_alive()
    assert left == [0]


# --- the company's name ------------------------------------------------------------------------


def test_the_company_name_may_come_from_the_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / FILE).write_text('name = "In File"\n', encoding="utf-8")
    (tmp_path / ".env").write_text(f"{ENV}=In Env File\n", encoding="utf-8")
    assert company(tmp_path).name == "In Env File"
    monkeypatch.setenv(ENV, "In Environment")
    assert company(tmp_path).name == "In Environment"
