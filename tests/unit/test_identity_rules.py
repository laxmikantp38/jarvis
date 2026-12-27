"""The rules of the identity engine: no guessing, evidence kept apart, and no power at all."""

from __future__ import annotations

import ast
import dataclasses
from pathlib import Path
from typing import Any

import pytest

from aos.app.identity.diarise import group, turns_in
from aos.app.identity.speech import find_speech, problem_with
from aos.domain.identity.decision import (
    VOICE_RULE,
    Evidence,
    Identity,
    Status,
    combine,
    judge,
    mentioned_in,
)
from aos.domain.identity.people import FACE, VOICE, IdentityRefused, Role
from aos.ports.identity import ModelMissing
from tests.unit.identity_support import (
    ASHA,
    RAVI,
    STRANGER,
    engine_in,
    person,
    silence,
    speech,
)

SOURCE = Path(__file__).resolve().parents[2] / "src" / "aos"
PEOPLE = [person(), person("Ravi", RAVI, Role.TEAM)]


def heard(vector: tuple[float, ...]) -> Evidence:
    return judge(VOICE, vector, "fake-voice", PEOPLE, VOICE_RULE)


# ---------------------------------------------------------------- rule 2: never a guess


def test_a_clear_match_is_named_with_a_confidence_word() -> None:
    found = heard((0.98, 0.1, 0.1))
    assert (found.status, found.name, found.role) == (Status.RECOGNISED, "Asha", "owner")
    assert found.confidence == "high"
    assert heard((0.65, 0.1, 0.75)).confidence == "medium"


@pytest.mark.parametrize(
    ("vector", "status"),
    [
        (STRANGER, Status.UNKNOWN),
        ((0.44, 0.0, 0.898), Status.UNKNOWN),
        ((0.55, 0.0, 0.835), Status.UNCERTAIN),  # near, but below the threshold
        ((0.72, 0.69, 0.0), Status.UNCERTAIN),  # above it, but as close to a second person
        ((0.0, 0.0, 0.0), Status.UNKNOWN),
        ((float("nan"), 0.0, 0.0), Status.UNKNOWN),
        ((1.0, 0.0), Status.UNKNOWN),
    ],
)
def test_anything_less_names_nobody(vector: tuple[float, ...], status: Status) -> None:
    found = heard(vector)
    assert found.status is status
    assert (found.name, found.profile_id, found.role, found.confidence) == ("", "", "", "")


def test_another_models_template_is_never_compared() -> None:
    assert judge(VOICE, ASHA, "newer-model", PEOPLE, VOICE_RULE).status is Status.UNKNOWN


def test_too_little_speech_is_said_and_the_model_is_not_even_loaded(tmp_path: Path) -> None:
    engine = engine_in(tmp_path)
    for pcm in (b"", silence(6), speech(1.2) + silence(4), b"\x00\x30" * 16_000 * 5):
        assert engine.identify(pcm).status is Status.NOT_ENOUGH
    assert engine.voice.calls == 0  # type: ignore[attr-defined]
    assert engine.identify(speech(4)).status is Status.UNKNOWN  # nobody has enrolled


def test_a_missing_model_is_not_available_never_unknown_or_downloaded(tmp_path: Path) -> None:
    engine = engine_in(tmp_path)

    def missing() -> None:
        raise ModelMissing("not installed")

    engine.voice.before = missing  # type: ignore[attr-defined]
    assert engine.identify(speech(4)).status is Status.UNAVAILABLE
    assert engine.voice.installs == 0  # type: ignore[attr-defined]


# ---------------------------------------------------------------- rule 3: voice against face


def test_voice_and_face_that_disagree_are_uncertain_with_both_kept(tmp_path: Path) -> None:
    engine = engine_in(tmp_path)
    engine.store.change(
        lambda p: p.put(person(face=ASHA)).put(person("Ravi", RAVI, Role.TEAM, face=RAVI))
    )
    agreed = engine.identify(speech(4), frame=[ASHA])
    assert (agreed.status, agreed.name) == (Status.RECOGNISED, "Asha")

    split = engine.identify(speech(4), frame=[RAVI])
    assert (split.status, split.name, split.role) == (Status.UNCERTAIN, "", "")
    assert [(e.kind, e.status, e.name) for e in split.evidence] == [
        (VOICE, Status.RECOGNISED, "Asha"),
        (FACE, Status.RECOGNISED, "Ravi"),
    ]
    for frame in ([STRANGER], [ASHA, RAVI]):  # somebody else in view, or two people
        assert engine.identify(speech(4), frame=frame).status is Status.UNCERTAIN
    assert engine.identify(speech(4), frame=[]).name == "Asha"  # nobody in view says nothing


