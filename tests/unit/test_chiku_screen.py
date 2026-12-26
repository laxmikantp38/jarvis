"""The owner's rule: no price on screen in a Chiku reel."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from aos.app.marketing.chiku.jobspec import BlockedError
from aos.app.marketing.chiku.screen import MAX_TRIES, CheckUnavailable, check_no_price


class FakeVision:
    def __init__(self, answer: str = "NO", fail: bool = False) -> None:
        self.answer, self.fail, self.calls = answer, fail, 0

    def describe(self, images: tuple[Path, ...], question: str) -> str:
        raise NotImplementedError

    def describe_video(self, video: Path, question: str) -> str:
        self.calls += 1
        if self.fail:
            raise RuntimeError("vision down")
        return self.answer


def _job(tmp_path: Path) -> dict:
    job = {"job_id": "j1", "status": "ready"}
    (tmp_path / "job.json").write_text(json.dumps(job), encoding="utf-8")
    (tmp_path / "reel-muted.mp4").write_bytes(b"x")
    return job


def test_a_clean_reel_passes_once_and_is_not_checked_again(tmp_path: Path) -> None:
    job, vision = _job(tmp_path), FakeVision("NO")
    check_no_price(vision, tmp_path, job)
    check_no_price(vision, tmp_path, job)
    assert vision.calls == 1


def test_a_price_on_screen_blocks_the_job(tmp_path: Path) -> None:
    with pytest.raises(BlockedError, match="price on screen"):
        check_no_price(FakeVision("YES: ₹1,979 | XS-XXL"), tmp_path, _job(tmp_path))


def test_no_vision_model_blocks_rather_than_skipping_the_rule(tmp_path: Path) -> None:
    with pytest.raises(BlockedError):
        check_no_price(None, tmp_path, _job(tmp_path))


def test_an_unreachable_model_is_retried_then_blocks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = iter(range(10**6, 10**8, 1000))
    monkeypatch.setattr("aos.app.marketing.chiku.screen.time.time", lambda: float(next(clock)))
    job, vision = _job(tmp_path), FakeVision(fail=True)
    for _ in range(MAX_TRIES - 1):
        with pytest.raises(CheckUnavailable):
            check_no_price(vision, tmp_path, job)
    with pytest.raises(BlockedError, match="failed"):
        check_no_price(vision, tmp_path, job)


def test_a_failed_check_waits_before_trying_again(tmp_path: Path) -> None:
    job, vision = _job(tmp_path), FakeVision(fail=True)
    with pytest.raises(CheckUnavailable):
        check_no_price(vision, tmp_path, job)
    with pytest.raises(CheckUnavailable, match="waiting"):
        check_no_price(vision, tmp_path, job)
    assert vision.calls == 1
