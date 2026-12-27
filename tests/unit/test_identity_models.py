"""The recognition models: checked before use, and the real ones on generated voices and faces.

The voices are this computer's speech synthesisers and the faces are the team's drawn
portraits. They prove that the parts work together. They do not prove accuracy on real people.
Real models are used only where they are installed, or in the folder named by
AOS_TEST_IDENTITY_MODELS.
"""

from __future__ import annotations

import hashlib
import os
import statistics
import subprocess
import sys
import wave
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from aos.adapters.identity import models
from aos.adapters.identity.face import OpenCvCamera, OpenCvFace
from aos.adapters.identity.models import FACE_FINDER, FACE_MATCHER, VOICE_MODEL, install
from aos.adapters.identity.voice import SherpaVoice
from aos.app.identity.diarise import turns_in
from aos.app.identity.enrolment import MIN_PHRASES, PHRASES, Enrolment, template_of
from aos.app.identity.speech import BYTES_PER_S
from aos.domain.identity.decision import VOICE_RULE, Status, cosine
from aos.ports.identity import ModelMissing
from tests.unit.identity_support import FakeMicrophone, consent, engine_in

FOLDER = Path(os.environ.get("AOS_TEST_IDENTITY_MODELS") or models.models_folder())
PORTRAITS = Path(__file__).resolve().parents[2] / "frontend/public/assets/studio/design"
needs_voice = pytest.mark.skipif(
    not (FOLDER / VOICE_MODEL.file).is_file() or sys.platform != "win32",
    reason="needs the voice model and the Windows voices",
)
needs_face = pytest.mark.skipif(
    not all((FOLDER / m.file).is_file() for m in (FACE_FINDER, FACE_MATCHER)),
    reason="the face models are not installed",
)

# ---------------------------------------------------------------- the download


def writes(content: bytes) -> Callable[[str, Path], None]:
    return lambda _url, target: target.write_bytes(content) and None


def test_a_download_that_is_not_the_pinned_file_is_not_installed(tmp_path: Path) -> None:
    with pytest.raises(ModelMissing, match="failed its check"):
        install(VOICE_MODEL, tmp_path, writes(b"something else"))
    assert list(tmp_path.iterdir()) == []


def test_offline_is_said_plainly(tmp_path: Path) -> None:
    def offline(_url: str, _target: Path) -> None:
        raise OSError("no network")

    voice = SherpaVoice(tmp_path, offline)
    with pytest.raises(ModelMissing, match="Check the connection"):
        voice.install()
    with pytest.raises(ModelMissing, match="not installed"):
        voice.embed(bytes(64_000))
    assert not voice.installed()


def test_a_file_changed_after_the_install_is_not_loaded(tmp_path: Path) -> None:
    good = replace(VOICE_MODEL, sha256=hashlib.sha256(b"ok").hexdigest())
    install(good, tmp_path, writes(b"ok"))
    assert models.checked(good, tmp_path).is_file()
    install(good, tmp_path, pytest.fail)  # already there: no second download
    (tmp_path / VOICE_MODEL.file).write_bytes(b"swapped")
    with pytest.raises(ModelMissing, match="not the expected file"):
        SherpaVoice(tmp_path).embed(bytes(64_000))


def test_the_pins_are_fixed_and_the_licences_recorded() -> None:
    for model in (VOICE_MODEL, FACE_FINDER, FACE_MATCHER):
        assert model.url.startswith("https://") and len(model.sha256) == 64
        assert model.licence in {"Apache-2.0", "MIT"} and model.card.startswith("https://")


# ---------------------------------------------------------------- the camera


class FakeCapture:
    def __init__(self, works: bool, seen: list[bool], camera: list[OpenCvCamera]) -> None:
        self.works, self.seen, self.camera, self.released = works, seen, camera, False

    def isOpened(self) -> bool:
        return self.works

    def read(self) -> tuple[bool, str]:
        self.seen.append(self.camera[0].on)
        return True, "image"

    def release(self) -> None:
        self.released = True


def test_a_camera_that_is_off_is_never_touched() -> None:
    camera = OpenCvCamera(False, opener=pytest.fail)
    assert camera.available() is False and camera.frame() is None


def test_the_camera_shows_when_it_is_on_and_is_closed_again() -> None:
    seen: list[bool] = []
    itself: list[OpenCvCamera] = []
    capture = FakeCapture(True, seen, itself)
    itself.append(OpenCvCamera(True, opener=lambda _index: capture))
    assert itself[0].frame() == "image"
    assert seen and all(seen) and itself[0].on is False and capture.released
    gone = OpenCvCamera(True, opener=lambda _index: FakeCapture(False, [], []))
    assert gone.available() is False and gone.on is False


# ---------------------------------------------------------------- the real voice model


