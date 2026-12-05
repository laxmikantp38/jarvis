"""NVIDIA speech behind the Speech and Transcriber ports.

Text to speech is Magpie Multilingual: Devanagari goes to the Hindi voice and
everything else to the English one, in chunks short enough for the service.
Speech to text is Parakeet when the language is known (Hindi or English) with
Whisper large-v3 behind it, and Whisper first when it is not - a Hinglish voice
note is exactly that case. Every failure comes back as a MediaError that says
what happened; none of it ever crashes a caller.
"""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from aos.adapters.media.audio import set_tempo, write_wav
from aos.adapters.media.riva_backend import TTS_RATE
from aos.ports.media import MediaError, VoiceInfo

log = logging.getLogger(__name__)

HINDI, ENGLISH = "hi-IN", "en-US"
LANGUAGES = (HINDI, ENGLISH)
MAX_CHUNK = 280
WHISPER_TIMEOUT = 6.0
WHISPER_PAUSE = 600.0
VOICE_CACHE_SECONDS = 24 * 3600
DEVANAGARI = re.compile("[ऀ-ॿ]")
SENTENCE_END = re.compile("(?<=[.!?।॥])\\s+|\\n+")
SOFT_BREAK = re.compile("(?<=[,;:])\\s+|\\s+")


class SpeechBackend(Protocol):
    def synthesize(self, text: str, voice: str, language: str) -> bytes: ...

    def recognize(
        self, model: str, wav: Path, language: str, timeout: float | None = None
    ) -> tuple[str, float | None]: ...

    def voices(self) -> list[tuple[str, str]]: ...

    def check(self, what: str) -> str: ...


@dataclass(frozen=True, slots=True)
class VoicePick:
    """Which voice speaks each language, and how fast."""

    hindi: str
    english: str
    rate: float = 1.0


ROMAN_HINDI = frozenset(
    {
        "hai",
        "hain",
        "kya",
        "nahi",
        "nahin",
        "aap",
        "aapka",
        "aapki",
        "mera",
        "meri",
        "tum",
        "hum",
        "kal",
        "aaj",
        "abhi",
        "karo",
        "kijiye",
        "namaste",
        "dhanyavaad",
        "shukriya",
        "kaise",
        "theek",
        "acha",
        "accha",
        "bahut",
        "mein",
        "hoga",
        "hogi",
        "raha",
        "rahi",
        "tha",
        "thi",
        "kyun",
        "kuch",
        "sab",
        "yeh",
        "woh",
        "batao",
        "dikhao",
        "bhejo",
        "bhai",
        "ji",
    }
)
"""Common romanised Hindi words; two of them in one chunk make it Hinglish."""
WORD = re.compile(r"[a-z]+")


def language_of(text: str) -> str:
    """hi-IN for Devanagari or romanised Hindi (two or more common words), else en-US."""
    if DEVANAGARI.search(text):
        return HINDI
    hits = {w for w in WORD.findall(text.lower()) if w in ROMAN_HINDI}
    return HINDI if len(hits) >= 2 else ENGLISH  # noqa: PLR2004 - one word can be English


def pick_answer(results: dict[str, tuple[str, float | None]]) -> str:
    """Choose between the Hindi and English readings of the same audio.

    The higher average confidence wins. Without confidences, Devanagari from the Hindi reading
    wins, then whichever has more words.
    """
    heard = {code: (text.strip(), score) for code, (text, score) in results.items() if text.strip()}
    if not heard:
        return ""
    if len(heard) == 1:
        return next(iter(heard.values()))[0]
    scores = {code: score for code, (_, score) in heard.items() if score is not None}
    if len(scores) == len(heard):
        return heard[max(scores, key=lambda code: scores[code])][0]
    hindi = heard.get(HINDI)
    if hindi and DEVANAGARI.search(hindi[0]):
        return hindi[0]
    return max(heard.values(), key=lambda pair: len(pair[0].split()))[0]


