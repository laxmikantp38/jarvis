"""NVIDIA speech: language routing, chunking, the ASR fallback, the voice list. No network."""

from __future__ import annotations

import wave
from pathlib import Path

import pytest

from aos.adapters.media.nvidia_speech import (
    ENGLISH,
    HINDI,
    NvidiaSpeech,
    VoicePick,
    asr_language,
    chunks,
    language_of,
    pick_answer,
)
from aos.ports.media import MediaError

HINDI_TEXT = "नमस्ते, आज तीन मीटिंग हैं।"
PICK = VoicePick("Magpie-Multilingual.HI-IN.Aria", "Magpie-Multilingual.EN-US.Mia", 1.0)


class Backend:
    """Stands in for the Riva client: records calls, answers from a script."""

    def __init__(self) -> None:
        self.synthesized: list[tuple[str, str, str]] = []
        self.recognised: list[tuple[str, str]] = []
        self.timeouts: list[float | None] = []
        self.answers: dict[str, str | Exception] = {}
        self.confidence: dict[str, float | None] = {}
        self.listed = 0
        self.catalogue = [
            ("Magpie-Multilingual.EN-US.Mia", "en-US"),
            ("Magpie-Multilingual.EN-US.Mia.Calm", "en-US"),
            ("Magpie-Multilingual.HI-IN.Aria", "hi-IN"),
            ("Magpie-Multilingual.ZH-CN.Long", "zh-CN"),
        ]

    def synthesize(self, text: str, voice: str, language: str) -> bytes:
        self.synthesized.append((text, voice, language))
        return b"\x01\x00" * 100

    def recognize(
        self, model: str, wav: Path, language: str, timeout: float | None = None
    ) -> tuple[str, float | None]:
        self.recognised.append((model, language))
        self.timeouts.append(timeout)
        answer = self.answers.get(model if model == "whisper" else f"{model}:{language}") or (
            self.answers.get(model, "")
        )
        if isinstance(answer, Exception):
            raise answer
        return answer, self.confidence.get(f"{model}:{language}")

    def voices(self) -> list[tuple[str, str]]:
        self.listed += 1
        return self.catalogue

    def check(self, what: str) -> str:
        return "ok"


def speech(backend: Backend, tmp_path: Path, clock: float = 0.0) -> NvidiaSpeech:
    return NvidiaSpeech(
        backend, lambda: PICK, cache_file=tmp_path / "voices.json", clock=lambda: clock
    )


class TestLanguageRouting:
    def test_devanagari_goes_to_hindi_and_everything_else_to_english(self) -> None:
        assert language_of(HINDI_TEXT) == HINDI
        assert language_of("Good morning, three meetings today.") == ENGLISH
        assert language_of("Meeting at 3 pm " + HINDI_TEXT) == HINDI
        assert language_of("") == ENGLISH

    def test_speaking_uses_the_profile_voice_for_the_detected_language(
        self, tmp_path: Path
    ) -> None:
        backend = Backend()
        out = speech(backend, tmp_path).speak(HINDI_TEXT, tmp_path / "hi.wav")
        speech(backend, tmp_path).speak("Hello there.", tmp_path / "en.wav")
        assert backend.synthesized[0][1:] == (PICK.hindi, "hi-IN")
        assert backend.synthesized[1][1:] == (PICK.english, "en-US")
        with wave.open(str(out)) as made:
            assert (made.getnchannels(), made.getsampwidth(), made.getframerate()) == (1, 2, 22050)

    def test_a_named_voice_decides_the_language(self, tmp_path: Path) -> None:
        backend = Backend()
        speech(backend, tmp_path).speak("Hello", tmp_path / "x.wav", PICK.hindi)
        assert backend.synthesized[0][1:] == (PICK.hindi, "hi-IN")

    def test_nothing_to_say_is_a_plain_error(self, tmp_path: Path) -> None:
        with pytest.raises(MediaError, match="nothing to say"):
            speech(Backend(), tmp_path).speak("   ", tmp_path / "x.wav")

    def test_asr_language_hints(self) -> None:
        assert asr_language("hi-IN") == HINDI
        assert asr_language("en-IN") == ENGLISH
        assert asr_language("en") == ENGLISH
        assert asr_language("hinglish") == ""
        assert asr_language("") == ""
        assert asr_language("fr-FR") == ""


