"""The always-on wake gate, as pure functions: a loudness check per frame and wake parsing.

The segmenter cuts speech out of 30 ms frames of 16-bit mono audio with a plain energy
detector (RMS against a slowly following noise floor). Only those segments are sent for a
transcript, and only a transcript that starts with the wake word opens a conversation.

The parsing follows the browser's hands-free rules (`frontend/src/lib/wakeWord.ts`):
"<name> ..." goes to the Chief of Staff, "<name> team <member> ..." to that member. Extra direct
wake names (`[voice_app] wake_names`, name -> member key) open a conversation straight with their
member, with the same mishearing tolerance. Every name comes from configuration; nothing here
knows what it is.
"""

from __future__ import annotations

import logging
import math
import re
from array import array
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from aos.voice_app.romanize import romanize

if TYPE_CHECKING:
    from aos.voice_app.local_wake import Capture

log = logging.getLogger(__name__)

SAMPLE_RATE = 16_000
BLOCK_SAMPLES = 1024
"""Mic chunk size: 64 ms at 16 kHz."""
MIN_SEGMENT_S = 0.3
"""Shortest utterance worth a transcript: a short name ("Mona") is about this long."""
MAX_SEGMENT_S = 6.0
START_S = 0.06
"""Voiced audio in a row before a segment starts, so a click does not start one."""
END_SILENCE_S = 0.6
PRE_ROLL_S = 0.5
"""Audio kept from before the start, so the first syllable of the name is not cut."""
TAIL_S = 0.3
"""Quiet audio kept after the last voiced chunk: a soft ending ("-vis", "-na") is still sent."""
CALIBRATE_S = 0.25
"""The first audio only measures the room: the floor starts at its quietest chunk."""
FLOOR_RATIO = 2.5
"""Speech starts this many times louder than the room's noise floor (and above the threshold)."""
HOLD_RATIO = 1.6
"""Once started, speech goes on while this many times louder than the floor (hysteresis)."""
HOLD_THRESHOLD = 0.6
"""...and above this fraction of the threshold, so a soft syllable does not end the segment."""
FLOOR_FOLLOW = 0.05
FLOOR_SLOW = 0.2
"""While the level reads as speech, the floor follows at this fraction of the normal pace."""

CHIEF = "chief"
TEAM_WORDS = frozenset({"team", "teams", "teem", "tim", "टीम"})
FILLERS = frozenset({"hey", "hi", "hello", "ok", "okay", "oh", "arre", "are", "oye", "o", "ae"})
FUZZY_FROM = 4
VOWELS = "aeiou"
RIGHT_QUOTE = "\u2019"
APOSTROPHES = "'" + RIGHT_QUOTE
_LETTER = r"(?:[^\W_]|[\u0300-\u036f\u0900-\u0963\u0966-\u097f])"
"""A letter or digit, including Devanagari vowel signs, which Python's word class misses."""
_WORD = re.compile(rf"{_LETTER}+(?:[{APOSTROPHES}]{_LETTER}+)?")
LEAD_WORDS = 3
"""How far into an utterance the name may start and still be a wake."""
_LEADING = re.compile(r"^[\s,.:;!?\-\u2013\u2014]+")
MIN_ALIAS = 3
MIN_TITLE_WORD = 2


def rms(frame: bytes) -> float:
    """Loudness of one frame of 16-bit little-endian mono samples."""
    samples = array("h")
    samples.frombytes(frame[: len(frame) - len(frame) % 2])
    if not samples:
        return 0.0
    return math.sqrt(math.sumprod(samples, samples) / len(samples))


def seconds_of(audio: bytes | bytearray) -> float:
    return len(audio) / 2 / SAMPLE_RATE