def test_a_face_alone_never_names_the_speaker(tmp_path: Path) -> None:
    engine = engine_in(tmp_path)
    engine.store.change(lambda p: p.put(person(face=ASHA)))
    quiet = engine.identify(silence(4), frame=[ASHA])
    assert (quiet.status, quiet.name) == (Status.NOT_ENOUGH, "")
    alone = combine([Evidence(FACE, Status.RECOGNISED, "asha", "Asha", "owner", "high", 0.9)])
    assert (alone.status, alone.name) == (Status.UNCERTAIN, "")
    assert combine([]).status is Status.UNAVAILABLE


# ---------------------------------------------------------------- rule 4: who it is about


def test_the_person_talked_about_is_not_the_speaker(tmp_path: Path) -> None:
    engine = engine_in(tmp_path)
    engine.store.change(lambda p: p.put(person()).put(person("Sarthak", RAVI, Role.FAMILY)))
    who = engine.identify(speech(4), text="Call Sarthak", names=["Meera Shah"])
    assert (who.name, who.role, who.mentioned) == ("Asha", "owner", ("Sarthak",))

    engine.voice.vector = STRANGER  # type: ignore[attr-defined]
    words = "I am Asha, tell Meera to call Sarthak"
    who = engine.identify(speech(4), text=words, names=["Meera Shah"])
    assert (who.status, who.name) == (Status.UNKNOWN, "")
    assert who.mentioned == ("Asha", "Meera Shah", "Sarthak")


def test_names_are_matched_as_whole_words() -> None:
    assert mentioned_in("the ravine is deep", ["Ravi"]) == ()
    assert mentioned_in("RAVI ko bolo", ["Ravi", "Ravi", ""]) == ("Ravi",)
    assert mentioned_in("a (b) c", ["(b"]) == ("(b",)


# ---------------------------------------------------------------- rule 5: it authorises nothing


def test_a_result_authorises_nothing_and_cannot_be_made_to() -> None:
    who = Identity(Status.RECOGNISED, name="Asha", role="owner", confidence="high")
    assert who.authorises is False
    with pytest.raises(TypeError):
        Identity(Status.RECOGNISED, authorises=True)  # type: ignore[call-arg]
    with pytest.raises((AttributeError, TypeError, dataclasses.FrozenInstanceError)):
        who.authorises = True  # type: ignore[misc, assignment]


def _imports(path: Path) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            found |= {node.module} | {f"{node.module}.{alias.name}" for alias in node.names}
    return found


def _reads_identity(path: Path) -> bool:
    return any(n.startswith("aos.") and "identity" in n for n in _imports(path))


def test_no_approval_permission_or_power_code_reads_an_identity() -> None:
    """Only the voice, its wiring and the settings page may import it."""
    for folder in ("app/execution", "domain/execution", "adapters/execution", "app/system"):
        files = list((SOURCE / folder).rglob("*.py"))
        assert files
        assert [p for p in files if _reads_identity(p)] == []
    assert not _reads_identity(SOURCE / "entrypoints/api/approvals_api.py")

    may = {
        "adapters/system/settings.py",  # its [identity] block only
        "entrypoints/api/app.py",
        "entrypoints/api/identity_api.py",
        "entrypoints/service/identity_wiring.py",
        "entrypoints/service/team_wiring.py",  # who is speaking, as words in the team's facts
        "entrypoints/service/voice_wiring.py",
        "entrypoints/service/voice_process.py",  # the same, for the voice in its own process
        "entrypoints/talk/__main__.py",
        "ports/identity.py",
    }
    readers = {
        path.relative_to(SOURCE).as_posix()
        for path in SOURCE.rglob("*.py")
        if path.parent.name not in {"identity", "voice_app"} and _reads_identity(path)
    }
    assert readers <= may