class TestChunking:
    def test_short_text_is_one_chunk(self) -> None:
        assert chunks("One short sentence.") == ["One short sentence."]

    def test_sentences_are_grouped_up_to_the_limit(self) -> None:
        text = "Alpha one. Beta two. Gamma three."
        assert chunks(text, limit=22) == ["Alpha one. Beta two.", "Gamma three."]

    def test_the_hindi_full_stop_ends_a_sentence(self) -> None:
        pieces = chunks("है। है। है।", limit=5)
        assert len(pieces) == 3

    def test_one_endless_sentence_is_split_at_words_and_nothing_exceeds_the_limit(self) -> None:
        text = " ".join(["word"] * 200)
        pieces = chunks(text, limit=50)
        assert len(pieces) > 1
        assert all(len(p) <= 50 for p in pieces)
        assert " ".join(pieces).split() == text.split()

    def test_a_word_longer_than_the_limit_is_cut(self) -> None:
        assert all(len(p) <= 10 for p in chunks("x" * 35, limit=10))

    def test_long_text_is_synthesised_chunk_by_chunk(self, tmp_path: Path) -> None:
        backend = Backend()
        speech(backend, tmp_path).speak("Sentence. " * 100, tmp_path / "long.wav")
        assert len(backend.synthesized) > 1
        assert all(len(call[0]) <= 280 for call in backend.synthesized)


class TestSpeechToText:
    def test_a_known_language_uses_parakeet_first(self, tmp_path: Path) -> None:
        backend = Backend()
        backend.answers["parakeet"] = "good morning"
        assert speech(backend, tmp_path).transcribe(tmp_path / "a.wav", "en-IN") == "good morning"
        assert backend.recognised == [("parakeet", "en-US")]

    @pytest.mark.parametrize("parakeet", ["", MediaError("service down")])
    def test_whisper_takes_over_when_parakeet_is_empty_or_fails(
        self, tmp_path: Path, parakeet: str | Exception
    ) -> None:
        backend = Backend()
        backend.answers.update({"parakeet": parakeet, "whisper": "namaste duniya"})
        heard = speech(backend, tmp_path).transcribe(tmp_path / "a.wav", "hi-IN")
        assert heard == "namaste duniya"
        assert [m for m, _ in backend.recognised] == ["parakeet", "whisper"]

    def test_whisper_gets_a_short_leash_in_auto_mode(self, tmp_path: Path) -> None:
        backend = Backend()
        backend.answers["whisper"] = "hello"
        speech(backend, tmp_path).transcribe(tmp_path / "a.wav", "")
        assert backend.timeouts == [6.0]

    def test_unknown_or_hinglish_input_goes_to_whisper_first(self, tmp_path: Path) -> None:
        backend = Backend()
        backend.answers["whisper"] = "kal ka meeting reschedule karo"
        assert speech(backend, tmp_path).transcribe(tmp_path / "a.wav", "") == (
            "kal ka meeting reschedule karo"
        )
        assert backend.recognised == [("whisper", "")]

    def test_silence_is_an_empty_answer_not_an_error(self, tmp_path: Path) -> None:
        assert speech(Backend(), tmp_path).transcribe(tmp_path / "a.wav", "en-US") == ""

    def test_when_every_model_fails_the_error_says_why_for_each(self, tmp_path: Path) -> None:
        backend = Backend()
        backend.answers.update({"parakeet": MediaError("p down"), "whisper": MediaError("w down")})
        with pytest.raises(MediaError, match=r"parakeet: p down.*whisper: w down"):
            speech(backend, tmp_path).transcribe(tmp_path / "a.wav", "en-US")


class TestVoiceList:
    def test_only_hindi_and_english_voices_are_listed_with_readable_labels(
        self, tmp_path: Path
    ) -> None:
        found = speech(Backend(), tmp_path).voices()
        assert [(v.language, v.label) for v in found] == [
            ("en-US", "Mia"),
            ("en-US", "Mia (Calm)"),
            ("hi-IN", "Aria"),
        ]

    def test_the_list_is_cached_in_memory_and_on_disk(self, tmp_path: Path) -> None:
        backend = Backend()
        first = speech(backend, tmp_path)
        first.voices()
        first.voices()
        assert backend.listed == 1
        assert speech(backend, tmp_path, clock=3600).voices()  # a new process, an hour on
        assert backend.listed == 1

    def test_a_stale_list_is_kept_when_the_server_will_not_answer(self, tmp_path: Path) -> None:
        backend = Backend()
        speech(backend, tmp_path).voices()

        def down() -> list[tuple[str, str]]:
            raise MediaError("offline")

        backend.voices = down  # type: ignore[method-assign]
        later = speech(backend, tmp_path, clock=3 * 24 * 3600)
        assert len(later.voices()) == 3

    def test_no_list_and_no_server_is_a_plain_error(self, tmp_path: Path) -> None:
        backend = Backend()

        def down() -> list[tuple[str, str]]:
            raise MediaError("offline")

        backend.voices = down  # type: ignore[method-assign]
        with pytest.raises(MediaError, match="offline"):
            speech(backend, tmp_path).voices()


