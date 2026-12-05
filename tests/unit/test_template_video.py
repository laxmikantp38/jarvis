"""The ffmpeg template pipeline makes a real MP4, and every video is labelled for what it is."""

from __future__ import annotations

import math
import struct
import wave
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from aos.adapters.media import ffmpeg_tools
from aos.adapters.media.ffmpeg_video import TemplateVideo
from aos.app.marketing.studio import Brand, Makers, Studio
from aos.domain.marketing.asset import AI_FOOTAGE, TEMPLATE, Asset, AssetKind
from aos.ports.media import BrandKit, MediaError, Product, Rendered, Scene, VideoBrief

KIT = BrandKit(
    key="ghumr",
    name="Test Brand",
    site="https://shop.example",
    primary="#851e20",
    secondary="#0a4446",
    background="#fffdf9",
    ink="#1a1a1a",
    tagline="Wear your journey",
)


def picture(path: Path, colour: tuple[int, int, int]) -> Path:
    Image.new("RGB", (400, 600), colour).save(path)
    return path


def silent_wav(path: Path, seconds: float = 1.0, tone: bool = False) -> Path:
    rate = 8000
    with wave.open(str(path), "wb") as target:
        target.setnchannels(1)
        target.setsampwidth(2)
        target.setframerate(rate)
        frames = [
            struct.pack("<h", int(8000 * math.sin(i / 8)) if tone else 0)
            for i in range(int(rate * seconds))
        ]
        target.writeframes(b"".join(frames))
    return path


class FakeSpeech:
    name = "fake"

    def __init__(self, fail: bool = False) -> None:
        self.fail, self.said = fail, []

    def speak(self, text: str, out: Path, voice: str = "") -> Path:
        if self.fail:
            raise MediaError("speech synthesis failed: down")
        self.said.append(text)
        return silent_wav(out, 1.0)

    def voices(self) -> list[object]:
        return []


