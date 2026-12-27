"""Photos are still read when NVIDIA's vision is down, and Gemini's boxes land where they should."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from PIL import Image

from aos.adapters.media.gemini_vision import REST_S, FallbackVision, GeminiVision
from aos.adapters.media.motion_regions import LOOKBOOK, QUESTION, RegionFinder
from aos.ports.media import MediaError

SECRET = "not-a-real-key"
NAMED = {
    "person": {"left": 100, "top": 200, "right": 500, "bottom": 900},
    "details": [{"kind": "hem", "box": {"left": 200, "top": 700, "right": 400, "bottom": 800}}],
    "text": [],
}


class Reader:
    def __init__(self, answer: str = "") -> None:
        self.answer, self.asked = answer, 0

    def describe(self, images: tuple[Path, ...], question: str) -> str:
        self.asked += 1
        if not self.answer:
            raise MediaError("refused (503): content safety screening is temporarily unavailable")
        return self.answer

    def describe_video(self, video: Path, question: str) -> str:
        return self.describe((video,), question)


@pytest.fixture
def photo(tmp_path: Path) -> Path:
    path = tmp_path / "1.jpg"
    Image.new("RGB", (1000, 2000), "red").save(path)
    return path


def test_the_backup_answers_and_the_broken_one_rests(photo: Path) -> None:
    now = [0.0]
    down, up = Reader(), Reader("a red kurta")
    vision = FallbackVision(down, up, clock=lambda: now[0])
    assert [vision.describe((photo,), "?") for _ in range(3)] == ["a red kurta"] * 3
    assert (down.asked, up.asked) == (1, 3)
    now[0] = REST_S + 1
    down.answer = "a crimson kurta"
    assert vision.describe((photo,), "?") == "a crimson kurta"


def test_a_resting_reader_is_still_asked_when_the_other_fails(photo: Path) -> None:
    first, second = Reader(), Reader("fine")
    vision = FallbackVision(first, second)
    vision.describe((photo,), "?")
    first.answer, second.answer = "back again", ""
    assert vision.describe((photo,), "?") == "back again"


def test_when_every_reader_fails_the_reason_is_told(photo: Path) -> None:
    with pytest.raises(MediaError, match="503"):
        FallbackVision(Reader(), Reader()).describe((photo,), "?")


def test_gemini_is_asked_for_named_sides_and_they_land_in_place(photo: Path) -> None:
    sent: list[dict[str, object]] = []

    def post(url: str, headers: dict[str, str], data: bytes, timeout: float) -> bytes:
        sent.append(json.loads(data))
        parts = [{"text": json.dumps(NAMED)}]
        return json.dumps({"candidates": [{"content": {"parts": parts}}]}).encode()

    found = RegionFinder(GeminiVision(lambda: SECRET, post=post)).regions(photo, LOOKBOOK)
    asked = sent[0]["contents"][0]["parts"][0]["text"]  # type: ignore[index]
    assert "[x0, y0, x1, y1]" in QUESTION and "[x0, y0, x1, y1]" not in asked
    assert sent[0]["generationConfig"]["responseMimeType"] == "application/json"  # type: ignore[index]
    assert found.found_by == "vision"
    assert found.subject == (100, 400, 500, 1800)
    assert found.details[0].box == (200, 1400, 400, 1600)


def test_a_muddled_answer_is_not_kept(photo: Path) -> None:
    reader = Reader("not json at all")
    finder = RegionFinder(reader)
    assert finder.regions(photo, LOOKBOOK).found_by == "heuristic"
    reader.answer = json.dumps(NAMED)
    assert finder.regions(photo, LOOKBOOK).found_by == "vision"
    finder.regions(photo, LOOKBOOK)
    assert reader.asked == 2, "a good answer is kept beside the photo"