@dataclass
class Segmenter:
    """Feeds on mic chunks; returns a finished speech segment (bytes) when one ends.

    Durations are counted in audio seconds, so any chunk size works. A segment starts on the
    loud bar (`is_speech`) and keeps going on the lower one (`is_voice`), so the soft parts of a
    word count as speech rather than as the silence that ends it.
    """

    threshold: float = 500.0
    floor: float = 100.0
    dropped_s: float | None = None
    """Length of the last utterance dropped as too short (for the debug log); caller clears it."""
    _heard_s: float = 0.0
    _voiced_s: float = 0.0
    _silent_s: float = 0.0
    _lead_s: float = 0.0
    """Pre-roll before the speech started; not counted towards the minimum length."""
    _skipping: bool = False
    _active: bool = False
    _segment: bytearray = field(default_factory=bytearray)
    _pre: deque[bytes] = field(default_factory=deque)

    def is_speech(self, level: float) -> bool:
        return level >= max(self.threshold, self.floor * FLOOR_RATIO)

    def is_voice(self, level: float) -> bool:
        return level >= max(self.threshold * HOLD_THRESHOLD, self.floor * HOLD_RATIO)

    def feed(self, frame: bytes) -> bytes | None:
        level = rms(frame)
        if self._calibrating(frame, level):
            return None
        speech = self.is_speech(level)
        if not self._active:
            # Learn the room's loudness all the time: quickly while quiet, slowly while loud, so a
            # steady background (fans, a noisy mic) above the fixed threshold raises the floor
            # instead of looking like endless speech.
            follow = FLOOR_FOLLOW if not speech else FLOOR_FOLLOW * FLOOR_SLOW
            self.floor += (level - self.floor) * follow
        if self._skipping:  # the rest of an over-long utterance: wait for silence
            self.floor += (level - self.floor) * FLOOR_FOLLOW * FLOOR_SLOW
            self._skipping = self._count_silence(frame, speech) < END_SILENCE_S
            return None
        if not self._active:
            self._maybe_start(frame, speech)
            return None
        return self._extend(frame, self.is_voice(level))

    def reset(self) -> None:
        self._active = self._skipping = False
        self._voiced_s = self._silent_s = 0.0
        self._segment = bytearray()
        self._pre.clear()

    def _calibrating(self, frame: bytes, level: float) -> bool:
        """The first moments set the floor to the room's quietest chunk, not a guess.

        Starting from a guess below a noisy mic's hiss made the hiss itself a six-second
        "utterance" after every unmute and every conversation, and hid the wake said meanwhile.
        """
        if self._heard_s >= CALIBRATE_S:
            return False
        self.floor = level if self._heard_s == 0.0 else min(self.floor, level)
        self._heard_s += seconds_of(frame)
        self._remember(frame)
        return True

    def _remember(self, frame: bytes) -> None:
        self._pre.append(frame)
        while len(self._pre) > 1 and sum(map(seconds_of, self._pre)) > PRE_ROLL_S + 0.07:
            self._pre.popleft()

    def _count_silence(self, frame: bytes, speech: bool) -> float:
        self._silent_s = 0.0 if speech else self._silent_s + seconds_of(frame)
        return self._silent_s

    def _maybe_start(self, frame: bytes, speech: bool) -> None:
        self._voiced_s = self._voiced_s + seconds_of(frame) if speech else 0.0
        self._remember(frame)
        if self._voiced_s >= START_S:
            self._active = True
            self._silent_s = 0.0
            self._segment = bytearray(b"".join(self._pre))
            self._lead_s = seconds_of(self._segment) - self._voiced_s
            self._pre.clear()

    def _extend(self, frame: bytes, voiced: bool) -> bytes | None:
        self._segment.extend(frame)
        silent = self._count_silence(frame, voiced)
        if seconds_of(self._segment) >= MAX_SEGMENT_S:
            done = bytes(self._segment)
            self.reset()
            self._skipping = True
            return done
        if silent < END_SILENCE_S:
            return None
        trailing = int(silent * SAMPLE_RATE) * 2
        spoken = seconds_of(self._segment) - silent - self._lead_s
        kept = int(TAIL_S * SAMPLE_RATE) * 2
        done = bytes(self._segment[: max(0, len(self._segment) - trailing + kept)])
        self.reset()
        if spoken >= MIN_SEGMENT_S:
            return done
        self.dropped_s = spoken
        return None