def test_the_engine_cannot_reach_execution_memory_or_messages() -> None:
    files = [
        *(SOURCE / "domain/identity").glob("*.py"),
        *(SOURCE / "app/identity").glob("*.py"),
        *(SOURCE / "adapters/identity").glob("*.py"),
        SOURCE / "ports/identity.py",
    ]
    assert len(files) > 10
    allowed = ("aos.domain.identity", "aos.app.identity", "aos.ports.identity",
               "aos.adapters.identity", "aos.common", "aos.voice_app.kws_model")  # fmt: skip
    for path in files:
        ours = {name for name in _imports(path) if name.startswith("aos.")}
        assert all(name.startswith(allowed) for name in ours), (path, ours)


# ---------------------------------------------------------------- rule 6: nothing leaks


def test_printing_a_profile_shows_no_template(tmp_path: Path) -> None:
    engine = engine_in(tmp_path)
    unusual = (0.123456789, 0.987654321, 0.5)
    engine.store.change(lambda p: p.put(person("Asha", unusual)))
    shown = f"{engine.people()!r} {engine.people().profiles[0].voice!r} {engine!r}"
    assert "0.1234" not in shown and "0.9876" not in shown


def test_checks_write_no_file_and_log_no_sound(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("DEBUG")
    engine = engine_in(tmp_path)
    engine.store.change(lambda p: p.put(person()))
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    engine.identify(speech(4), frame=[ASHA])
    engine.who_spoke(speech(6))
    assert {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()} == before
    assert "Asha" not in caplog.text and "\\x" not in caplog.text


# ---------------------------------------------------------------- rule 7: deletion, withdrawal


def test_someone_deleted_during_a_check_is_not_named(tmp_path: Path) -> None:
    engine = engine_in(tmp_path)
    engine.store.change(lambda p: p.put(person()))
    engine.voice.before = lambda: engine.delete("asha")  # type: ignore[attr-defined]
    assert engine.identify(speech(4)).status is Status.UNKNOWN


def test_withdrawing_one_consent_keeps_the_other_and_the_last_one_deletes(tmp_path: Path) -> None:
    engine = engine_in(tmp_path)
    engine.store.change(lambda p: p.put(person(face=ASHA)))
    with pytest.raises(IdentityRefused):
        engine.withdraw("asha", "smell")
    engine.withdraw("asha", VOICE)
    (left,) = engine.people().profiles
    assert left.voice is None and left.face is not None
    assert (left.consent.voice, left.consent.face) == (False, True)
    assert engine.identify(speech(4)).status is Status.UNKNOWN
    with pytest.raises(IdentityRefused, match="no voice consent"):
        engine.withdraw("asha", VOICE)
    engine.withdraw("asha", FACE)
    gone = engine.people()
    assert gone.profiles == () and [d.what for d in gone.deletions] == ["voice", "profile"]
    assert "asha" not in repr(gone).lower()


# ---------------------------------------------------------------- speech and turns


def test_what_counts_as_speech() -> None:
    found = find_speech(silence(1) + speech(3) + silence(1.5))
    assert 2.5 < found.seconds < 3.3 and 1.3 < found.trailing_s < 1.7
    hum = (b"\x00\x08" * 40 + b"\x00\xf8" * 40) * 1000
    assert find_speech(hum).seconds == 0
    assert problem_with(found) == ""
    assert "Too little" in problem_with(find_speech(speech(1)))
    assert "Too quiet" in problem_with(find_speech(speech(4, loud=900)))
    assert "Too loud" in problem_with(find_speech(speech(4, loud=90_000)))


def test_who_spoke_when() -> None:
    script: list[tuple[float, ...]] = [ASHA, ASHA, RAVI, ASHA]

    def embed(_pcm: bytes) -> tuple[float, ...]:
        return script.pop(0)

    talk = speech(3.6) + silence(1) + speech(1.8) + silence(1) + speech(1.8)
    turns = turns_in(talk, embed)
    assert [t.speaker for t in turns] == [1, 2, 1]
    assert group([]) == [] and turns_in(silence(3), embed) == []


def test_turns_carry_a_name_only_when_recognised(tmp_path: Path) -> None:
    engine: Any = engine_in(tmp_path)
    engine.store.change(lambda p: p.put(person()))
    talk = speech(3.6) + silence(1) + speech(3.6)
    engine.voice.script = [ASHA, ASHA, STRANGER, STRANGER, ASHA, STRANGER]
    spoken = engine.who_spoke(talk)
    assert [(s.speaker, s.who.name) for s in spoken] == [(1, "Asha"), (2, "")]
