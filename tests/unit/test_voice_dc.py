"""A mic with a constant offset: taken out once, and a silent mic is reported."""

from __future__ import annotations

import math
from array import array

import pytest

from aos.voice_app.audio import SILENT_RMS, Microphone
from aos.voice_app.clap import ClapDetector
from aos.voice_app.dc import DcBlocker, HumFilter
from aos.voice_app.mic_watch import FALLBACK, OK, SILENT, SILENT_S, MicSupervisor
from aos.voice_app.wake import BLOCK_SAMPLES, Segmenter, rms
from tests.unit.test_voice_mic import Clock, FakeMic, step

OFFSET = 496


def chunk(loudness: float = 0.0, offset: int = OFFSET, pitch: float = 220.0) -> bytes:
    return array(
        "h",
        (
            int(offset + loudness * math.sqrt(2) * math.sin(2 * math.pi * pitch * i / 16000))
            + (i % 3 - 1)  # the mic's own 1-2 of noise
            for i in range(BLOCK_SAMPLES)
        ),
    ).tobytes()


def test_offset_silence_reads_near_zero_and_speech_keeps_its_level() -> None:
    assert rms(chunk()) > 490  # what the mic delivers: almost the speech threshold
    filtering = DcBlocker()
    assert max(rms(filtering.process(chunk())) for _ in range(5)) < 2
    for _ in range(3):
        said = filtering.process(chunk(2000))
    assert rms(said) == pytest.approx(2000, rel=0.03)


def test_the_state_is_carried_across_chunks_and_reset_on_open() -> None:
    whole = DcBlocker()
    parts = DcBlocker()
    sound = chunk(1000)
    assert parts.process(sound[:700]) + parts.process(sound[700:]) == whole.process(sound)
    whole.reset()
    assert rms(whole.process(chunk(offset=-3000))) < 2


def test_every_listener_gets_the_cleaned_chunk_and_a_clap_still_wakes() -> None:
    got: list[bytes] = []
    mic = Microphone(got.append)
    claps = ClapDetector(threshold=6000.0)
    quiet = chunk()
    click = array("h", [OFFSET] * BLOCK_SAMPLES)
    click[10:40] = array("h", [OFFSET + 20000, OFFSET - 20000] * 15)
    for sound in [quiet] * 8 + [click.tobytes()] + [quiet] * 6 + [click.tobytes()] + [quiet] * 6:
        mic.deliver(sound)
    heard = [claps.feed(c) for c in got]
    assert any(heard)
    assert rms(got[3]) < 2 and mic.sounded_at > 0  # the clicks are sound


def test_speech_over_an_offset_is_cut_as_one_utterance() -> None:
    filtering = DcBlocker()
    segmenter = Segmenter(threshold=500.0)
    sounds = [chunk()] * 10 + [chunk(1500)] * 12 + [chunk()] * 25
    cut = [s for s in (segmenter.feed(filtering.process(c)) for c in sounds) if s is not None]
    assert len(cut) == 1


def test_silence_under_an_offset_never_counts_as_sound() -> None:
    mic = Microphone(lambda _chunk: None)
    for _ in range(20):
        mic.deliver(chunk())
    assert mic.sounded_at == 0.0 and rms(DcBlocker().process(chunk())) < SILENT_RMS


@pytest.mark.parametrize("plugged", [True, False])
def test_a_silent_mic_is_said_and_cleared_without_reopening(
    monkeypatch: pytest.MonkeyPatch, plugged: bool
) -> None:
    monkeypatch.setattr(MicSupervisor, "_watch", lambda _self: None)
    clock = Clock()
    mic = FakeMic(clock)
    mic.sounded_at = 0.0
    if not plugged:
        mic.plugged = {""}
    watch = MicSupervisor(mic, chosen=lambda: "Desk mic", clock=clock)
    watch.open()
    state, usual, device = watch.status.state, watch.status.problem, mic.opened
    assert state == (OK if plugged else FALLBACK)
    opened = 0
    for _ in range(int(SILENT_S) + 2):
        mic.last_chunk = clock.now  # chunks keep arriving
        step(watch, clock, 1.0)
        opened += watch.status.problem == SILENT
    assert opened and watch.status.problem == SILENT and watch.status.state == state
    assert mic.opened == device and watch.reconnects == 0
    mic.sounded_at = mic.last_chunk = clock.now
    step(watch, clock, 1.0)
    assert watch.status.problem == usual


def tone(pitch: float, loudness: float, seconds: float = 1.0) -> bytes:
    peak = loudness * math.sqrt(2)
    steps = range(int(seconds * 16000))
    return array(
        "h", (round(peak * math.sin(2 * math.pi * pitch * i / 16000)) for i in steps)
    ).tobytes()


@pytest.mark.parametrize(
    ("pitch", "least", "most"),
    [(50, 0.0, 0.08), (60, 0.0, 0.14), (120, 0.85, 1.0), (300, 0.97, 1.03), (3000, 0.97, 1.03)],
)
def test_mains_hum_goes_and_a_voice_stays(pitch: float, least: float, most: float) -> None:
    out = HumFilter().process(tone(pitch, 1000))[16000:]  # after it has settled
    assert least <= rms(out) / 1000 <= most


def test_the_hum_filter_carries_its_state_and_forgets_it_on_reset() -> None:
    whole, parts = HumFilter(), HumFilter()
    sound = tone(300, 1000)
    first = whole.process(sound)
    assert parts.process(sound[:700]) + parts.process(sound[700:]) == first
    whole.reset()
    assert whole.process(sound) == first


def test_quiet_speech_over_hum_is_cut_as_one_utterance_through_the_mic() -> None:
    got: list[bytes] = []
    mic = Microphone(got.append)
    hum, voice = array("h", tone(50, 425, 6.0)), array("h", tone(300, 800, 2.0))
    for i, value in enumerate(voice):
        hum[32000 + i] += value
    sound = hum.tobytes()
    for at in range(0, len(sound), BLOCK_SAMPLES * 2):
        mic.deliver(sound[at : at + BLOCK_SAMPLES * 2])
    segmenter = Segmenter(threshold=500.0)
    assert len([s for s in map(segmenter.feed, got) if s is not None]) == 1
