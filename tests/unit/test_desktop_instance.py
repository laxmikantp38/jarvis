"""Only one app window runs at a time, and a second launch brings the first forward."""

from __future__ import annotations

from pathlib import Path

import pytest

from aos.desktop.instance import AlreadyRunning, SingleInstance


def test_a_second_copy_cannot_take_the_lock(tmp_path: Path) -> None:
    with SingleInstance(tmp_path), pytest.raises(AlreadyRunning):
        SingleInstance(tmp_path).__enter__()


def test_the_lock_is_free_again_after_exit(tmp_path: Path) -> None:
    with SingleInstance(tmp_path):
        pass
    with SingleInstance(tmp_path) as again:
        assert again.lock_path.exists()


def test_a_nudge_is_seen_once(tmp_path: Path) -> None:
    with SingleInstance(tmp_path) as running:
        assert not running.nudged()
        SingleInstance(tmp_path).nudge()
        assert running.nudged()
        assert not running.nudged()


def test_a_stale_nudge_is_cleared_at_start(tmp_path: Path) -> None:
    SingleInstance(tmp_path).nudge()
    with SingleInstance(tmp_path) as running:
        assert not running.nudged()
