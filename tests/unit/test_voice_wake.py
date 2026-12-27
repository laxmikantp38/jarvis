"""The voice app's wake gate: loudness, speech segments and wake parsing (pure, no audio)."""

from __future__ import annotations

import json
import math
import urllib.request
from array import array

import pytest

from aos.domain.team.members import roster
from aos.voice_app import transcribe
from aos.voice_app.standby import MAX_MINUTES, minutes_of, resumes
from aos.voice_app.transcribe import whisper_language
from aos.voice_app.wake import (
    BLOCK_SAMPLES,
    CHIEF,
    MAX_SEGMENT_S,
    SAMPLE_RATE,
    Person,
    Segmenter,
    aliases_for,
    direct_wakes,
    parse_wake,
    rms,
    seconds_of,
)
from aos.voice_app.wiring import wake_prompt

NAME = "Marvis"  # a stand-in; the real name is configuration
PEOPLE = [Person(m.key, m.name, m.title) for m in roster(NAME)]


def tone(seconds: float, amplitude: int) -> bytes:
    count = int(SAMPLE_RATE * seconds)
    wave = (int(amplitude * math.sin(2 * math.pi * 220 * i / SAMPLE_RATE)) for i in range(count))
    return array("h", wave).tobytes()


def segments_of(audio: bytes, chunk: int = BLOCK_SAMPLES) -> list[float]:
    segmenter = Segmenter(threshold=500)
    found = []
    step = chunk * 2
    for i in range(0, len(audio), step):
        done = segmenter.feed(audio[i : i + step])
        if done:
            found.append(seconds_of(done))
    return found


def test_rms_of_silence_and_a_tone() -> None:
    assert rms(b"") == 0.0
    assert rms(bytes(2048)) == 0.0
    assert 6000 < rms(tone(0.1, 9000)) < 7000  # a sine's RMS is amplitude / sqrt(2)


def test_one_utterance_makes_one_segment() -> None:
    audio = tone(1.0, 40) + tone(1.2, 8000) + tone(1.0, 40)
    found = segments_of(audio)
    assert len(found) == 1
    assert 1.2 <= found[0] <= 2.2  # the speech plus pre-roll and a short tail


def test_any_chunk_size_gives_the_same_segment() -> None:
    audio = tone(1.0, 40) + tone(1.0, 8000) + tone(1.0, 40)
    assert len(segments_of(audio, 480)) == len(segments_of(audio, 1024)) == 1


def test_a_click_is_not_a_segment() -> None:
    audio = tone(1.0, 40) + tone(0.1, 8000) + tone(1.0, 40)
    assert segments_of(audio) == []


def test_room_noise_is_never_a_segment() -> None:
    assert segments_of(tone(5.0, 300)) == []


def test_a_long_utterance_is_cut_at_the_limit_and_the_rest_skipped() -> None:
    audio = tone(0.5, 40) + tone(9.0, 8000) + tone(1.0, 40)
    found = segments_of(audio)
    assert len(found) == 1
    assert MAX_SEGMENT_S <= found[0] < MAX_SEGMENT_S + 0.2


def test_two_utterances_make_two_segments() -> None:
    audio = tone(0.5, 40) + tone(1.0, 8000) + tone(1.0, 40) + tone(0.8, 8000) + tone(1.0, 40)
    assert len(segments_of(audio)) == 2


def test_the_name_alone_goes_to_the_ceo() -> None:
    wake = parse_wake(f"{NAME}.", NAME, PEOPLE)
    assert wake is not None
    assert (wake.member, wake.command) == (CHIEF, "")


def test_the_name_and_a_question_goes_to_the_ceo() -> None:
    wake = parse_wake(f"{NAME}, what's on today?", NAME, PEOPLE)
    assert wake is not None
    assert (wake.member, wake.command) == (CHIEF, "what's on today?")


def test_team_and_a_member_picks_that_member() -> None:
    wake = parse_wake(f"{NAME} team Zoya, make a reel for the ruby jhumki", NAME, PEOPLE)
    assert wake is not None
    assert (wake.member, wake.command) == ("producer", "make a reel for the ruby jhumki")


def test_a_surname_is_not_part_of_the_command() -> None:
    wake = parse_wake(f"{NAME} team Zoya Mirza what are you working on", NAME, PEOPLE)
    assert wake is not None
    assert (wake.member, wake.command) == ("producer", "what are you working on")


