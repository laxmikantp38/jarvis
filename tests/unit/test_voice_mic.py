"""A lost or vanished microphone comes back; the chosen one is taken again; muted stays closed."""

from __future__ import annotations

import pytest

from aos.voice_app.audio import AudioUnavailable
from aos.voice_app.mic_watch import FALLBACK, LOOK_EVERY_S, LOST, MAX_RETRY_S, OK, MicSupervisor


class Clock:
    now = 100.0

    def __call__(self) -> float:
        return self.now


class FakeMic:
    def __init__(self, clock: Clock) -> None:
        self.clock = clock
        self.plugged = {"", "Desk mic"}
        self.opened: str | None = None
        self.active = True
        self.last_chunk = 0.0
        self.sounded_at = float("inf")  # sound is coming in unless a test says otherwise
        self.refreshed = 0

    @property
    def is_open(self) -> bool:
        return self.opened is not None

    def open(self, device: str = "") -> None:
        if device not in self.plugged:
            raise AudioUnavailable(f"{device or 'no microphone'} is not connected")
        self.opened, self.active, self.last_chunk = device, True, self.clock()

    def close(self) -> None:
        self.opened = None

    def devices(self) -> list[str]:
        return [d for d in self.plugged if d]

    def refresh(self) -> None:
        self.refreshed += 1


@pytest.fixture
def watch(monkeypatch: pytest.MonkeyPatch) -> tuple[MicSupervisor, FakeMic, Clock, list[str]]:
    monkeypatch.setattr(MicSupervisor, "_watch", lambda _self: None)  # ticked by hand
    clock = Clock()
    mic = FakeMic(clock)
    states: list[str] = []
    supervisor = MicSupervisor(
        mic, chosen=lambda: "Desk mic", changed=lambda s: states.append(s.state), clock=clock
    )
    return supervisor, mic, clock, states


def step(supervisor: MicSupervisor, clock: Clock, seconds: float) -> None:
    clock.now += seconds
    supervisor.tick()


def test_a_stalled_device_falls_back_and_is_taken_back(
    watch: tuple[MicSupervisor, FakeMic, Clock, list[str]],
) -> None:
    supervisor, mic, clock, states = watch
    supervisor.open()
    assert mic.opened == "Desk mic" and states == [OK]
    step(supervisor, clock, 4.0)  # no chunks for a few seconds
    assert states[-1] == LOST and not mic.is_open
    step(supervisor, clock, 1.0)
    assert mic.opened == "" and states[-1] == FALLBACK
    assert supervisor.reconnects == 1
    clock.now += LOOK_EVERY_S
    mic.last_chunk = clock.now
    supervisor.tick()
    assert mic.opened == "Desk mic" and states[-1] == OK


def test_a_vanished_device_is_retried_with_a_capped_backoff(
    watch: tuple[MicSupervisor, FakeMic, Clock, list[str]],
) -> None:
    supervisor, mic, clock, states = watch
    supervisor.open()
    mic.plugged, mic.active = set(), False
    step(supervisor, clock, 0.5)
    assert states[-1] == LOST
    for _ in range(12):
        step(supervisor, clock, MAX_RETRY_S)
    assert supervisor._retry_s == MAX_RETRY_S
    mic.plugged = {""}
    step(supervisor, clock, MAX_RETRY_S)
    assert mic.opened == "" and mic.refreshed > 0


def test_muted_keeps_the_stream_closed(
    watch: tuple[MicSupervisor, FakeMic, Clock, list[str]],
) -> None:
    supervisor, mic, clock, _states = watch
    supervisor.open()
    supervisor.close()
    step(supervisor, clock, 60.0)
    supervisor.reopen()
    assert not mic.is_open


def test_no_microphone_at_all_is_reported_and_keeps_trying(
    watch: tuple[MicSupervisor, FakeMic, Clock, list[str]],
) -> None:
    supervisor, mic, clock, _states = watch
    mic.plugged = set()
    with pytest.raises(AudioUnavailable):
        supervisor.open()
    mic.plugged = {"Desk mic"}
    step(supervisor, clock, 2.0)
    assert mic.opened == "Desk mic"
