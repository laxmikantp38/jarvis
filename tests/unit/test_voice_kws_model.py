"""The wake word model: checked, only the needed files kept, offline said plainly; and, when it
is installed here, the real detector on speech this computer generates."""

from __future__ import annotations

import hashlib
import io
import subprocess
import sys
import tarfile
import wave
from pathlib import Path

import pytest

from aos.voice_app import kws_model
from aos.voice_app.detector import DetectorUnavailable, build_detector
from aos.voice_app.keywords import Name
from aos.voice_app.voice_test import Recording, judge

WORD = "computer"


def archive_of(path: Path, extra: str = "") -> str:
    with tarfile.open(path, "w:bz2") as tar:
        for name in [*kws_model.FILES, *([extra] if extra else [])]:
            info = tarfile.TarInfo(f"{kws_model.NAME}/{name}")
            info.size = 1
            tar.addfile(info, io.BytesIO(b"x"))
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_only_the_needed_files_are_kept_after_the_checksum(tmp_path: Path) -> None:
    archive, folder = tmp_path / "a.tar.bz2", tmp_path / "model"
    digest = archive_of(archive, extra="../../escape")
    with pytest.raises(kws_model.ModelError, match="checksum"):
        kws_model.extract(archive, folder)
    assert not folder.exists()
    kws_model.extract(archive, folder, sha256=digest)
    assert sorted(p.name for p in folder.iterdir()) == sorted(kws_model.FILES)
    assert not (tmp_path / "escape").exists()


def test_offline_setup_says_so_and_goes_on(tmp_path: Path) -> None:
    said: list[str] = []

    def offline(_url: str, _target: Path) -> None:
        raise OSError("no network")

    assert kws_model.ensure_model(said.append, tmp_path / "model", offline) is False
    assert any("offline" in line for line in said)
    with pytest.raises(DetectorUnavailable, match="not installed"):
        build_detector([], {}, tmp_path / "model")


def test_the_cloud_gate_and_a_voice_that_is_off_need_no_model(tmp_path: Path) -> None:
    config = tmp_path / "config.toml"
    for text in ('[voice_app]\nwake_engine = "cloud"', "[voice_app]\nenabled = false"):
        config.write_text(text, encoding="utf-8")
        assert kws_model.setup_model(config, pytest.fail) is False  # type: ignore[arg-type]


@pytest.mark.skipif(bool(kws_model.missing()), reason="the wake word model is not installed")
@pytest.mark.skipif(sys.platform != "win32", reason="speech is generated with the Windows voice")
def test_the_real_model_hears_the_name_in_generated_speech(tmp_path: Path) -> None:
    said = {"called": f"{WORD}.", "talk": "The harvest was large and the travelers were nervous."}
    script = (
        "Add-Type -AssemblyName System.Speech;"
        "$f=New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000,"
        "[System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,"
        "[System.Speech.AudioFormat.AudioChannel]::Mono);"
        "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer;"
    ) + "".join(
        f"$s.SetOutputToWaveFile('{tmp_path / key}.wav',$f);$s.Speak('{text}');"
        for key, text in said.items()
    )
    subprocess.run(  # noqa: S603
        ["powershell", "-NoProfile", "-Command", script + "$s.Dispose()"],  # noqa: S607
        check=True,
        timeout=60,
    )
    takes = []
    for key in said:
        with wave.open(str(tmp_path / f"{key}.wav"), "rb") as wav:
            audio = bytes(16_000) + wav.readframes(wav.getnframes()) + bytes(32_000)
        takes.append(Recording(WORD if key == "called" else "", audio, int(key == "called")))
    detector = build_detector([Name(WORD, "chief", (WORD,), True)], {})
    (row,) = judge(detector, [WORD], takes)
    assert (row.hits, row.false) == (1, 0)