def asr_language(hint: str) -> str:
    """The recogniser language for a browser or user hint; empty when unknown or mixed."""
    lowered = hint.strip().lower()
    if lowered.startswith("hi") and lowered != "hinglish":
        return HINDI
    if lowered.startswith("en"):
        return ENGLISH
    return ""


def chunks(text: str, limit: int = MAX_CHUNK) -> list[str]:
    """Sentences grouped up to `limit` characters; a longer sentence is split at its commas."""
    pieces: list[str] = []
    for raw in SENTENCE_END.split(text.strip()):
        sentence = raw.strip()
        if sentence:
            pieces.extend(_split_long(sentence, limit))
    grouped: list[str] = []
    for piece in pieces:
        if grouped and len(grouped[-1]) + 1 + len(piece) <= limit:
            grouped[-1] = f"{grouped[-1]} {piece}"
        else:
            grouped.append(piece)
    return grouped


def routed(text: str, one_voice: bool = False) -> list[str]:
    """Chunks where each run of same-language sentences is grouped on its own.

    A message that mixes English and Hindi is therefore spoken sentence by sentence in the
    right voice. With one named voice there is nothing to switch, so it is plain chunking.
    """
    if one_voice:
        return chunks(text)
    runs: list[tuple[str, list[str]]] = []
    for raw in SENTENCE_END.split(text.strip()):
        sentence = raw.strip()
        if not sentence:
            continue
        language = language_of(sentence)
        if runs and runs[-1][0] == language:
            runs[-1][1].append(sentence)
        else:
            runs.append((language, [sentence]))
    return [piece for _, run in runs for piece in chunks(" ".join(run))]


def _split_long(sentence: str, limit: int) -> list[str]:
    if len(sentence) <= limit:
        return [sentence]
    parts: list[str] = []
    current = ""
    for word in SOFT_BREAK.split(sentence):
        if current and len(current) + 1 + len(word) > limit:
            parts.append(current)
            current = word
        else:
            current = f"{current} {word}".strip()
    if current:
        parts.append(current)
    return [part[i : i + limit] for part in parts for i in range(0, len(part), limit)]


