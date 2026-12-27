"""The owner's rule: no price on screen in a Chiku reel."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from aos.app.marketing.chiku.files import Job, load_job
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


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    made = tmp_path / "inbox" / "j1"
    made.mkdir(parents=True)
    return made


def _job(folder: Path, **over: object) -> Job:
    job = {"job_id": "j1", "status": "ready", **over}
    (folder / "job.json").write_text(json.dumps(job), encoding="utf-8")
    (folder / "reel-muted.mp4").write_bytes(b"x")
    found = load_job(folder)
    assert found is not None
    return found


def test_a_clean_reel_passes_once_and_is_not_checked_again(folder: Path) -> None:
    job, vision = _job(folder), FakeVision("NO")
    check_no_price(vision, folder, job)
    check_no_price(vision, folder, job)
    assert vision.calls == 1


def test_a_price_on_screen_blocks_the_job(folder: Path) -> None:
    with pytest.raises(BlockedError, match="price on screen"):
        check_no_price(FakeVision("YES: ₹1,979 | XS-XXL"), folder, _job(folder))


def test_no_vision_model_blocks_rather_than_skipping_the_rule(folder: Path) -> None:
    with pytest.raises(BlockedError):
        check_no_price(None, folder, _job(folder))


def test_an_unreachable_model_is_retried_then_blocks(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = iter(range(10**6, 10**8, 1000))
    monkeypatch.setattr("aos.app.marketing.chiku.screen.time.time", lambda: float(next(clock)))
    job, vision = _job(folder), FakeVision(fail=True)
    for _ in range(MAX_TRIES - 1):
        with pytest.raises(CheckUnavailable):
            check_no_price(vision, folder, job)
    with pytest.raises(BlockedError, match="failed"):
        check_no_price(vision, folder, job)


def test_a_failed_check_waits_before_trying_again(folder: Path) -> None:
    job, vision = _job(folder), FakeVision(fail=True)
    with pytest.raises(CheckUnavailable):
        check_no_price(vision, folder, job)
    with pytest.raises(CheckUnavailable, match="waiting"):
        check_no_price(vision, folder, job)
    assert vision.calls == 1


@pytest.mark.parametrize("answer", ["NO", "no.", " 'NO' ", "**No**"])
def test_only_a_plain_no_is_clean(folder: Path, answer: str) -> None:
    check_no_price(FakeVision(answer), folder, _job(folder))


@pytest.mark.parametrize("answer", [
    "", "I cannot tell", "NO, but there is a tag reading 1,979", "NO \u20b9", "Not sure", "NOPE",
    "There is a price: YES", "0",
])
def test_an_unclear_answer_is_retried_never_passed(folder: Path, answer: str) -> None:
    job = _job(folder)
    with pytest.raises(CheckUnavailable):
        check_no_price(FakeVision(answer), folder, job)
    assert job.state.get("screen") != "clean" and job.state["screen_tries"] == 1


@pytest.mark.parametrize("answer", ["'YES: Rs 1,979'", "yes, \u20b91,979", "YES"])
def test_a_yes_in_any_dress_blocks(folder: Path, answer: str) -> None:
    with pytest.raises(BlockedError, match="price on screen"):
        check_no_price(FakeVision(answer), folder, _job(folder))


def test_a_clean_mark_sent_with_the_job_is_ignored(folder: Path) -> None:
    with pytest.raises(BlockedError, match="no vision model"):
        check_no_price(None, folder, _job(folder, studio={"screen": "clean"}))


def test_another_video_is_checked_again(folder: Path) -> None:
    job, vision = _job(folder), FakeVision("NO")
    check_no_price(vision, folder, job)
    (folder / "reel-muted.mp4").write_bytes(b"swapped")
    check_no_price(vision, folder, job)
    assert vision.calls == 2
