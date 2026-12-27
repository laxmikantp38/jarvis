"""Talking comes first: the team pauses at once, finishes its step, and goes on afterwards."""

from __future__ import annotations

import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from datetime import timedelta

import psutil
import pytest

from aos.app.system.talking import ON, OVER, Talking, asked_for, says_bye
from aos.common.timeutil import utc_now
from aos.common.workhold import Hold, run_heavy, wait_for

BURN = "import time\nend=time.time()+{s}\nwhile time.time()<end: pass"


def until(true: Callable[[], object], limit: float = 5.0) -> float:
    began = time.monotonic()
    while not true():
        assert time.monotonic() - began < limit, "it took too long"
        time.sleep(0.01)
    return time.monotonic() - began


@pytest.fixture
def hold() -> Iterator[Hold]:
    made = Hold()
    yield made
    made.open()


def talking(hold: Hold, **times: float) -> Talking:
    return Talking(hold, **{"resume_after_s": 0.4, "report_after_s": 0.2, **times})


class Steps:
    """A team job: steps one after another, each done exactly once."""

    def __init__(self, hold: Hold, count: int, step_s: float = 0.05, asked: object = None) -> None:
        self.done: list[int] = []
        self.inside = False
        self._hold, self._count, self._step_s, self._asked = hold, count, step_s, asked
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self) -> None:
        with self._hold.working("Meera", self._asked):  # type: ignore[arg-type]
            for step in range(self._count):
                self._hold.rest()
                self.inside = True
                time.sleep(self._step_s)
                self.done.append(step)
                self.inside = False


def burning(seconds: float = 30) -> subprocess.Popen[bytes]:
    return subprocess.Popen([sys.executable, "-c", BURN.format(s=seconds)])


def cpu_used(pid: int) -> float:
    family = [psutil.Process(pid), *psutil.Process(pid).children(recursive=True)]
    return float(sum(p.cpu_times().user for p in family))


# --- (a) talking starts while the team is using the processor -------------------------------


def test_heavy_work_and_jobs_pause_within_two_seconds_and_the_cpu_falls(hold: Hold) -> None:
    process, job = burning(), Steps(hold, 1000)
    try:
        hold.adopt(process.pid, "drawing a reel")
        until(lambda: cpu_used(process.pid) > 0.2, limit=30)
        talk = talking(hold, resume_after_s=60)
        began = time.monotonic()
        talk.opened("the voice")
        until(lambda: not hold.busy(), limit=2.0)
        assert time.monotonic() - began < 2.0
        assert sorted(hold.held()) == ["Meera", "drawing a reel"]
        steps, used = len(job.done), cpu_used(process.pid)
        time.sleep(0.6)
        assert len(job.done) == steps, "nothing goes on during the talk"
        assert cpu_used(process.pid) - used < 0.05, "a suspended process uses no processor time"
        talk.stop()
        until(lambda: cpu_used(process.pid) > used + 0.1)
    finally:
        hold.open()
        for each in [*psutil.Process(process.pid).children(recursive=True), process]:
            each.kill()


def test_heavy_work_started_during_a_talk_waits_too(hold: Hold) -> None:
    talk = talking(hold, resume_after_s=0.6)
    talk.heard("typing")
    began = time.monotonic()
    done = run_heavy([sys.executable, "-c", "print('drawn')"], 60, "drawing a reel", hold)
    assert time.monotonic() - began >= 0.5
    assert (done.returncode, done.stdout.strip()) == (0, "drawn")


def test_time_spent_suspended_is_not_counted_as_a_timeout(hold: Hold) -> None:
    process = burning(0.3)
    helper = hold.adopt(process.pid, "a video")
    hold.close()
    threading.Timer(2.5, hold.open).start()
    assert wait_for(process, 2.4, hold) == 0
    hold.drop(helper)


def test_a_process_that_works_too_long_is_still_stopped(hold: Hold) -> None:
    with pytest.raises(subprocess.TimeoutExpired):
        run_heavy([sys.executable, "-c", BURN.format(s=30)], 0.5, "a video", hold)
    assert hold.held() == hold.busy() == []


# --- (b) the talk ends ----------------------------------------------------------------------


def test_after_the_quiet_time_everything_goes_on_and_finishes_once(hold: Hold) -> None:
    job, talk, kicked = Steps(hold, 12), talking(hold), []
    talk.kick = lambda: kicked.append(1)
    until(lambda: job.done)
    talk.heard("a message to the team")
    until(lambda: hold.held() == ["Meera"])
    assert len(job.done) < 12
    until(lambda: not hold.shut)
    job.thread.join(5)
    assert job.done == list(range(12)), "from where it stopped: nothing lost, nothing twice"
    assert kicked == [1]


def test_an_open_talk_never_times_out_and_the_quiet_time_starts_at_its_end(hold: Hold) -> None:
    talk = talking(hold)
    talk.opened("the voice")
    time.sleep(0.7)
    assert hold.shut
    talk.closed("the voice")
    time.sleep(0.2)
    assert hold.shut
    until(lambda: not hold.shut, limit=2)