def note_segment(segmenter: Segmenter, segment: bytes | None) -> None:
    """Debug log of what the loudness gate did, so a missed wake can be told apart."""
    if segment is not None:
        log.info("wake gate: %.2f s sent (floor %.0f)", seconds_of(segment), segmenter.floor)
    elif segmenter.dropped_s is not None:
        log.info(
            "wake gate: %.2f s dropped as too short (floor %.0f)",
            segmenter.dropped_s,
            segmenter.floor,
        )
        segmenter.dropped_s = None


# --------------------------------------------------------------------------- wake parsing


@dataclass(frozen=True, slots=True)
class Person:
    key: str
    name: str
    title: str


@dataclass(frozen=True, slots=True)
class Wake:
    member: str | None
    """The member key (CHIEF for the Chief of Staff), or None when "team" named nobody known."""
    command: str
    """What followed the wake word (and the member), as heard."""
    capture: Capture | None = field(default=None, compare=False)
    """A local wake carries the audio instead: nothing was transcribed."""
    greeting: str = ""
    """Why she speaks first (he is back, or he pressed "say something"); nobody called."""
    opening: str = ""
    """For a greeting: what she is told, filled in just before the talk."""


@dataclass(frozen=True, slots=True)
class _Token:
    word: str
    end: int


def tokens(text: str) -> list[_Token]:
    found = []
    for match in _WORD.finditer(text):
        word = re.sub(f"[{APOSTROPHES}]s$", "", match.group(0).lower())
        word = word.replace("'", "").replace(RIGHT_QUOTE, "")
        found.append(_Token(word, match.end()))
    return found


def levenshtein(a: str, b: str) -> int:
    if a == b:
        return 0
    if not a or not b:
        return len(a) or len(b)
    row = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        nxt = [i]
        for j, cb in enumerate(b, 1):
            nxt.append(min(row[j] + 1, nxt[j - 1] + 1, row[j - 1] + (ca != cb)))
        row = nxt
    return row[-1]


def _sound_alikes(word: str) -> list[str]:
    """One generic sound-alike change: a vowel swapped, an "r" before a consonant dropped, v/w,
    j/ch/z."""
    out: list[str] = []
    for i, c in enumerate(word):
        if c in VOWELS:
            out.extend(word[:i] + v + word[i + 1 :] for v in VOWELS if v != c)
        if c == "r" and 0 < i < len(word) - 1 and word[i + 1] not in VOWELS:
            out.append(word[:i] + word[i + 1 :])
        if c in "vw":
            out.append(word[:i] + ("w" if c == "v" else "v") + word[i + 1 :])
        if c == "j":
            out.extend(word[:i] + s + word[i + 1 :] for s in ("ch", "z"))
    if word.endswith("s"):
        out.extend((word[:-1] + "z", word + "s", word[:-1] + "ce"))
    if word.endswith("z"):
        out.append(word[:-1] + "s")
    return out


def aliases_for(name: str) -> set[str]:
    """Mishearings derived from the spelling (never a fixed list): one or two sound-alikes."""
    base = re.sub(r"[\W_]", "", name.lower())
    if len(base) < FUZZY_FROM:
        return set()
    found = set()
    for once in _sound_alikes(base):
        found.add(once)
        found.update(_sound_alikes(once))
    found.discard(base)
    return {w for w in found if len(w) >= MIN_ALIAS}


def sounds(word: str, target: str, aliases: set[str] | frozenset[str] = frozenset()) -> bool:
    if not word or not target:
        return False
    if word == target:
        return True
    long_enough = len(target) >= FUZZY_FROM and len(word) >= FUZZY_FROM - 1
    return (long_enough and levenshtein(word, target) <= 1) or word in aliases


TITLE_ALIASES = {"ceo": CHIEF}
"""The Chief of Staff was called CEO: that word still reaches them."""