class NvidiaSpeech:
    """Implements Speech and Transcriber."""

    def __init__(
        self,
        backend: SpeechBackend,
        picks: Callable[[], VoicePick],
        cache_file: Path | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._backend = backend
        self._picks = picks
        self._cache_file = cache_file
        self._clock = clock
        self._listed: tuple[float, list[VoiceInfo]] | None = None
        self._whisper_until = 0.0

    @property
    def name(self) -> str:
        return "nvidia:magpie-multilingual"

    # --- speaking ---------------------------------------------------------------

    def speak(self, text: str, out: Path, voice: str = "") -> Path:
        if not text.strip():
            msg = "nothing to say"
            raise MediaError(msg)
        pick = self._picks()
        audio = b"".join(self._synthesize(c, voice, pick) for c in routed(text, bool(voice)))
        if not audio:
            msg = "the voice service returned no audio"
            raise MediaError(msg)
        write_wav(audio, out, TTS_RATE)
        try:
            set_tempo(out, pick.rate)
        except MediaError as failure:
            log.warning("kept the normal speaking rate: %s", failure)
        return out

    def _synthesize(self, chunk: str, voice: str, pick: VoicePick) -> bytes:
        """One chunk in its own language, so a mixed message switches voice mid-way."""
        language = _voice_language(voice) if voice else language_of(chunk)
        chosen = voice or (pick.hindi if language == HINDI else pick.english)
        return self._backend.synthesize(chunk, chosen, language)

    # --- listening --------------------------------------------------------------

    def transcribe(self, audio: Path, language: str = "") -> str:
        """Words from a 16 kHz mono WAV; empty when nothing could be made out.

        A known language goes to Parakeet, with Whisper behind it. An unknown or mixed one goes
        to Whisper first, on a short leash; while Whisper is down, Parakeet runs in both
        languages at once and the more confident answer wins.
        """
        known = asr_language(language)
        errors: list[str] = []
        if known:
            return self._known(audio, known, errors)
        if not self.whisper_down():
            try:
                text, _ = self._backend.recognize("whisper", audio, "", WHISPER_TIMEOUT)
            except MediaError as failure:
                self._whisper_until = self._clock() + WHISPER_PAUSE
                log.warning("whisper is failing; skipping it for 10 minutes: %s", failure)
                errors.append(f"whisper: {failure}")
            else:
                if text.strip():
                    return text.strip()
        return self._either_language(audio, errors)

    def whisper_down(self) -> bool:
        """True while Whisper is being skipped after a failure (NVIDIA's side, not ours)."""
        return self._clock() < self._whisper_until

    def _known(self, audio: Path, known: str, errors: list[str]) -> str:
        answered = False
        for model in ("parakeet", "whisper"):
            if model == "whisper" and self.whisper_down():
                continue
            try:
                text, _ = self._backend.recognize(
                    model, audio, known, WHISPER_TIMEOUT if model == "whisper" else None
                )
            except MediaError as failure:
                errors.append(f"{model}: {failure}")
                if model == "whisper":
                    self._whisper_until = self._clock() + WHISPER_PAUSE
                continue
            answered = True
            if text.strip():
                return text.strip()
        if answered:
            return ""
        raise MediaError(" | ".join(errors))

    def _either_language(self, audio: Path, errors: list[str]) -> str:
        """Parakeet in Hindi and English at once; the answer with the higher confidence."""
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = {
                code: pool.submit(self._backend.recognize, "parakeet", audio, code)
                for code in LANGUAGES
            }
        results: dict[str, tuple[str, float | None]] = {}
        for code, job in jobs.items():
            try:
                results[code] = job.result()
            except MediaError as failure:
                errors.append(f"parakeet {code}: {failure}")
        if not results:
            raise MediaError(" | ".join(errors))
        return pick_answer(results)

    # --- the voice list -----------------------------------------------------------

    def voices(self) -> list[VoiceInfo]:
        """Hindi and English voices from the server, cached for a day (and on disk)."""
        now = self._clock()
        if self._listed and now - self._listed[0] < VOICE_CACHE_SECONDS:
            return list(self._listed[1])
        stored = self._read_cache()
        if stored and now - stored[0] < VOICE_CACHE_SECONDS:
            self._listed = stored
            return list(stored[1])
        try:
            found = _wanted(self._backend.voices())
        except MediaError:
            if stored:  # an old list beats none
                return list(stored[1])
            raise
        self._listed = (now, found)
        self._write_cache(now, found)
        return list(found)

    def _read_cache(self) -> tuple[float, list[VoiceInfo]] | None:
        if self._cache_file is None or not self._cache_file.is_file():
            return None
        try:
            body = json.loads(self._cache_file.read_text("utf-8"))
            voices = [VoiceInfo(v["name"], v["language"], v["label"]) for v in body["voices"]]
            return float(body["at"]), voices
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def _write_cache(self, at: float, found: list[VoiceInfo]) -> None:
        if self._cache_file is None:
            return
        listed = [{"name": v.name, "language": v.language, "label": v.label} for v in found]
        try:
            self._cache_file.parent.mkdir(parents=True, exist_ok=True)
            self._cache_file.write_text(json.dumps({"at": at, "voices": listed}), "utf-8")
        except OSError:
            log.warning("could not keep the voice list on disk", exc_info=True)


def _voice_language(voice: str) -> str:
    """'Magpie-Multilingual.HI-IN.Aria' -> hi-IN; anything unrecognised is English."""
    return HINDI if ".HI-IN." in voice.upper() else ENGLISH


def _wanted(found: list[tuple[str, str]]) -> list[VoiceInfo]:
    voices: list[VoiceInfo] = []
    for name, language in found:
        if language not in LANGUAGES:
            continue
        parts = name.split(".")[2:]  # after the model name and the language
        label = parts[0] if parts else name
        if len(parts) > 1:
            label = f"{label} ({', '.join(parts[1:])})"
        voices.append(VoiceInfo(name, language, label))
    return sorted(voices, key=lambda v: (v.language, v.label))