def generated_voices(folder: Path) -> dict[str, list[bytes]]:
    """Each installed Windows voice reading the enrolment phrases, 16 kHz mono."""
    script = (
        "$c=New-Object -ComObject SAPI.SpObjectTokenCategory;"
        "$c.SetId('HKEY_LOCAL_MACHINE\\SOFTWARE\\Microsoft\\Speech_OneCore\\Voices',$false);"
        "$said=@("
        + ",".join(f"'{p}'" for p in PHRASES)
        + ");foreach($t in $c.EnumerateTokens()){$n=($t.Id -split '_')[-1];"
        "for($i=0;$i -lt $said.Count;$i++){$v=New-Object -ComObject SAPI.SpVoice;$v.Voice=$t;"
        "$f=New-Object -ComObject SAPI.SpFileStream;$f.Format.Type=18;"
        f"$f.Open('{folder}\\'+$n+'-'+$i+'.wav',3,$false);$v.AudioOutputStream=$f;"
        "[void]$v.Speak($said[$i]);$f.Close()}}"
    )
    subprocess.run(  # noqa: S603
        ["powershell", "-NoProfile", "-Command", script],  # noqa: S607
        check=True,
        timeout=120,
    )
    found: dict[str, list[bytes]] = {}
    for path in sorted(folder.glob("*.wav")):
        with wave.open(str(path), "rb") as wav:
            assert (wav.getframerate(), wav.getnchannels()) == (16_000, 1)
            found.setdefault(path.stem.split("-")[0], []).append(wav.readframes(wav.getnframes()))
    return found


@needs_voice
def test_the_real_model_tells_the_generated_voices_apart(tmp_path: Path) -> None:
    said = generated_voices(tmp_path)
    if len(said) < 2:
        pytest.skip("only one voice is installed")
    voice = SherpaVoice(FOLDER)
    enrolled = {
        name: template_of([voice.embed(p) for p in takes[:MIN_PHRASES]], voice.model)
        for name, takes in said.items()
    }
    same: list[float] = []
    other: list[float] = []
    for name, takes in said.items():
        for take in takes[MIN_PHRASES:]:
            for cut in (take, take[BYTES_PER_S // 2 : BYTES_PER_S // 2 + 2 * BYTES_PER_S]):
                vector = voice.embed(cut)
                for known, template in enrolled.items():
                    (same if known == name else other).append(cosine(vector, template.vector))
    print(
        f"\n  {len(said)} generated voices, unseen phrases, whole and cut to 2 s:"
        f"\n  same voice  min {min(same):.3f} mean {statistics.mean(same):.3f} (n={len(same)})"
        f"\n  other voice max {max(other):.3f} mean {statistics.mean(other):.3f} (n={len(other)})"
    )
    assert min(same) > VOICE_RULE.accept
    assert max(other) < VOICE_RULE.accept


@needs_voice
def test_enrolment_recognition_and_turns_with_the_real_model(tmp_path: Path) -> None:
    (tmp_path / "wav").mkdir()
    said = generated_voices(tmp_path / "wav")
    if len(said) < 3:
        pytest.skip("needs three voices")
    (first, takes), (_second, others), (_third, strangers) = said.items()
    engine: Any = engine_in(tmp_path)
    engine.voice = SherpaVoice(FOLDER)
    microphone = FakeMicrophone()
    session = Enrolment(engine, microphone)
    session.begin(first, "owner", consent(first))
    microphone.takes = list(takes[:-1])
    for _ in takes[:-1]:
        session.phrase()
    session.finish()
    known = engine.identify(takes[-1])  # a phrase it was not enrolled with
    assert (known.status, known.name) == (Status.RECOGNISED, first)
    for unknown in (*others, *strangers):
        assert engine.identify(unknown).status in {Status.UNKNOWN, Status.UNCERTAIN}
        assert engine.identify(unknown).name == ""
    talk = takes[5] + bytes(BYTES_PER_S) + strangers[5] + bytes(BYTES_PER_S) + takes[6]
    assert [t.speaker for t in turns_in(talk, engine.voice.embed)] == [1, 2, 1]


# ---------------------------------------------------------------- the real face models


@needs_face
def test_the_real_face_models_on_drawn_portraits() -> None:
    import cv2

    face = OpenCvFace(FOLDER)

    def look(name: str) -> tuple[float, ...]:
        (found,) = face.embed(cv2.imread(str(PORTRAITS / f"{name}.webp")))
        return found

    drawn = look("meet-growth")
    print(
        f"\n  same portrait, other crop {cosine(drawn, look('office-growth')):.3f}; "
        f"another person {cosine(drawn, look('meet-assistant')):.3f}"
    )
    assert cosine(drawn, look("office-growth")) > 0.7 > cosine(drawn, look("meet-assistant"))
    empty = cv2.imread(str(PORTRAITS / "office-edge-l.webp"))
    assert face.embed(empty) == []
