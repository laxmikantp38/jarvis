"""files.find, files.large, files.duplicates and files.usage: confined, bounded, read only."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from aos.adapters.execution.finder import Duplicates, FindFiles, LargeFiles, Usage


@pytest.fixture
def root(tmp_path: Path) -> Path:
    base = tmp_path / "allowed"
    (base / "sub").mkdir(parents=True)
    (base / "Holiday Photo.jpg").write_bytes(b"a" * 3_000_000)
    (base / "sub" / "copy.jpg").write_bytes(b"a" * 3_000_000)
    (base / "sub" / "same-size.bin").write_bytes(b"b" * 3_000_000)
    (base / "notes.txt").write_text("x", encoding="utf-8")
    old = time.time() - 40 * 86400
    os.utime(base / "notes.txt", (old, old))
    (tmp_path / "outside").mkdir()
    (tmp_path / "outside" / "holiday secret.txt").write_text("no", encoding="utf-8")
    return base.resolve()


def test_find_by_words_type_and_age(root: Path) -> None:
    tool = FindFiles((root,))
    found = tool.invoke({"query": "holiday photo"})
    assert "Holiday Photo.jpg" in found.outputs["files"] and found.outputs["matches"] == "1"
    assert tool.invoke({"type": "image"}).outputs["matches"] == "2"
    assert "notes.txt" not in tool.invoke({"since": "7d"}).outputs["files"]
    assert tool.invoke({"type": ".txt"}).outputs["matches"] == "1"
    assert tool.invoke({}).stage == "inputs"
    assert tool.invoke({"since": "whenever"}).stage == "inputs"


def test_large_duplicates_and_usage(root: Path) -> None:
    large = LargeFiles((root,)).invoke({"min_mb": "2"}).outputs["files"]
    assert large.count("\n") == 2
    twins = Duplicates((root,)).invoke({}).outputs
    assert "copy.jpg" in twins["duplicates"] and "same-size.bin" not in twins["duplicates"]
    assert twins["extra_space"] == "2.9 MB"
    usage = Usage((root,)).invoke({"folder": str(root)}).outputs
    assert "free of" in usage["disks"] and usage["sizes"].startswith(str(root / "sub"))


def test_stays_inside_the_roots(root: Path) -> None:
    for tool in (FindFiles, LargeFiles, Duplicates, Usage):
        refused = tool((root,)).invoke({"folder": str(root.parent / "outside"), "query": "h"})
        assert not refused.ok and refused.stage == "confinement"
    assert FindFiles((root,)).invoke({"folder": "..", "query": "h"}).stage == "confinement"


@pytest.mark.skipif(sys.platform != "win32", reason="junctions are a Windows thing")
def test_a_junction_out_is_not_followed(root: Path) -> None:
    link = root / "way-out"
    made = subprocess.run(  # noqa: S603
        ["cmd", "/c", "mklink", "/J", str(link), str(root.parent / "outside")],  # noqa: S607
        capture_output=True,
        check=False,
    )
    if made.returncode:
        pytest.skip("could not make a junction")
    assert "secret" not in FindFiles((root,)).invoke({"query": "holiday"}).outputs["files"]
    assert "way-out" not in Usage((root,)).invoke({"folder": str(root)}).outputs["sizes"]


def test_says_when_it_stopped_early(root: Path) -> None:
    short = FindFiles((root,), limit=1).invoke({"query": "o"})
    assert "stopped early after 1 files" in short.outputs["note"]
    ticks = iter(range(0, 10_000, 100))
    slow = LargeFiles((root,), clock=lambda: next(ticks)).invoke({})
    assert "seconds" in slow.outputs["note"]
