"""The wake word model on disk: downloaded once by setup, checked, and only what is needed kept.

Standard library only, because `run.py` setup uses it. Nothing here is ever called while the
voice is listening: a missing model is reported, never fetched behind the owner's back.
"""

from __future__ import annotations

import hashlib
import shutil
import tarfile
import tomllib
import urllib.request
from collections.abc import Callable
from pathlib import Path

from aos.common.paths import project_root

NAME = "sherpa-onnx-kws-zipformer-gigaspeech-3.3M-2024-01-01"
URL = f"https://github.com/k2-fsa/sherpa-onnx/releases/download/kws-models/{NAME}.tar.bz2"
SHA256 = "f170013b4716e41b62b9bfd809687c207cef798ef9bc6534d524e17af9b6561a"
_CHUNK = "epoch-12-avg-2-chunk-16-left-64"
ENCODER = f"encoder-{_CHUNK}.int8.onnx"
DECODER = f"decoder-{_CHUNK}.onnx"
JOINER = f"joiner-{_CHUNK}.int8.onnx"
TOKENS = "tokens.txt"
BPE = "bpe.model"
FILES = (ENCODER, DECODER, JOINER, TOKENS, BPE)
TIMEOUT_S = 60
SETUP_HINT = "run python run.py --setup-only once while online"


class ModelError(RuntimeError):
    """The model could not be installed; the message is safe to show."""


def model_dir() -> Path:
    return project_root() / "data" / "models" / NAME


def missing(folder: Path | None = None) -> list[str]:
    folder = folder or model_dir()
    return [name for name in FILES if not (folder / name).is_file()]


def fetch(url: str, target: Path) -> None:
    request = urllib.request.Request(url, headers={"User-Agent": "aos-setup/1.0"})  # noqa: S310
    with urllib.request.urlopen(request, timeout=TIMEOUT_S) as answer, target.open("wb") as out:  # noqa: S310
        shutil.copyfileobj(answer, out)


def _digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def extract(archive: Path, folder: Path, sha256: str = SHA256) -> None:
    """Check the archive, then copy out the needed files only.

    Each is read by its exact name and written under its base name, so nothing in the
    archive (a path, a link) decides where anything lands. The folder appears complete or
    not at all.
    """
    if _digest(archive) != sha256:
        raise ModelError("the downloaded wake word model failed its checksum; nothing installed")
    staging = folder.with_name(folder.name + ".part")
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    try:
        with tarfile.open(archive, "r:bz2") as tar:
            for name in FILES:
                member = tar.getmember(f"{NAME}/{name}")
                source = tar.extractfile(member) if member.isreg() else None
                if source is None:
                    raise ModelError(f"the wake word model archive has no usable {name}")
                with source, (staging / name).open("wb") as out:
                    shutil.copyfileobj(source, out)
        shutil.rmtree(folder, ignore_errors=True)
        staging.rename(folder)
    except (KeyError, tarfile.TarError) as bad:
        raise ModelError(f"the wake word model archive is not as expected ({bad})") from bad
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def setup_model(config: Path, say: Callable[[str], None]) -> bool:
    """`run.py`'s step: only when the voice is on and uses the local detector."""
    try:
        text = config.read_text(encoding="utf-8") if config.is_file() else ""
        voice = tomllib.loads(text).get("voice_app", {})
    except (OSError, tomllib.TOMLDecodeError):
        voice = {}
    if not voice.get("enabled", True) or voice.get("wake_engine", "local") != "local":
        return False
    return ensure_model(say)


def ensure_model(
    say: Callable[[str], None],
    folder: Path | None = None,
    download: Callable[[str, Path], None] = fetch,
) -> bool:
    """Install the model when it is missing. True when it was installed; never raises."""
    folder = folder or model_dir()
    if not missing(folder):
        return False
    say("downloading the wake word model once (17 MB) ...")
    archive = folder.with_name(folder.name + ".download")
    try:
        folder.parent.mkdir(parents=True, exist_ok=True)
        download(URL, archive)
        extract(archive, folder)
    except (OSError, ModelError) as failure:
        say(f"the wake word model could not be installed ({failure}).")
        say(f"Are you offline? The wake word stays off until you {SETUP_HINT}.")
        say("The double clap and the mic button still work.")
        return False
    finally:
        archive.unlink(missing_ok=True)
    say("wake word model installed")
    return True