@pytest.fixture(scope="module")
def stills(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    folder = tmp_path_factory.mktemp("stills")
    return picture(folder / "a.png", (200, 40, 40)), picture(folder / "b.png", (40, 80, 200))


def brief(stills: tuple[Path, Path], voiceover: str = "") -> VideoBrief:
    return VideoBrief(
        title="Test",
        scenes=(
            Scene("First look", 1.0, stills[0]),
            Scene("Second look", 1.0, stills[1]),
        ),
        voiceover=voiceover,
    )


class TestPipeline:
    def test_two_images_and_a_voiceover_make_a_real_vertical_mp4(
        self, tmp_path: Path, stills: tuple[Path, Path]
    ) -> None:
        speech = FakeSpeech()
        out = tmp_path / "out" / "video.mp4"
        made = TemplateVideo(speech).slideshow(brief(stills, "Hello from the template"), KIT, out)
        assert made.path == out and out.stat().st_size > 5_000
        assert made.generator == TEMPLATE and made.mime == "video/mp4"
        assert speech.said == ["Hello from the template"]
        banner = ffmpeg_tools.banner(out)
        assert "Video: h264" in banner and "1080x1920" in banner
        assert "Audio: aac" in banner
        # two one-second stills and the 2.5 second end card
        assert ffmpeg_tools.duration(out) == pytest.approx(4.5, abs=0.6)
        assert list(out.parent.glob(".edit-*")) == []  # scratch space is gone

    def test_a_failing_voice_gives_a_silent_video_and_says_so(
        self, tmp_path: Path, stills: tuple[Path, Path]
    ) -> None:
        out = tmp_path / "silent.mp4"
        made = TemplateVideo(FakeSpeech(fail=True)).slideshow(brief(stills, "Hello"), KIT, out)
        assert out.is_file() and made.generator == TEMPLATE
        assert any("voiceover failed" in note for note in made.notes)

    def test_music_from_the_owner_folder_is_mixed_in_and_none_means_none(
        self, tmp_path: Path, stills: tuple[Path, Path]
    ) -> None:
        folder = tmp_path / "music"
        folder.mkdir()
        silent_wav(folder / "track.wav", 1.0, tone=True)
        out = tmp_path / "scored.mp4"
        made = TemplateVideo(None, lambda: folder).slideshow(brief(stills), KIT, out)
        assert out.is_file() and not any("music" in n for n in made.notes)
        assert ffmpeg_tools.duration(out) == pytest.approx(4.5, abs=0.6)
        assert not list(tmp_path.glob("*.music.mp4"))
        bare = TemplateVideo(None, lambda: tmp_path / "no-such-folder")
        assert bare.slideshow(brief(stills), KIT, tmp_path / "plain.mp4").generator == TEMPLATE

    def test_a_scene_with_no_image_becomes_a_branded_card(self, tmp_path: Path) -> None:
        plan = VideoBrief("Cards", (Scene("Only words", 1.0),))
        made = TemplateVideo(None).slideshow(plan, KIT, tmp_path / "cards.mp4")
        assert any("branded card" in note for note in made.notes)

    def test_no_scenes_is_a_plain_error(self, tmp_path: Path) -> None:
        with pytest.raises(MediaError, match="no scenes"):
            TemplateVideo(None).slideshow(VideoBrief("Empty", ()), KIT, tmp_path / "x.mp4")


class Assets:
    def __init__(self) -> None:
        self.saved: dict[str, Asset] = {}

    def save(self, asset: Asset) -> None:
        self.saved[asset.id] = asset

    def get(self, asset_id: str) -> Asset | None:
        return self.saved.get(asset_id)

    def recent(self, limit: int, brand: str = "") -> list[Asset]:
        return list(self.saved.values())


class FakeAnimator:
    name = "fake-ai"
    generator = AI_FOOTAGE

    def __init__(self, available: bool, fail: bool = False) -> None:
        self.available, self.fail, self.calls = available, fail, 0

    def animate(self, image: str, prompt: str, out: Path, seconds: int = 5) -> Rendered:
        self.calls += 1
        if self.fail:
            raise MediaError("Cosmos refused (404)")
        out.write_bytes(b"clip")
        return Rendered(out, self.name, "video/mp4", generator=AI_FOOTAGE)


class Editor:
    """Records what the studio asked for; the real renderer is covered above."""

    name = "editor"

    def slideshow(self, plan: VideoBrief, kit: BrandKit, out: Path) -> Rendered:
        out.write_bytes(b"video")
        return Rendered(out, "template-ffmpeg", "video/mp4")  # no label: the studio must add it

    def finish(
        self, clips: tuple[Path, ...], plan: VideoBrief, kit: BrandKit, out: Path
    ) -> Rendered:
        out.write_bytes(b"video")
        return Rendered(out, "template-ffmpeg", "video/mp4")


def studio(tmp_path: Path, animator: FakeAnimator | None) -> Studio:
    product = Product("https://shop.example/p/kurta", "Kurta", images=("https://x/1.jpg",))

    class Fetcher:
        def download(self, url: str, target: Path) -> None:
            target.parent.mkdir(parents=True, exist_ok=True)
            picture(target, (10, 10, 10))

    return Studio(
        brands={"ghumr": Brand(KIT, "warm", "women", ())},
        catalogue=SimpleNamespace(product=lambda url: product),  # type: ignore[arg-type]
        fetcher=Fetcher(),  # type: ignore[arg-type]
        makers=Makers(
            compositor=None,  # type: ignore[arg-type]
            overlay=None,  # type: ignore[arg-type]
            editor=Editor(),
            animator=animator,
        ),
        assets=Assets(),  # type: ignore[arg-type]
        plans=None,  # type: ignore[arg-type]
        root=tmp_path,
        now=lambda: datetime(2026, 11, 29, tzinfo=UTC),
    )


PLAN = VideoBrief("Reel", (Scene("One", 3.0), Scene("Two", 3.0)))


class TestLabelling:
    def test_without_an_ai_generator_a_video_is_a_template_video(self, tmp_path: Path) -> None:
        asset = studio(tmp_path, None).make_video("ghumr", "https://shop.example/p/kurta", PLAN)
        assert asset.kind is AssetKind.VIDEO and asset.generator == TEMPLATE

    def test_an_unavailable_generator_is_not_called_and_never_claimed(self, tmp_path: Path) -> None:
        animator = FakeAnimator(available=False)
        asset = studio(tmp_path, animator).make_video("ghumr", "https://shop.example/p/kurta", PLAN)
        assert animator.calls == 0 and asset.generator == TEMPLATE

    def test_a_working_generator_labels_its_footage_as_ai(self, tmp_path: Path) -> None:
        animator = FakeAnimator(available=True)
        asset = studio(tmp_path, animator).make_video("ghumr", "https://shop.example/p/kurta", PLAN)
        assert animator.calls == 2 and asset.generator == AI_FOOTAGE

    def test_a_generator_that_fails_falls_back_to_a_template_and_says_so(
        self, tmp_path: Path
    ) -> None:
        asset = studio(tmp_path, FakeAnimator(available=True, fail=True)).make_video(
            "ghumr", "https://shop.example/p/kurta", PLAN
        )
        assert asset.generator == TEMPLATE
        assert any("template video instead" in note for note in asset.notes)

    def test_animate_no_forces_a_template_video(self, tmp_path: Path) -> None:
        animator = FakeAnimator(available=True)
        asset = studio(tmp_path, animator).make_video(
            "ghumr", "https://shop.example/p/kurta", PLAN, animate=False
        )
        assert animator.calls == 0 and asset.generator == TEMPLATE

    def test_an_old_asset_has_no_generator_label(self) -> None:
        assert Asset("a", "ghumr", AssetKind.VIDEO, "x.mp4", datetime.now(UTC)).generator == ""


def test_ai_clips_are_deleted_after_the_video_is_finished(tmp_path: Path) -> None:
    asset = studio(tmp_path, FakeAnimator(available=True)).make_video(
        "ghumr", "https://shop.example/p/kurta", PLAN
    )
    assert asset.generator == AI_FOOTAGE
    assert list(tmp_path.rglob("*.clip*.mp4")) == []


def test_ai_clips_are_deleted_when_the_generator_fails_part_way(tmp_path: Path) -> None:
    class Half(FakeAnimator):
        def animate(self, image: str, prompt: str, out: Path, seconds: int = 5) -> Rendered:
            if self.calls == 1:
                raise MediaError("Cosmos refused (500)")
            return super().animate(image, prompt, out, seconds)

    asset = studio(tmp_path, Half(available=True)).make_video(
        "ghumr", "https://shop.example/p/kurta", PLAN
    )
    assert asset.generator == TEMPLATE
    assert list(tmp_path.rglob("*.clip*.mp4")) == []