def test_a_title_word_names_a_member() -> None:
    wake = parse_wake(f"{NAME} team QA check the bazaar checkout", NAME, PEOPLE)
    assert wake is not None
    assert wake.member == "qa"


def test_mishearings_and_fillers_still_wake() -> None:
    assert "marves" in aliases_for(NAME)
    for heard in ("hey marves", "Mar vis, hello", "okay Marvis", "marviss"):
        assert parse_wake(heard, NAME, PEOPLE) is not None, heard


def test_hindi_team_word_and_extra_aliases() -> None:
    wake = parse_wake(f"{NAME} टीम Zoya kuch karo", NAME, PEOPLE)
    assert wake is not None
    assert wake.member == "producer"
    extra = ("मार्विस",)
    assert parse_wake(f"{extra[0]} hello", NAME, PEOPLE, extra) is not None


def test_an_unknown_member_names_nobody() -> None:
    wake = parse_wake(f"{NAME} team Rahul do this", NAME, PEOPLE)
    assert wake is not None
    assert wake.member is None


def test_room_talk_without_the_name_opens_nothing() -> None:
    for heard in ("hello there", "what is the time", "marketing team meeting", ""):
        assert parse_wake(heard, NAME, PEOPLE) is None, heard


# --- direct wake names ------------------------------------------------------------------

MONA = Person("assistant", "Mona Sharma", "Personal Assistant")
BEFORE_MONA = [p for p in PEOPLE if p.key != "assistant"]
WITH_MONA = [*BEFORE_MONA, MONA]


def test_a_direct_wake_name_talks_straight_to_its_member() -> None:
    direct = {"mona": "assistant"}
    wake = parse_wake("Mona, what's on my calendar?", NAME, WITH_MONA, direct=direct)
    assert wake is not None
    assert wake.member == "assistant"
    assert wake.command == "what's on my calendar?"
    alone = parse_wake("hey Mona", NAME, WITH_MONA, direct=direct)
    assert alone is not None and alone.member == "assistant" and alone.command == ""


def test_a_direct_wake_name_tolerates_mishearings() -> None:
    direct = {"mona": "assistant"}
    for heard in ("Moana, call the bank", "Muna call the bank", "Monaa, call the bank"):
        wake = parse_wake(heard, NAME, WITH_MONA, direct=direct)
        assert wake is not None, heard
        assert wake.member == "assistant"
        assert wake.command.lower().startswith("call the bank")


def test_the_assistant_name_still_goes_to_the_ceo_beside_direct_names() -> None:
    direct = {"mona": "assistant"}
    wake = parse_wake(f"{NAME}, what's on today?", NAME, WITH_MONA, direct=direct)
    assert wake is not None and wake.member == CHIEF
    team = parse_wake(f"{NAME} team Zoya, status", NAME, WITH_MONA, direct=direct)
    assert team is not None and team.member == "producer"
    assert parse_wake("we talked about the moon", NAME, WITH_MONA, direct=direct) is None


def test_a_wake_name_for_a_member_not_on_the_team_yet_is_ignored() -> None:
    usable, ignored = direct_wakes({"mona": "assistant", "zed": "producer"}, BEFORE_MONA, NAME)
    assert usable == {"zed": "producer"}
    assert len(ignored) == 1 and "assistant" in ignored[0]
    assert parse_wake("Mona, hello", NAME, BEFORE_MONA, direct=usable) is None
    usable, _ = direct_wakes({"mona": "assistant"}, WITH_MONA, NAME)
    assert usable == {"mona": "assistant"}


def test_a_wake_name_equal_to_the_assistant_name_is_ignored() -> None:
    usable, ignored = direct_wakes({NAME.lower(): "producer", "": "qa"}, PEOPLE, NAME)
    assert usable == {}
    assert len(ignored) == 2


class _Answer:
    def __init__(self, body: dict[str, str]) -> None:
        self.body = json.dumps(body).encode()

    def __enter__(self) -> _Answer:
        return self

    def __exit__(self, *_exc: object) -> None:
        return None

    def read(self) -> bytes:
        return self.body


