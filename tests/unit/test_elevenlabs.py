"""ElevenLabs as the primary voice with Magpie behind it, the pronunciation list, usage counts.

No network: the HTTP exchange and the Magpie engine are fakes.
"""

from __future__ import annotations

import json
import wave
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from aos.adapters.media import ffmpeg_tools
from aos.adapters.media.audio import FfmpegAudio
from aos.adapters.media.elevenlabs_tts import (
    API,
    DEFAULT_VOICE,
    ElevenLabsSpeech,
    ElevenPick,
)
from aos.adapters.media.speech_chain import FallbackSpeech
from aos.app.voice.profile import Profile, ProfileError, checked
from aos.app.voice.usage import UsageCounter
from aos.domain.voice import pronounce
from aos.ports.media import MediaError, SpeechUnavailable, VoiceInfo

SECRET = "xi-SECRET-0123456789abcdef"
SARAH, GEORGE = "EXAVITQu4vr4xnSDxMaL", "JBFqnCBsd6RMkjVDRZzb"
HINDI = "नमस्ते दुनिया।"
MAGPIE = "Magpie-Multilingual.EN-US.Aria"


@pytest.fixture(scope="module")
def mp3(tmp_path_factory: pytest.TempPathFactory) -> bytes:
    path = tmp_path_factory.mktemp("mp3") / "tone.mp3"
    ffmpeg_tools.run("-f", "lavfi", "-i", "sine=frequency=440:duration=0.5", str(path))
    return path.read_bytes()


class Wire:
    """A scripted ElevenLabs: each call is answered from the queue, and recorded."""

    def __init__(self, *answers: tuple[int, bytes] | Exception) -> None:
        self.answers = list(answers)
        self.calls: list[tuple[str, dict[str, str], bytes | None, float]] = []

    def __call__(
        self, url: str, headers: dict[str, str], data: bytes | None, timeout: float
    ) -> tuple[int, dict[str, str], bytes]:
        self.calls.append((url, headers, data, timeout))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer[0], {}, answer[1]


def eleven(wire: Wire, key: str = SECRET, tmp_path: Path | None = None) -> ElevenLabsSpeech:
    pick = ElevenPick(english=SARAH, hindi=GEORGE, model="eleven_multilingual_v2")
    cache = tmp_path / "voices.json" if tmp_path else None
    return ElevenLabsSpeech(lambda: key, lambda: pick, cache, wire)


class TestElevenLabs:
    def test_a_sentence_becomes_a_wav_and_the_request_is_the_documented_one(
        self, tmp_path: Path, mp3: bytes
    ) -> None:
        wire = Wire((200, mp3))
        out = eleven(wire).speak("Good morning.", tmp_path / "out.wav")
        with wave.open(str(out)) as made:
            assert (made.getnchannels(), made.getsampwidth(), made.getframerate()) == (1, 2, 24000)
        url, headers, data, timeout = wire.calls[0]
        assert url == f"{API}/text-to-speech/{SARAH}?output_format=mp3_44100_128"
        assert headers["xi-api-key"] == SECRET and timeout == 20.0
        assert json.loads(data or b"") == {
            "text": "Good morning.",
            "model_id": "eleven_multilingual_v2",
        }

    def test_hindi_text_uses_the_hindi_voice(self, tmp_path: Path, mp3: bytes) -> None:
        wire = Wire((200, mp3))
        eleven(wire).speak(HINDI, tmp_path / "hi.wav")
        assert f"/text-to-speech/{GEORGE}?" in wire.calls[0][0]

    def test_a_named_voice_overrides_the_profile(self, tmp_path: Path, mp3: bytes) -> None:
        wire = Wire((200, mp3))
        eleven(wire).speak("Hello", tmp_path / "x.wav", "TX3LPaxmHKxFdv7VOQHJ")
        assert "/text-to-speech/TX3LPaxmHKxFdv7VOQHJ?" in wire.calls[0][0]

    def test_the_wav_converts_to_an_ogg_voice_note(self, tmp_path: Path, mp3: bytes) -> None:
        wav = eleven(Wire((200, mp3))).speak("Wake up", tmp_path / "w.wav")
        note = FfmpegAudio().to_voice_note(wav, tmp_path / "w.ogg")
        assert note.read_bytes()[:4] == b"OggS"

    @pytest.mark.parametrize(
        ("status", "body", "lasting"),
        [
            (401, b'{"detail":{"status":"invalid_api_key"}}', True),
            (403, b"forbidden", True),
            (429, b'{"detail":{"status":"quota_exceeded"}}', True),
            (429, b'{"detail":"too many concurrent requests"}', False),
            (500, b"oops", False),
        ],
    )
    def test_refusals_say_whether_they_will_last(
        self, tmp_path: Path, status: int, body: bytes, lasting: bool
    ) -> None:
        with pytest.raises(SpeechUnavailable) as raised:
            eleven(Wire((status, body))).speak("Hello", tmp_path / "x.wav")
        assert raised.value.lasting is lasting and str(status) in str(raised.value)

    def test_no_key_is_a_lasting_refusal_without_a_request(self, tmp_path: Path) -> None:
        wire = Wire()
        with pytest.raises(SpeechUnavailable, match="no ElevenLabs key"):
            eleven(wire, key="").speak("Hello", tmp_path / "x.wav")
        assert wire.calls == []

    def test_the_key_never_appears_in_an_error(self, tmp_path: Path) -> None:
        echo = f"bad key {SECRET}".encode()
        with pytest.raises(MediaError) as refused:
            eleven(Wire((401, echo))).speak("Hello", tmp_path / "x.wav")
        assert SECRET not in str(refused.value)
        with pytest.raises(MediaError) as network:
            eleven(Wire(MediaError(f"could not reach {SECRET}"))).speak("Hello", tmp_path / "y.wav")
        assert SECRET not in str(network.value)

    def test_voices_are_listed_once_a_day_and_the_probe_costs_nothing(self, tmp_path: Path) -> None:
        listing = json.dumps(
            {
                "voices": [
                    {"voice_id": GEORGE, "name": "George"},
                    {"voice_id": SARAH, "name": "Sarah"},
                ]
            }
        ).encode()
        wire = Wire((200, listing))
        speaker = eleven(wire, tmp_path=tmp_path)
        assert [v.label for v in speaker.voices()] == ["George", "Sarah"]
        speaker.voices()
        assert len(wire.calls) == 1
        assert eleven(Wire(), tmp_path=tmp_path).voices()  # from disk, no request
        probe = eleven(Wire((200, listing))).probe()
        assert probe.ok and "2 voices" in probe.why
        assert eleven(Wire((401, b"no"))).probe().ok is False
        assert eleven(Wire(), key="").probe().why == "no ElevenLabs key is stored"