def find_member(word: str, people: list[Person]) -> str | None:
    """Key or first name exactly, then a title word, then the same with one letter off."""
    alias = TITLE_ALIASES.get(word)
    if alias and any(p.key == alias for p in people):
        return alias
    named = [
        (
            p.key,
            [p.key, *[t.word for t in tokens(p.name)][:1]],
            [t.word for t in tokens(p.title) if len(t.word) >= MIN_TITLE_WORD],
        )
        for p in people
    ]
    passes: tuple[Callable[[list[str], list[str]], bool], ...] = (
        lambda own, _t: word in own,
        lambda _o, title: word in title,
        lambda own, _t: any(sounds(word, w) for w in own),
        lambda _o, title: any(sounds(word, w) for w in title),
    )
    for check in passes:
        for key, own, title in named:
            if check(own, title):
                return key
    return None


def _wake_end(words: list[_Token], name: str, extra: tuple[str, ...]) -> int:
    parts = [t.word for t in tokens(name)]
    target = "".join(parts)
    if not target:
        return -1
    aliases = aliases_for(target) | {romanize(re.sub(r"\s+", "", a.lower())) for a in extra}
    # The name may follow a greeting the recogniser spelt oddly ("Hyes, <name>", "Hora <name>"):
    # it counts within the first words, not only at the very start.
    starts = range(min(len(words), LEAD_WORDS))
    for start in starts:
        for count in range(1, len(parts) + 2):
            if start + count > len(words):
                break
            heard = "".join(romanize(t.word) for t in words[start : start + count])
            if sounds(heard, target, aliases):
                return start + count
    return -1


def _rest(text: str, words: list[_Token], used: int) -> str:
    start = words[used - 1].end if used > 0 else 0
    return _LEADING.sub("", text[start:]).strip()


def direct_wakes(
    wake_names: dict[str, str], people: list[Person], name: str = ""
) -> tuple[dict[str, str], list[str]]:
    """The usable direct wake names, and a reason for each one left out.

    A name whose member is not on the team (yet) is left out, so nothing breaks before that
    member exists; so is one that is empty or the same as the assistant's own name.
    """
    keys = {p.key for p in people}
    own = "".join(t.word for t in tokens(name))
    usable: dict[str, str] = {}
    ignored: list[str] = []
    for wake, member in wake_names.items():
        spoken = "".join(t.word for t in tokens(wake))
        if not spoken or spoken == own:
            ignored.append(f"wake name {wake!r}: empty or the same as the assistant's name")
        elif member not in keys:
            ignored.append(f"wake name {wake!r}: no team member {member!r} yet")
        else:
            usable[wake] = member
    return usable, ignored


def _direct(words: list[_Token], direct: dict[str, str]) -> tuple[str, int] | None:
    """The member of the first direct wake name the words start with, and where it ends."""
    for wake, member in direct.items():
        at = _wake_end(words, wake, ())
        if at >= 0:
            return member, at
    return None


def parse_wake(
    transcript: str,
    name: str,
    people: list[Person],
    extra: tuple[str, ...] = (),
    direct: dict[str, str] | None = None,
) -> Wake | None:
    """The member and command in one utterance, or None when it does not start with a name.

    The assistant's own name wins over a direct wake name that sounds like it.
    """
    words = tokens(transcript)
    at = _wake_end(words, name, extra)
    if at < 0:
        found = _direct(words, direct or {})
        if found is None:
            return None
        member, used = found
        return Wake(member, _rest(transcript, words, used))
    if at < len(words) and words[at].word in TEAM_WORDS:
        who = words[at + 1].word if at + 1 < len(words) else ""
        key = find_member(romanize(who), people) if who else None
        if key is None:
            return Wake(None, _rest(transcript, words, min(len(words), at + 2)))
        used = at + 2
        person = next((p for p in people if p.key == key), None)
        names = [t.word for t in tokens(person.name)] if person else []
        if len(names) > 1 and used < len(words) and sounds(words[used].word, names[1]):
            used += 1  # "team Zoya Mirza": the surname is part of the name
        return Wake(key, _rest(transcript, words, used))
    return Wake(CHIEF, _rest(transcript, words, at))
