"""`run.py voice-test`: how well the local detector hears the names, here, with his voice.

He says each name 20 times and then talks normally for 2 minutes; the tool counts hits, misses,
false wakes and the delay after the last sound, and suggests a sensitivity by running the same
audio again at other levels. The audio stays in memory and is dropped, unless he says to keep
it. `--files <folder>` measures WAV files instead: a file whose name starts with a listened-for
name is that call, any other file is talk that must wake nothing. Nothing goes online.
"""

from __future__ import annotations

import argparse
import json
import time
import urllib.request
import wave
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from aos.voice_app.detector import Detector, DetectorUnavailable
from aos.voice_app.keywords import Name
from aos.voice_app.match import LEAST_SAMPLES
from aos.voice_app.wake import BLOCK_SAMPLES, FLOOR_RATIO, SAMPLE_RATE, rms, seconds_of

if TYPE_CHECKING:
    from aos.adapters.system.settings import Settings

SAID = 20
CALL_S = 90.0
"""The longest one name's round records."""
TALK_S = 120.0
REFRACTORY_S = 2.0
LEVELS = (0.2, 0.35, 0.5, 0.65, 0.8, 0.9)
LEAD_S, TAIL_S = 0.5, 1.0
LEARN_TAKES, LEARN_S, LEARN_LEVEL = 12, 2.0, 700.0
CHUNK = BLOCK_SAMPLES * 2

Build = Callable[[float], Detector]
"""A detector for all the names at one sensitivity."""


@dataclass(frozen=True, slots=True)
class Heard:
    name: str
    delay_s: float
    """After the last sound that counts as speech."""


@dataclass
class Row:
    name: str
    said: int = 0
    hits: int = 0
    false: int = 0
    delays: list[float] = field(default_factory=list)
    suggested: float = 0.5

    @property
    def misses(self) -> int:
        return max(0, self.said - self.hits)


def chunks_of(audio: bytes) -> Iterable[bytes]:
    return (audio[i : i + CHUNK] for i in range(0, len(audio), CHUNK))


def hear(detector: Detector, audio: bytes, bar: float = 500.0) -> list[Heard]:
    """Every detection in one recording, with its delay."""
    detector.reset()
    found: list[Heard] = []
    now, voiced, woke = 0.0, 0.0, -REFRACTORY_S
    for chunk in chunks_of(audio):
        now += seconds_of(chunk)
        if rms(chunk) >= bar:
            voiced = now
        name = detector.feed(chunk)
        if name and now - woke >= REFRACTORY_S:
            woke = now
            found.append(Heard(name, max(0.0, now - voiced)))
    return found