class FakeMagpie:
    name = "fake-magpie"

    def __init__(self) -> None:
        self.spoken: list[tuple[str, str]] = []

    def speak(self, text: str, out: Path, voice: str = "") -> Path:
        self.spoken.append((text, voice))
        out.write_bytes(b"RIFF-magpie")
        return out

    def voices(self) -> list[VoiceInfo]:
        return [VoiceInfo(MAGPIE, "en-US", "Aria")]


class FakePrimary:
    name = "fake-eleven"

    def __init__(self, *outcomes: Exception | None) -> None:
        self.outcomes = list(outcomes)
        self.spoken: list[tuple[str, str]] = []
        self.ready = True

    def speak(self, text: str, out: Path, voice: str = "") -> Path:
        self.spoken.append((text, voice))
        outcome = self.outcomes.pop(0) if self.outcomes else None
        if outcome is not None:
            raise outcome
        out.write_bytes(b"RIFF-eleven")
        return out

    def voices(self) -> list[VoiceInfo]:
        return [VoiceInfo(SARAH, "multi", "Sarah")]


def chain(
    primary: FakePrimary, tmp_path: Path, table: pronounce.Table | None = None
) -> tuple[FallbackSpeech, FakeMagpie, list[float], UsageCounter]:
    magpie, now = FakeMagpie(), [1000.0]
    usage = UsageCounter(tmp_path / "usage.json", lambda: "2026-11-29")
    speech = FallbackSpeech(primary, magpie, lambda: table or {}, usage.add, lambda: now[0])
    return speech, magpie, now, usage


