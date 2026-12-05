"""run.py's interface build step: when it builds, and that it never breaks setup."""

from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[2]


def load_run() -> ModuleType:
    spec = importlib.util.spec_from_file_location("run_script", ROOT / "run.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    module = load_run()
    front = tmp_path / "frontend"
    (front / "src").mkdir(parents=True)
    (front / "package.json").write_text("{}", encoding="utf-8")
    (front / "src" / "a.ts").write_text("1", encoding="utf-8")
    monkeypatch.setattr(module, "FRONTEND", front)
    monkeypatch.setattr(module, "FRONTEND_DIST", front / "dist")
    monkeypatch.setattr(module, "FRONTEND_MARKER", front / "dist" / ".source-hash")
    monkeypatch.setattr(module, "say", lambda message: None)
    return module


def mark_built(run: ModuleType) -> None:
    run.FRONTEND_DIST.mkdir(parents=True, exist_ok=True)
    run.FRONTEND_MARKER.write_text(run._frontend_fingerprint(), encoding="utf-8")


def test_nothing_is_built_when_the_marker_matches(run: ModuleType, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    mark_built(run)
    monkeypatch.setattr(run.subprocess, "run", lambda *a, **k: pytest.fail("npm must not run"))
    assert run.ensure_frontend() is False


def test_dist_and_node_modules_do_not_change_the_fingerprint(run: ModuleType) -> None:
    before = run._frontend_fingerprint()
    (run.FRONTEND / "node_modules" / "x").mkdir(parents=True)
    (run.FRONTEND / "node_modules" / "x" / "i.js").write_text("a", encoding="utf-8")
    (run.FRONTEND / "dist").mkdir()
    (run.FRONTEND / "dist" / "index.html").write_text("a", encoding="utf-8")
    assert run._frontend_fingerprint() == before
    (run.FRONTEND / "src" / "a.ts").write_text("2", encoding="utf-8")
    assert run._frontend_fingerprint() != before


def test_without_node_it_returns_false(run: ModuleType, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(run.shutil, "which", lambda name: None)
    assert run.ensure_frontend() is False


def test_a_failed_build_returns_false_and_keeps_the_last_build(
    run: ModuleType, monkeypatch
) -> None:  # type: ignore[no-untyped-def]
    run.FRONTEND_DIST.mkdir()
    (run.FRONTEND_DIST / "index.html").write_text("last good", encoding="utf-8")
    monkeypatch.setattr(run.shutil, "which", lambda name: name)

    def boom(*args, **kwargs):  # type: ignore[no-untyped-def]
        raise subprocess.CalledProcessError(1, args[0])

    monkeypatch.setattr(run.subprocess, "run", boom)
    assert run.ensure_frontend() is False
    assert (run.FRONTEND_DIST / "index.html").read_text(encoding="utf-8") == "last good"


def test_a_timeout_or_unreadable_file_never_raises(run: ModuleType, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(run.shutil, "which", lambda name: name)

    def slow(*args, **kwargs):  # type: ignore[no-untyped-def]
        raise subprocess.TimeoutExpired(args[0], 1)

    monkeypatch.setattr(run.subprocess, "run", slow)
    assert run.ensure_frontend() is False


def test_a_good_build_is_swapped_in_and_marked(run: ModuleType, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(run.shutil, "which", lambda name: name)
    calls: list[list[str]] = []

    def fake(cmd, **kwargs):  # type: ignore[no-untyped-def]
        calls.append(cmd)
        if cmd[1:3] == ["run", "build"]:
            out = Path(cmd[cmd.index("--outDir") + 1])
            out.mkdir(parents=True, exist_ok=True)
            (out / "index.html").write_text("new", encoding="utf-8")

    monkeypatch.setattr(run.subprocess, "run", fake)
    assert run.ensure_frontend() is True
    assert (run.FRONTEND_DIST / "index.html").read_text(encoding="utf-8") == "new"
    assert run.frontend_current()


def test_npm_ci_failure_falls_back_to_install(run: ModuleType, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    (run.FRONTEND / "package-lock.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(run.shutil, "which", lambda name: name)
    seen: list[str] = []

    def fake(cmd, **kwargs):  # type: ignore[no-untyped-def]
        seen.append(cmd[1])
        if cmd[1] == "ci":
            raise subprocess.CalledProcessError(1, cmd)
        if cmd[1:3] == ["run", "build"]:
            Path(cmd[cmd.index("--outDir") + 1]).mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(run.subprocess, "run", fake)
    assert run.ensure_frontend() is True
    assert seen[:2] == ["ci", "install"]