def test_whisper_gets_the_vocabulary_and_language_and_other_languages_are_no_wake(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent: list[bytes] = []
    answers = [
        {"text": "¿Qué haces?", "language": "spanish"},
        {"text": "Hey Mona, kya haal hai", "language": "english"},
    ]

    def urlopen(request: urllib.request.Request, timeout: float) -> _Answer:
        sent.append(request.data)  # type: ignore[arg-type]
        return _Answer(answers.pop(0))

    monkeypatch.setattr(transcribe.urllib.request, "urlopen", urlopen)
    prompt = wake_prompt(NAME, PEOPLE, {"mona": "assistant"})
    for word in (f"Hey {NAME}", "Mona", "Kiara", "Ananya", "Meera", "Zoya", "GHUMR", "Bazaar"):
        assert word in prompt
    assert "Haan" in prompt
    groq = transcribe.GroqTranscriber("k", prompt=prompt, language=whisper_language("auto"))
    assert groq.transcribe(tone(0.5, 8000)) == ""
    assert groq.transcribe(tone(0.5, 8000)) == "Hey Mona, kya haal hai"
    body = sent[0].decode("latin-1")
    assert 'name="language"\r\n\r\nen\r\n' in body
    assert f'name="prompt"\r\n\r\n{prompt}\r\n' in body
    assert whisper_language("hi") == "hi"
    assert whisper_language("en") == "en"


def test_a_hissing_mic_is_not_speech_and_a_soft_ending_is_kept() -> None:
    hiss = 1550  # a sine of this amplitude has an RMS of about 1100, like the owner's mic
    word = tone(0.2, 5000) + tone(0.3, 2700)  # a loud syllable, then a soft one ("-na", "-vis")
    found = segments_of(tone(3.0, hiss) + word + tone(1.5, hiss))
    assert len(found) == 1  # no six-second "utterance" of hiss after the start
    assert found[0] >= 0.5 + 0.3  # the whole word, the soft part included, plus some tail


def test_a_name_written_in_devanagari_still_wakes() -> None:
    assert parse_wake("मार्विस, सुनो", NAME, PEOPLE) is not None
    direct = {"mona": "assistant"}
    wake = parse_wake("मोना", NAME, WITH_MONA, direct=direct)
    assert wake is not None and wake.member == "assistant"


def test_a_busy_transcriber_is_tried_once_more(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[int] = []

    def urlopen(request: urllib.request.Request, timeout: float) -> _Answer:
        calls.append(1)
        if len(calls) == 1:
            raise transcribe.urllib.error.HTTPError(request.full_url, 429, "busy", {}, None)  # type: ignore[arg-type]
        return _Answer({"text": "Hey Mona", "language": "english"})

    monkeypatch.setattr(transcribe.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(transcribe.time, "sleep", lambda _s: None)
    assert transcribe.GroqTranscriber("k").transcribe(tone(0.5, 8000)) == "Hey Mona"
    assert len(calls) == 2


@pytest.mark.parametrize(
    "heard",
    [
        f"{NAME}, I'm back",
        f"Hey {NAME}, the call is over",
        f"okay {NAME} meeting over, you can talk now",
        f"{NAME} wapas aa gaya",
        f"{NAME}, call khatam ho gaya",
        f"{NAME} ab bolo",
        "मार्विस, कॉल ख़त्म हो गया",
        "मार्विस मैं वापस आ गया",
        "मार्विस आई एम बैक",
    ],
)
def test_the_name_with_a_resume_phrase_ends_do_not_disturb(heard: str) -> None:
    assert resumes(heard, NAME)


@pytest.mark.parametrize(
    "heard",
    [
        NAME,
        f"{NAME} team Zoya",
        "I'm back",
        "the call is over, thanks everyone",
        f"{NAME} what's up",
    ],
)
def test_the_name_alone_or_a_phrase_alone_does_not(heard: str) -> None:
    assert not resumes(heard, NAME)


def test_stand_by_minutes_are_a_positive_number_or_none() -> None:
    assert minutes_of(30) == 30.0
    assert minutes_of("45") == 45.0
    assert minutes_of(None) is None
    assert minutes_of("call ends") is None
    assert minutes_of(0) is None
    assert minutes_of(10_000) == MAX_MINUTES


def test_the_old_title_ceo_still_reaches_the_chief_of_staff() -> None:
    wake = parse_wake(f"{NAME} team ceo what is pending", NAME, PEOPLE)
    assert wake is not None
    assert (wake.member, wake.command) == (CHIEF, "what is pending")
