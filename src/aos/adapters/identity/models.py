"""The recognition models on disk: downloaded once, at the first enrolment, and checked.

Each is pinned by its SHA-256, checked after the download and again before it is loaded. The
licences were read on the makers' own pages on 2026-12-27; all three allow commercial use.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from aos.common.paths import project_root
from aos.ports.identity import ModelMissing

log = logging.getLogger(__name__)

_ZOO = (
    "https://media.githubusercontent.com/media/opencv/opencv_zoo/"
    "48b10fa505aeb51fbd127fc60a5c660040e823b7/models"
)

Fetch = Callable[[str, Path], None]


@dataclass(frozen=True, slots=True)
class ModelFile:
    file: str
    url: str
    sha256: str
    licence: str
    card: str
    """Where the licence is stated."""


VOICE_MODEL = ModelFile(
    "3dspeaker_speech_campplus_sv_en_voxceleb_16k.onnx",
    "https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/"
    "3dspeaker_speech_campplus_sv_en_voxceleb_16k.onnx",
    "98daf9bcf1c8abf3db374fec4c27a5eda7c58705bb3f180d057b085a72a88bb5",
    "Apache-2.0",
    "https://modelscope.cn/models/iic/speech_campplus_sv_en_voxceleb_16k",
)
FACE_FINDER = ModelFile(
    "face_detection_yunet_2023mar.onnx",
    f"{_ZOO}/face_detection_yunet/face_detection_yunet_2023mar.onnx",
    "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
    "MIT",
    "https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet",
)
FACE_MATCHER = ModelFile(
    "face_recognition_sface_2021dec.onnx",
    f"{_ZOO}/face_recognition_sface/face_recognition_sface_2021dec.onnx",
    "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79",
    "Apache-2.0",
    "https://github.com/opencv/opencv_zoo/tree/main/models/face_recognition_sface",
)


def models_folder() -> Path:
    return project_root() / "data" / "models" / "identity"


def _fetch(url: str, target: Path) -> None:
    from aos.voice_app.kws_model import fetch

    fetch(url, target)


def _digest(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def install(model: ModelFile, folder: Path, fetch: Fetch = _fetch) -> None:
    """Download it when it is missing; it appears checked and complete, or not at all."""
    target = folder / model.file
    if target.is_file():
        return
    part = target.with_name(target.name + ".part")
    try:
        folder.mkdir(parents=True, exist_ok=True)
        fetch(model.url, part)
        if _digest(part) != model.sha256:
            raise ModelMissing("The downloaded recognition model failed its check. Not installed.")
        part.replace(target)
    except OSError as failure:
        raise ModelMissing(
            "The recognition model could not be downloaded. Check the connection and try again."
        ) from failure
    finally:
        part.unlink(missing_ok=True)
    log.info("installed the recognition model %s", model.file)


def checked(model: ModelFile, folder: Path) -> Path:
    """The file, only when it is exactly the pinned one."""
    path = folder / model.file
    if not path.is_file():
        raise ModelMissing("The recognition model is not installed yet.")
    if _digest(path) != model.sha256:
        raise ModelMissing("The recognition model on this computer is not the expected file.")
    return path
