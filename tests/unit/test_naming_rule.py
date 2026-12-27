"""AD-9: the assistant's name is configuration, never source.

The names live in `assistant-names.toml`, one per system, and `ASSISTANT_NAME` may override it on
one computer. This test is the enforcement; CI runs it on every commit. The forbidden words are
read from there rather than written here, so the check follows a rename by itself.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

import pytest

from aos.common.assistant_name import NEUTRAL, assistant_name

ROOT = Path(__file__).resolve().parents[2]
SCANNED_ROOTS = ("src", "tests", "relay", "migrations")


def _pattern() -> re.Pattern[str]:
    """The names by themselves: a longer word that happens to contain one is something else."""
    known = tomllib.loads((ROOT / "assistant-names.toml").read_text(encoding="utf-8"))
    names = {entry["name"] for entry in known.values()} | {assistant_name()} - {NEUTRAL}
    either = "|".join(re.escape(n) for n in names)
    return re.compile(rf"(?<![a-z])(?:{either})(?![a-z])", re.IGNORECASE)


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


def test_no_source_file_mentions_the_assistant_name() -> None:
    pattern = _pattern()
    offenders = [
        f"{path.relative_to(ROOT)}:{number}: {line.strip()}"
        for path in _source_files()
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if pattern.search(line)
    ]
    assert not offenders, "the name must live only in configuration:\n" + "\n".join(offenders)


def test_no_frontend_file_mentions_the_assistant_name() -> None:
    pattern = _pattern()
    offenders = [
        f"{path.relative_to(ROOT)}:{number}"
        for path in _frontend_files()
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if pattern.search(line)
    ]
    assert not offenders, "the name must live only in configuration:\n" + "\n".join(offenders)


def test_renaming_needs_only_configuration(monkeypatch: pytest.MonkeyPatch) -> None:
    from aos.adapters.system.settings import Settings

    monkeypatch.setenv("ASSISTANT_NAME", "Friday")
    assert Settings().agent_name == "Friday"