def test_a_goodbye_ends_it_at_once(hold: Hold) -> None:
    talk = talking(hold, resume_after_s=60)
    talk.heard("typing")
    talk.over("he said bye")
    assert not hold.shut


def test_each_new_message_keeps_the_discussion_going(hold: Hold) -> None:
    talk = talking(hold)
    for _ in range(4):
        talk.heard("typing")
        time.sleep(0.2)
    assert hold.shut


# --- what he asked for in the talk itself -----------------------------------------------------


def test_work_asked_for_in_this_talk_goes_on(hold: Hold) -> None:
    talk = talking(hold, resume_after_s=60)
    old = Steps(hold, 500, asked=utc_now() - timedelta(minutes=5))
    talk.heard("a message to the team")
    mine = Steps(hold, 5, asked=utc_now())
    mine.thread.join(3)
    assert len(mine.done) == 5
    until(lambda: hold.held() == ["Meera"])
    before = len(old.done)
    time.sleep(0.3)
    assert len(old.done) == before
    talk.stop()


def test_the_services_own_work_is_never_held(hold: Hold) -> None:
    hold.close()
    hold.rest()  # an alarm, the heartbeat: not declared as team work, so this returns at once


def test_a_cancelled_job_does_not_wait_for_the_talk_to_end(hold: Hold) -> None:
    hold.close()
    with hold.working("Meera"):
        hold.rest(lambda: True)


# --- his commands -----------------------------------------------------------------------------


def test_pause_team_holds_until_resume_team(hold: Hold) -> None:
    talk = talking(hold)
    assert "until" in talk.command("pause team", "telegram")
    talk.heard("typing")
    time.sleep(0.7)
    assert hold.shut, "no timeout ends a pause he asked for"
    assert talk.command("resume the team tomorrow", "telegram") == ""  # not the exact words
    assert talk.command("Resume the team, please", "telegram") == "Team resumed"
    assert not hold.shut


def test_resume_team_during_a_talk_lasts_until_that_talk_is_over(hold: Hold) -> None:
    talk = talking(hold, resume_after_s=0.3)
    talk.opened("the voice")
    talk.resume_team()
    talk.heard("typing")
    assert not hold.shut
    talk.closed("the voice")
    until(lambda: not talk.as_json()["talking"], limit=2)
    talk.heard("typing")
    assert hold.shut, "the next discussion pauses the team again"


@pytest.mark.parametrize(
    ("said", "do"),
    [("pause team", "pause"), ("/pause", ""), ("Pause the team now", "pause"),
     ("@chief resume the team", "resume"), ("resume team work.", "resume"),
     ("pause team meeting for monday", ""), ("ask the team to pause ads", "")],
)  # fmt: skip
def test_the_commands_are_exact(said: str, do: str) -> None:
    assert asked_for(said) == do


@pytest.mark.parametrize(
    "said", ["bye", "Ok bye", "thanks, bye", "good night", "that's all", "bas"]
)
def test_goodbyes(said: str) -> None:
    assert says_bye(said)


@pytest.mark.parametrize(
    "said", ["stop the ads campaign now", "bye bye offer reel", "what about ads"]
)
def test_not_goodbyes(said: str) -> None:
    assert not says_bye(said)


# --- telling ----------------------------------------------------------------------------------


def test_what_does_not_pause_is_named_and_not_killed(
    hold: Hold, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("INFO")
    told: list[tuple[str, str]] = []
    job, talk = Steps(hold, 2, step_s=0.8), talking(hold, resume_after_s=1.2)
    talk.tell = lambda title, body: told.append((title, body))
    until(lambda: job.inside)
    talk.heard("typing")
    until(lambda: told)
    assert told[0][0] == ON
    assert "Not paused yet, finishing a step: Meera" in told[0][1]
    until(lambda: hold.held() == ["Meera"])
    assert job.done == [0], "the step it was in was finished"
    until(lambda: len(told) == 2)
    assert told[1][0] == OVER
    job.thread.join(3)
    assert job.done == [0, 1]
    said = caplog.text
    assert "team paused: typing" in said
    assert "not paused after" in said
    assert "team resumed after" in said


def test_a_talk_that_holds_nothing_sends_nothing(hold: Hold) -> None:
    told: list[str] = []
    talk = talking(hold)
    talk.tell = lambda title, _body: told.append(title)
    talk.heard("typing")
    until(lambda: not hold.shut)
    assert told == []


def test_the_app_is_told_of_each_change(hold: Hold) -> None:
    shown: list[str] = []
    talk = talking(hold)
    talk.announce = lambda state: shown.append(state["text"])
    talk.heard("typing")
    until(lambda: not hold.shut)
    until(lambda: shown[-1] == "Team running")
    assert shown[0] == ON
