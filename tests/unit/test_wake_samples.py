"""A wake word matched against the owner's own recordings, and how those are kept."""

from __future__ import annotations

import math
import random
from array import array
from pathlib import Path

import pytest

from aos.voice_app.match import WINDOW_S, Match, Matcher, SampleDetector, limit_of, word_in
from aos.voice_app.samples import SamplesLocked, WakeSamples, with_samples
from aos.voice_app.wake import BLOCK_SAMPLES, SAMPLE_RATE

QUIET = bytes(SAMPLE_RATE)


class Keys(dict[str, str]):
    def set(self, name: str, value: str) -> None:
        self[name] = value

    def delete(self, name: str) -> None:
        self.pop(name, None)


class Spotter:
    def __init__(self, says: str | None = None) -> None:
        self.says = says
        self.resets = 0

    def feed(self, _chunk: bytes) -> str | None:
        return self.says

    def reset(self) -> None:
        self.resets += 1


def word(pitches: tuple[int, ...], seed: int, stretch: float = 1.0) -> bytes:
    """A made-up word: each pitch with its overtones for a moment, a little different each time."""
    dice = random.Random(seed)  # noqa: S311 - test sound
    out = array("h")
    for pitch in pitches:
        for i in range(int(SAMPLE_RATE * 0.14 * stretch)):
            t = i / SAMPLE_RATE
            wave = sum(math.sin(2 * math.pi * pitch * k * t) / k for k in (1, 2, 3))
            out.append(int(3000 * wave + dice.gauss(0, 60)))
    return QUIET + out.tobytes() + QUIET


MINE = (300, 900, 500, 1500)
OTHER = (1800, 400, 2400, 250)
SAMPLES = [word(MINE, n, 0.9 + n * 0.04) for n in range(6)]


def fires(detector: SampleDetector, sound: bytes) -> list[str]:
    step = BLOCK_SAMPLES * 2
    heard = (detector.feed(sound[i : i + step]) for i in range(0, len(sound), step))
    return [name for name in heard if name]


def test_the_word_is_heard_once_and_another_word_or_silence_is_not() -> None:
    matcher = Matcher(SAMPLES)
    new = word(MINE, 99, 1.07)
    assert matcher.find(new).distance < limit_of(0.5) < matcher.find(word(OTHER, 7)).distance
    assert matcher.find(b"").distance > 1
    for sound, expected in ((new, ["nova"]), (word(OTHER, 7), []), (QUIET * 4, [])):
        assert fires(SampleDetector(Spotter(), matcher, "nova", limit_of(0.5)), sound) == expected


def test_a_loose_match_counts_only_when_called_after_a_quiet_moment() -> None:
    matcher = Matcher(SAMPLES)
    talking = word(OTHER, 7)[len(QUIET) : -len(QUIET)]
    alone, in_talk = word(MINE, 99), QUIET + talking + word(MINE, 99)[len(QUIET) :]
    assert matcher.find(alone).after_quiet and not matcher.find(in_talk).after_quiet

    # the start of a sentence sliding out of the window is not a quiet moment
    sliding = word(MINE, 99)[len(QUIET) :] + QUIET * 3
    assert not matcher.find(sliding[: int(WINDOW_S * SAMPLE_RATE) * 2]).after_quiet

    class Loose:
        def __init__(self, after_quiet: bool) -> None:
            self.match = Match(limit_of(0.5) - 0.01, after_quiet)

        def find(self, _pcm: bytes) -> Match:
            return self.match

    for quiet, expected in ((True, ["nova"]), (False, [])):
        detector = SampleDetector(Spotter(), Loose(quiet), "nova", limit_of(0.5))  # type: ignore[arg-type]
        assert fires(detector, alone) == expected


def test_the_spotter_still_counts_and_is_reset_too() -> None:
    spotter = Spotter("mona")
    detector = SampleDetector(spotter, Matcher(SAMPLES), "nova", limit_of(0.5))
    assert detector.feed(QUIET[:3200]) == "mona"
    detector.reset()
    assert spotter.resets == 1


def test_only_the_spoken_part_is_kept() -> None:
    assert len(word_in(SAMPLES[0])) < len(SAMPLES[0]) - SAMPLE_RATE
    assert word_in(b"") == b""


def test_samples_are_encrypted_and_forgetting_removes_file_and_key(tmp_path: Path) -> None:
    keys = Keys()
    store = WakeSamples(tmp_path, "dev", keys)
    assert store.read() == {} and store.forget("nova") is False
    store.learn("nova", SAMPLES)
    first = store.path.read_bytes()
    assert store.read() == {"nova": SAMPLES} and b"nova" not in first
    store.learn("astra", SAMPLES)
    assert store.forget("astra") and list(store.read()) == ["nova"]
    now = store.path.read_bytes()
    store.path.write_bytes(first)  # an older copy no longer opens
    with pytest.raises(SamplesLocked):
        store.read()
    store.path.write_bytes(now)
    assert store.forget("nova") and not store.path.exists() and not keys


def test_a_failed_save_keeps_what_was_there(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = WakeSamples(tmp_path, "dev", Keys())
    store.learn("nova", SAMPLES)

    def refuse(*_: object) -> None:
        raise PermissionError

    monkeypatch.setattr("aos.voice_app.samples.os.replace", refuse)
    with pytest.raises(SamplesLocked):
        store.learn("nova", SAMPLES[:5])
    assert store.read() == {"nova": SAMPLES}


def test_the_spotter_works_alone_when_samples_are_locked_few_or_for_another_name(
    tmp_path: Path,
) -> None:
    keys = Keys()
    store = WakeSamples(tmp_path, "dev", keys)
    spotter = Spotter()
    store.learn("nova", SAMPLES[:2])
    assert with_samples(spotter, store, {"nova": 0.5}) is spotter
    store.learn("nova", SAMPLES)
    assert with_samples(spotter, store, {"mona": 0.5}) is spotter
    assert isinstance(with_samples(spotter, store, {"nova": 0.5}), SampleDetector)
    keys.clear()
    assert with_samples(spotter, store, {"nova": 0.5}) is spotter