def bar_of(audio: bytes) -> float:
    """What counts as speech in this recording: well above its quietest tenth."""
    levels = sorted(rms(c) for c in chunks_of(audio))
    floor = levels[len(levels) // 10] if levels else 0.0
    return max(500.0, floor * FLOOR_RATIO)


@dataclass
class Recording:
    expected: str
    """The name called in it, or "" for ordinary talk."""
    audio: bytes
    times: int
    """How often the name was called."""


def judge(detector: Detector, names: Sequence[str], recordings: Sequence[Recording]) -> list[Row]:
    rows = {name: Row(name) for name in names}
    for take in recordings:
        heard = hear(detector, take.audio, bar_of(take.audio))
        own = [h for h in heard if h.name == take.expected]
        if take.expected in rows:
            row = rows[take.expected]
            row.said += take.times
            row.hits += min(len(own), take.times)
            row.delays.extend(h.delay_s for h in own[: take.times])
        for other in (h for h in heard if h.name != take.expected):
            if other.name in rows:
                rows[other.name].false += 1
    return list(rows.values())


def suggest(
    build: Build, names: Sequence[str], recordings: Sequence[Recording]
) -> dict[str, float]:
    """Per name: the most hits less false wakes (a false wake counts double), nearest 0.5."""
    scores: dict[str, list[tuple[int, float, float]]] = {name: [] for name in names}
    for level in LEVELS:
        for row in judge(build(level), names, recordings):
            scores[row.name].append((row.hits - 2 * row.false, -abs(level - 0.5), level))
    return {name: max(found)[2] for name, found in scores.items() if found}


def table(rows: Sequence[Row], minutes_of_talk: float = 0.0) -> str:
    lines = [f"{'name':<14}{'said':>5}{'hit':>5}{'miss':>6}{'false':>7}{'delay':>9}{'suggest':>9}"]
    for row in rows:
        delay = f"{1000 * sum(row.delays) / len(row.delays):.0f} ms" if row.delays else "-"
        lines.append(
            f"{row.name:<14}{row.said:>5}{row.hits:>5}{row.misses:>6}{row.false:>7}"
            f"{delay:>9}{row.suggested:>9.2f}"
        )
    if minutes_of_talk:
        lines.append(f"false wakes are over all audio, {minutes_of_talk:.1f} min of it talk")
    return "\n".join(lines)


# --------------------------------------------------------------------------- the two sources


def expected_from(stem: str, names: Sequence[str]) -> str:
    """The longest listened-for name the file name starts with (spaces as _ or -)."""
    plain = stem.lower().replace("_", " ").replace("-", " ")
    found = [n for n in names if plain == n or plain.startswith(n + " ")]
    return max(found, key=len, default="")


def read_folder(folder: Path, names: Sequence[str]) -> list[Recording]:
    takes: list[Recording] = []
    for path in sorted(folder.glob("*.wav")):
        with wave.open(str(path), "rb") as wav:
            form = (wav.getframerate(), wav.getnchannels(), wav.getsampwidth())
            if form != (SAMPLE_RATE, 1, 2):
                print(f"  skipped {path.name}: it is not 16 kHz mono 16-bit")
                continue
            audio = wav.readframes(wav.getnframes())
        pad = [bytes(int(s * SAMPLE_RATE) * 2) for s in (LEAD_S, TAIL_S)]
        expected = expected_from(path.stem, names)
        takes.append(Recording(expected, pad[0] + audio + pad[1], 1 if expected else 0))
    return takes


def record(seconds: float, device: str) -> bytes:
    """From the mic until Enter or the time is up; in memory only."""
    import threading

    from aos.voice_app.audio import Microphone

    held: list[bytes] = []
    done = threading.Event()
    mic = Microphone(held.append)
    mic.open(device)
    try:
        threading.Thread(target=lambda: (input(), done.set()), daemon=True).start()
        end = time.monotonic() + seconds
        while not done.is_set() and time.monotonic() < end:
            time.sleep(0.1)
        if not done.is_set():
            print("  time is up; press Enter to go on")
            done.wait()
    finally:
        mic.close()
    return b"".join(held)


def guided(names: Sequence[Name], device: str) -> list[Recording]:
    takes = []
    for name in names:
        print(f"\n  Say '{name.phrases[0]}' {SAID} times, pausing between. Press Enter to start,")
        input("  and Enter again when you are done. ")
        takes.append(Recording(name.name, record(CALL_S, device), SAID))
    print("\n  Now talk normally for 2 minutes, without using any of the names.")
    input("  Press Enter to start. ")
    takes.append(Recording("", record(TALK_S, device), 0))
    return takes


def keep(recordings: Sequence[Recording], folder: Path) -> None:
    from aos.voice_app.transcribe import wav_bytes

    folder.mkdir(parents=True, exist_ok=True)
    for index, take in enumerate(recordings, 1):
        label = (take.expected or "talk").replace(" ", "_")
        (folder / f"{label}_{index}.wav").write_bytes(wav_bytes(take.audio))
    print(f"  kept in {folder}")


def say_it(name: str, device: str) -> list[bytes]:
    """Takes of one word: he presses Enter, says it, and it is taken for two seconds."""
    from aos.voice_app.audio import Microphone

    held: list[bytes] = []
    takes: list[bytes] = []
    mic = Microphone(held.append)
    mic.open(device)
    try:
        while len(takes) < LEARN_TAKES:
            input(f"  {len(takes) + 1} of {LEARN_TAKES}: press Enter, then say '{name}'. ")
            held.clear()
            time.sleep(LEARN_S)
            audio = b"".join(held)
            if max((rms(c) for c in chunks_of(audio)), default=0.0) >= LEARN_LEVEL:
                takes.append(audio)
            else:
                print("  Too quiet. Come closer and say it again.")
    finally:
        mic.close()
    return takes


def learn(environment: str, word: str, said: Sequence[bytes]) -> int:
    from aos.voice_app.samples import SamplesLocked, WakeSamples

    if len(said) < LEAST_SAMPLES:
        print(f"  {len(said)} recordings of it; at least {LEAST_SAMPLES} are needed.")
        return 1
    try:
        WakeSamples.of(environment).learn(word, said)
    except SamplesLocked as failure:
        print(f"  {failure}")
        return 1
    print(f"  Kept, encrypted on this computer. Restart the service to use them for '{word}'.")
    return 0


def learn_from(settings: Settings, args: argparse.Namespace, keys: Sequence[str], mic: str) -> int:
    if args.forget:
        return forget(settings.environment, args.forget.strip().lower())
    word = args.learn.strip().lower()
    if word not in keys:
        print(f"  '{word}' is not listened for. Add it to [voice_app] wake_names first.")
        return 1
    if not args.files and listening(settings.voice_app.api_base):
        print("  Mute the voice (the header mic icon) or stop the service first.")
        return 1
    if args.files:
        said = [t.audio for t in read_folder(args.files, keys) if t.expected == word]
    else:
        said = say_it(word, mic)
    return learn(settings.environment, word, said)


def forget(environment: str, word: str) -> int:
    from aos.voice_app.samples import SamplesLocked, WakeSamples

    try:
        gone = WakeSamples.of(environment).forget(word)
    except SamplesLocked as failure:
        print(f"  {failure}")
        return 1
    print(f"  Your recordings of '{word}' are deleted." if gone else "  There are none.")
    return 0


def listening(api_base: str) -> bool:
    """Whether the service's voice has the mic open now."""
    try:
        with urllib.request.urlopen(f"{api_base}/api/voice/live", timeout=2) as answer:  # noqa: S310
            state = json.loads(answer.read().decode("utf-8"))
        return bool(state.get("enabled")) and not state.get("muted")
    except (OSError, ValueError):
        return False


def main(argv: list[str] | None = None) -> int:
    from aos.adapters.system.settings import Settings
    from aos.common.paths import data_dir
    from aos.voice_app.detector import build_detector
    from aos.voice_app.wiring import choices_of, detector_for, names_for, people_of

    parser = argparse.ArgumentParser(prog="voice-test", description="Tune the wake word.")
    parser.add_argument("--files", type=Path, help="measure WAV files instead of the mic")
    parser.add_argument("--echo", action="store_true", help="measure the echo through the mic")
    parser.add_argument("--learn", metavar="NAME", help="keep your recordings of a wake word")
    parser.add_argument("--forget", metavar="NAME", help="delete your recordings of it")
    args = parser.parse_args(argv)
    settings = Settings()
    if args.echo:
        from aos.voice_app import echo_test

        if listening(settings.voice_app.api_base):
            print("  Mute the voice (the header mic icon) or stop the service first.")
            return 1
        chosen = choices_of(settings).input_device(settings.voice_app.input_device)
        return echo_test.run(settings.voice_app.api_base, chosen)
    people, _briefs = people_of(settings)
    names = names_for(settings, people)
    keys = [n.name for n in names]
    chosen = choices_of(settings).input_device(settings.voice_app.input_device)
    if args.learn or args.forget:
        return learn_from(settings, args, keys, chosen)

    def build(level: float) -> Detector:
        return build_detector(names, dict.fromkeys(keys, level))

    try:
        build(settings.voice_app.wake_sensitivity)
        if args.files:
            takes = read_folder(args.files, keys)
        elif listening(settings.voice_app.api_base):
            print("  Mute the voice (the header mic icon) or stop the service first.")
            return 1
        else:
            takes = guided(names, chosen)
        if not takes:
            print("  nothing to measure")
            return 1
        now = detector_for(settings, names, choices_of(settings))
        rows = judge(now, keys, takes)
        best = suggest(build, keys, takes)
    except DetectorUnavailable as failure:
        print(f"  the wake word is off: {failure}")
        return 1
    for row in rows:
        row.suggested = best.get(row.name, settings.voice_app.wake_sensitivity)
    talk = sum(seconds_of(t.audio) for t in takes if not t.expected) / 60
    print("\n" + table([r for r in rows if r.said or r.false], talk))
    print("\n  Set a suggestion in Settings > Voice.")
    agreed = not args.files and input("  Keep the recordings? [y/N] ").strip().lower() == "y"
    if agreed:
        keep(takes, data_dir(settings.environment) / "voice_test")
    return 0