class TestPerChunkRouting:
    def test_romanised_hindi_goes_to_the_hindi_voice(self) -> None:
        assert language_of("Aap kya kar rahe hain aaj") == HINDI
        assert language_of("kal ka meeting nahi hai") == HINDI
        assert language_of("The hai of the matter") == ENGLISH  # one word is not enough

    def test_a_mixed_message_switches_voice_per_sentence(self, tmp_path: Path) -> None:
        backend = Backend()
        text = "Good morning, you have a meeting. Aap kya kar rahe hain aaj? Thank you."
        speech(backend, tmp_path).speak(text, tmp_path / "m.wav")
        languages = [call[2] for call in backend.synthesized]
        assert languages == ["en-US", "hi-IN", "en-US"]


class TestWhisperOutage:
    def down(self, backend: Backend) -> None:
        backend.answers["whisper"] = MediaError("DEADLINE_EXCEEDED: failed to establish link")

    def test_a_whisper_failure_falls_back_to_parakeet_in_both_languages(
        self, tmp_path: Path
    ) -> None:
        backend = Backend()
        self.down(backend)
        backend.answers.update({"parakeet:hi-IN": "namaste", "parakeet:en-US": "nom a stay"})
        backend.confidence.update({"parakeet:hi-IN": 0.9, "parakeet:en-US": 0.4})
        assert speech(backend, tmp_path).transcribe(tmp_path / "a.wav", "") == "namaste"
        assert {c for m, c in backend.recognised if m == "parakeet"} == {"hi-IN", "en-US"}

    def test_the_breaker_skips_whisper_for_ten_minutes_then_tries_again(
        self, tmp_path: Path
    ) -> None:
        backend, now = Backend(), [1000.0]
        self.down(backend)
        backend.answers.update({"parakeet:en-US": "hello there"})
        backend.confidence.update({"parakeet:en-US": 0.95, "parakeet:hi-IN": 0.2})
        heard = NvidiaSpeech(backend, lambda: PICK, clock=lambda: now[0])
        heard.transcribe(tmp_path / "a.wav", "")
        assert heard.whisper_down()
        tries = sum(1 for m, _ in backend.recognised if m == "whisper")
        heard.transcribe(tmp_path / "a.wav", "")
        assert sum(1 for m, _ in backend.recognised if m == "whisper") == tries  # skipped
        now[0] += 601
        assert not heard.whisper_down()
        heard.transcribe(tmp_path / "a.wav", "")
        assert sum(1 for m, _ in backend.recognised if m == "whisper") == tries + 1

    def test_both_parakeet_readings_failing_is_a_plain_error(self, tmp_path: Path) -> None:
        backend = Backend()
        self.down(backend)
        backend.answers["parakeet"] = MediaError("down")
        with pytest.raises(MediaError, match=r"whisper.*parakeet"):
            speech(backend, tmp_path).transcribe(tmp_path / "a.wav", "")


class TestPickAnswer:
    def test_higher_confidence_wins(self) -> None:
        assert pick_answer({"hi-IN": ("a", 0.3), "en-US": ("b", 0.8)}) == "b"

    def test_without_confidence_devanagari_from_the_hindi_reading_wins(self) -> None:
        assert pick_answer({"hi-IN": (HINDI_TEXT, None), "en-US": ("a b c d", None)}) == HINDI_TEXT

    def test_without_confidence_or_devanagari_more_words_win(self) -> None:
        assert pick_answer({"hi-IN": ("one", None), "en-US": ("two words here", None)}) == (
            "two words here"
        )

    def test_one_empty_reading_loses_and_nothing_heard_is_empty(self) -> None:
        assert pick_answer({"hi-IN": ("", 0.9), "en-US": ("yes", 0.1)}) == "yes"
        assert pick_answer({"hi-IN": ("", None), "en-US": (" ", None)}) == ""