class TestFallbackChain:
    def test_elevenlabs_speaks_first_and_magpie_is_not_asked(self, tmp_path: Path) -> None:
        speech, magpie, _, usage = chain(FakePrimary(), tmp_path)
        out = speech.speak("Hello there", tmp_path / "a.wav")
        assert out.read_bytes() == b"RIFF-eleven" and magpie.spoken == []
        assert speech.last_engine == "elevenlabs"
        assert usage.snapshot()["elevenlabs"]["today"] == len("Hello there")

    @pytest.mark.parametrize(
        "failure",
        [
            SpeechUnavailable("elevenlabs refused (401): bad key", lasting=True),
            SpeechUnavailable("elevenlabs refused (429): quota_exceeded", lasting=True),
            SpeechUnavailable("elevenlabs refused (429): too many requests"),
            MediaError("could not reach NVIDIA: timed out"),
            MediaError("elevenlabs refused (500): oops"),
        ],
    )
    def test_any_failure_falls_back_to_magpie_in_the_same_call(
        self, tmp_path: Path, failure: MediaError
    ) -> None:
        speech, magpie, _, usage = chain(FakePrimary(failure), tmp_path)
        out = speech.speak("Hello there", tmp_path / "a.wav")
        assert out.read_bytes() == b"RIFF-magpie" and magpie.spoken == [("Hello there", "")]
        assert speech.last_engine == "nvidia"
        assert usage.snapshot()["nvidia"]["total"] == len("Hello there")

    def test_a_refused_key_pauses_elevenlabs_for_thirty_minutes(self, tmp_path: Path) -> None:
        primary = FakePrimary(SpeechUnavailable("refused (401)", lasting=True))
        speech, magpie, now, _ = chain(primary, tmp_path)
        speech.speak("one", tmp_path / "a.wav")
        assert speech.paused() and speech.status()["primary_paused"] is True
        speech.speak("two", tmp_path / "b.wav")
        assert len(primary.spoken) == 1 and len(magpie.spoken) == 2  # not asked again
        now[0] += 31 * 60
        assert not speech.paused()
        speech.speak("three", tmp_path / "c.wav")
        assert len(primary.spoken) == 2 and speech.last_engine == "elevenlabs"

    def test_a_passing_error_does_not_pause_it(self, tmp_path: Path) -> None:
        primary = FakePrimary(MediaError("timed out"))
        speech, _, _, _ = chain(primary, tmp_path)
        speech.speak("one", tmp_path / "a.wav")
        assert not speech.paused()
        speech.speak("two", tmp_path / "b.wav")
        assert len(primary.spoken) == 2

    def test_a_missing_key_goes_straight_to_magpie(self, tmp_path: Path) -> None:
        primary = FakePrimary()
        primary.ready = False
        speech, magpie, _, _ = chain(primary, tmp_path)
        speech.speak("Hello", tmp_path / "a.wav")
        assert primary.spoken == [] and magpie.spoken
        assert speech.primary_voices() == []

    def test_a_magpie_voice_name_asks_the_fallback_directly(self, tmp_path: Path) -> None:
        primary = FakePrimary()
        speech, magpie, _, _ = chain(primary, tmp_path)
        speech.speak("Test", tmp_path / "a.wav", MAGPIE)
        assert primary.spoken == [] and magpie.spoken == [("Test", MAGPIE)]

    def test_an_elevenlabs_voice_id_is_passed_to_the_primary_only(self, tmp_path: Path) -> None:
        primary = FakePrimary(MediaError("down"))
        speech, magpie, _, _ = chain(primary, tmp_path)
        speech.speak("Test", tmp_path / "a.wav", SARAH)
        assert primary.spoken == [("Test", SARAH)] and magpie.spoken == [("Test", "")]

    def test_the_pronunciation_list_is_applied_before_either_engine(self, tmp_path: Path) -> None:
        table = pronounce.seeded()
        primary = FakePrimary(MediaError("down"))
        speech, magpie, _, _ = chain(primary, tmp_path, table)
        speech.speak("Welcome to GHUMR.", tmp_path / "a.wav")
        assert primary.spoken[0][0] == "Welcome to Ghoomar." == magpie.spoken[0][0]


class TestPronunciation:
    def test_english_and_hindi_sentences_take_their_own_spelling(self) -> None:
        table = pronounce.seeded()
        assert pronounce.apply("Shop at GHUMR today.", table) == "Shop at Ghoomar today."
        hindi = "GHUMR के साथ खरीदें।"
        assert pronounce.apply(hindi, table).startswith("घूमर ")
        mixed = "Shop at GHUMR. " + hindi
        said = pronounce.apply(mixed, table)
        assert said.startswith("Shop at Ghoomar. घूमर ")

    def test_replacement_is_whole_word_and_ignores_case(self) -> None:
        table = pronounce.seeded()
        assert pronounce.apply("ghumr and Railzy.", table) == "Ghoomar and Rail-zee."
        assert pronounce.apply("GHUMRS and xRailzy", table) == "GHUMRS and xRailzy"
        assert pronounce.apply("(GHUMR)", table) == "(Ghoomar)"

    def test_a_missing_hindi_spelling_falls_back_to_the_english_one(self) -> None:
        said = pronounce.apply("Railzy है।", pronounce.seeded())
        assert said == "Rail-zee है।"

    def test_replacements_may_contain_backslashes_and_nothing_breaks(self) -> None:
        assert pronounce.apply("x GHUMR", {"GHUMR": {"en": r"a\1b"}}) == r"x a\1b"

    def test_the_profile_checks_the_list(self) -> None:
        base = Profile("Magpie-Multilingual.HI-IN.Aria", "Magpie-Multilingual.EN-US.Aria")
        assert checked(base).pronounce["GHUMR"]["en"] == "Ghoomar"
        with pytest.raises(ProfileError):
            checked(Profile(base.hindi, base.english, pronounce={"X": {}}))  # type: ignore[arg-type]
        with pytest.raises(ProfileError, match="ElevenLabs"):
            checked(Profile(base.hindi, base.english, eleven_english="bad id!"))


class TestUsage:
    def test_characters_are_counted_per_engine_and_per_day(self, tmp_path: Path) -> None:
        day = ["2026-11-29"]
        usage = UsageCounter(tmp_path / "u.json", lambda: day[0])
        usage.add("elevenlabs", 100)
        usage.add("elevenlabs", 50)
        usage.add("nvidia", 10)
        day[0] = "2026-11-30"
        usage.add("elevenlabs", 5)
        seen: dict[str, Any] = usage.snapshot()
        assert seen["elevenlabs"] == {"today": 5, "total": 155, "calls": 3}
        assert seen["nvidia"]["today"] == 0 and seen["nvidia"]["total"] == 10
        assert UsageCounter(tmp_path / "u.json", lambda: day[0]).snapshot() == seen
        assert datetime.now(UTC).date().isoformat() == UsageCounter.day_of(datetime.now(UTC))


def test_the_default_voice_is_sarah() -> None:
    assert DEFAULT_VOICE == SARAH
