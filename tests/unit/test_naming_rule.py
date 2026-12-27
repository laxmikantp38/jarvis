"""AD-9: the assistant's name is configuration, never source.

Renaming must be a single setting: AOS_AGENT_NAME, in the environment or the
git-ignored .env. This test is the enforcement; CI runs it on every commit.

The forbidden term is read from that setting rather than written here, so this
file contains no literal to trip over, and the check follows a rename by itself.
Where no name is set (a fresh checkout or CI), there is nothing to search for.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCANNED_ROOTS = ("src", "tests", "relay", "migrations")


def _env_value(file: Path, key: str) -> str:
    if not file.is_file():
        return ""
    for line in file.read_text(encoding="utf-8").splitlines():
        name, sep, value = line.partition("=")
        if sep and name.strip() == key:
            return value.strip().strip('"').strip("'")
    return ""


def configured_name() -> str:
    return os.environ.get("AOS_AGENT_NAME", "").strip() or _env_value(
        ROOT / ".env", "AOS_AGENT_NAME"
    )


def _whole(name: str) -> re.Pattern[str]:
    """The name by itself: a longer word that happens to contain it is something else."""
    return re.compile(rf"(?<![a-z]){re.escape(name)}(?![a-z])", re.IGNORECASE)


def _source_files() -> list[Path]:
    files: list[Path] = []
    for folder in SCANNED_ROOTS:
        base = ROOT / folder
        if base.is_dir():
            files.extend(p for p in base.rglob("*.py") if "__pycache__" not in p.parts)
    entrypoint = ROOT / "run.py"
    if entrypoint.exists():
        files.append(entrypoint)
    return files


def _frontend_files() -> list[Path]:
    """The interface's own sources (not node_modules or the build)."""
    base = ROOT / "frontend"
    files = [p for p in (base / "src").rglob("*") if p.suffix in {".ts", ".tsx", ".json", ".html"}]
    index = base / "index.html"
    return [*files, *([index] if index.is_file() else [])]


def test_the_name_is_documented_as_a_setting() -> None:
    assert _env_value(ROOT / ".env.example", "AOS_AGENT_NAME"), (
        ".env.example must show AOS_AGENT_NAME"
    )


def test_no_source_file_mentions_the_assistant_name() -> None:
    if not configured_name():
        pytest.skip("AOS_AGENT_NAME is not set here, so there is no name to look for")
    pattern = _whole(configured_name())
    offenders = [
        f"{path.relative_to(ROOT)}:{number}: {line.strip()}"
        for path in _source_files()
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if pattern.search(line)
    ]
    assert not offenders, "the name must live only in configuration:\n" + "\n".join(offenders)


def test_no_frontend_file_mentions_the_assistant_name() -> None:
    if not configured_name():
        pytest.skip("AOS_AGENT_NAME is not set here, so there is no name to look for")
    pattern = _whole(configured_name())
    offenders = [
        f"{path.relative_to(ROOT)}:{number}"
        for path in _frontend_files()
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if pattern.search(line)
    ]
    assert not offenders, "the name must live only in configuration:\n" + "\n".join(offenders)


def test_renaming_needs_only_configuration(monkeypatch: pytest.MonkeyPatch) -> None:
    from aos.adapters.system.settings import Settings

    monkeypatch.setenv("AOS_AGENT_NAME", "Friday")
    assert Settings().agent_name == "Friday"
