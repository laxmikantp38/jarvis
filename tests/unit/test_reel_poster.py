"""Poster-style words on motion-edit reels: placement, ink, fonts, animation and plumbing.

Photos are synthetic; nothing leaves the machine and nothing is rendered to a full video.
"""

from __future__ import annotations

import shutil
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from PIL import Image, ImageDraw

from aos.adapters.media import photo_clean, reel_check, reel_layer, reel_layout, reel_text
from aos.adapters.media.compositor import PostCompositor
from aos.adapters.media.motion_edit import poster_lines
from aos.adapters.media.motion_frames import frames, prepare
from aos.adapters.media.motion_plan import (
    HEIGHT,
    WIDTH,
    ZOOM,
    Shot,
    cover_view,
    lookbook,
    under,
)
from aos.adapters.media.motion_regions import Detail, Regions, heuristic
from aos.app.execution.catalogue import build_registry
from aos.app.marketing import tools
from aos.ports.media import BrandKit, MotionBrief, PosterLine, VideoBrief

ROOT = Path(__file__).resolve().parents[2]
KIT = BrandKit(
    "ghumr", "GHUMR", "https://ghumr.in", "#851e20", "#0a4446", "#fbf3e6", "#2a1a1a",
    logo=ROOT / "assets/brands/ghumr/logo.png", accent="#E8C170",
)  # fmt: skip
SIZE = (1080, 1920)


def _photo(
    background: tuple[int, int, int], person_x: tuple[int, int] = (560, 1040)
) -> Image.Image:
    """A synthetic model shot: a flat backdrop, a head and a garment on one side."""
    image = Image.new("RGB", SIZE, background)
    draw = ImageDraw.Draw(image)
    mid = (person_x[0] + person_x[1]) // 2
    draw.ellipse((mid - 110, 160, mid + 110, 440), fill=(200, 150, 120))  # head
    draw.rectangle((person_x[0], 440, person_x[1], 1900), fill=(150, 20, 60))  # garment
    return image


def _regions(person_x: tuple[int, int] = (560, 1040)) -> Regions:
    subject = (float(person_x[0]), 140.0, float(person_x[1]), 1900.0)
    return replace(heuristic(SIZE, "lookbook"), subject=subject, found_by="vision")


def _shot(regions: Regions, headline: str = "Party Pink", tagline: str = "Festive & Chic") -> Shot:
    view = cover_view(regions)
    return Shot(0, 1.5, view, view, caption=headline, tagline=tagline)


def test_the_logo_is_always_top_centre_and_the_words_never_reach_the_photo() -> None:
    long = "A Very Long Festive Headline For Winter"
    for headline, tagline in (("", ""), ("Party Pink", "Festive & Chic"), (long, "and " * 9)):
        layer, placed = reel_layer.build(_shot(_regions(), headline, tagline), KIT)
        logo = layer.parts[1]
        assert abs(logo.at[0] * 2 + logo.image.width - WIDTH) <= 1
        assert logo.at[1] == reel_layout.LOGO_TOP
        assert placed.header <= reel_layout.MAX_HEADER
        assert all(p.at[1] + p.image.height + p.rise <= placed.header + 1 for p in layer.parts)
        assert all(p.at[0] >= 0 and p.at[0] + p.image.width <= WIDTH for p in layer.parts)


def test_the_photo_starts_under_the_header_with_the_head_in_it() -> None:
    regions = replace(_regions((300, 780)), person=True)
    view = cover_view(regions)
    for top in (300, 620):
        shot = under(Shot(0, 1.5, view, view), regions, top)
        for box in (shot.start, shot.end):
            k = WIDTH / (box[2] - box[0])
            assert abs((box[3] - box[1]) * k - HEIGHT) < 1  # still a 9:16 view, not stretched
            assert (regions.subject[1] - box[1]) * k >= top  # the head is below the header


def test_the_header_is_there_from_the_first_frame_and_through_a_cut() -> None:
    regions, photo = _regions(), _photo((238, 228, 214))
    layer, placed = reel_layer.build(_shot(regions), KIT)
    shot = replace(under(_shot(regions), regions, placed.header), seconds=0.4, into=ZOOM)
    drawn = list(frames([prepare(shot, photo, layer)]))
    for frame in (drawn[0], drawn[-1]):
        assert frame.getpixel((10, 10)) == reel_layout.CREAM
        assert frame.getpixel((10, placed.header - 12)) == reel_layout.CREAM


def test_the_rendered_words_are_readable() -> None:
    layer, placed = reel_layer.build(_shot(_regions()), KIT)
    frame = _photo((30, 14, 22)).convert("RGBA")
    layer.apply(frame, 40)
    assert placed.box is not None
    assert reel_check.measured_contrast(frame, placed.box, reel_layer.palette(KIT)[0]) >= 4.5


def _catalogue_page() -> Regions:
    return Regions(
        (1000, 1500), (100.0, 20.0, 560.0, 1480.0),
        (Detail("print", (150.0, 500.0, 500.0, 900.0)),
         Detail("sleeve", (640.0, 500.0, 900.0, 700.0), inset=True)),
        ((600.0, 90.0, 950.0, 200.0),), "vision", person=True,
    )  # fmt: skip


def test_a_catalogue_page_is_cut_down_to_the_model() -> None:
    page, photo = _catalogue_page(), Image.new("RGB", (1000, 1500))
    cut, left = photo_clean.clean(photo, page)
    assert not left.text and [d.kind for d in left.details] == ["print"]
    assert cut.size == left.size and cut.width < cut.height
    plain = replace(page, text=(), details=page.details[:1])
    assert photo_clean.clean(photo, plain) == (photo, plain)  # nothing printed: left alone
    assert photo_clean.usable([page, left]) == [1]
    assert photo_clean.usable([page]) == [0]


def test_a_still_post_uses_the_model_without_the_suppliers_print(tmp_path: Path) -> None:
    Image.new("RGB", (1000, 1500), (90, 60, 40)).save(tmp_path / "page.png")
    finder = SimpleNamespace(regions=lambda _still, _style: _catalogue_page())
    maker = PostCompositor(finder)  # type: ignore[arg-type]
    chosen = maker._model_shot((str(tmp_path / "page.png"),), tmp_path)
    assert chosen is not None and chosen.name == "page-bare.png"


def test_the_team_can_ask_for_a_post_at_a_later_time() -> None:
    spec = build_registry().get("marketing.publish")
    assert spec is not None and "scheduled_for" in spec.optional


def test_the_words_arrive_in_turn() -> None:
    photo = _photo((238, 228, 214))
    layer, _ = reel_layer.build(_shot(_regions()), KIT)
    starts = sorted({p.start for p in layer.parts})
    assert starts[0] == 0 and starts[-1] > starts[1] > 0  # logo, then headline, rule, tagline
    first = photo.convert("RGBA")
    layer.apply(first, 0)
    assert first.tobytes() != photo.convert("RGBA").tobytes()  # the logo is already there
    last = photo.convert("RGBA")
    layer.apply(last, 60)
    assert last.tobytes() != first.tobytes()  # more has arrived since


def test_a_missing_font_does_not_crash_a_render(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(reel_text, "HEADLINE_FONTS", ("no-such-face.ttf",))
    monkeypatch.setattr(reel_text, "TAGLINE_FONTS", ("no-such-face.ttf",))
    block = reel_text.measure("Party Pink", "Festive & Chic", 800)
    parts = reel_text.draw_parts(block, (100, 400), (122, 16, 32), (122, 16, 32), 0)
    canvas = Image.new("RGBA", SIZE, (240, 230, 215, 255))
    reel_text.PosterLayer(tuple(parts)).apply(canvas, 50)
    assert block.width > 0 and parts


def test_the_font_chain_names_a_serif_first() -> None:
    assert reel_text.HEADLINE_FONTS[0].startswith("georgia")
    assert reel_text.HEADLINE_FONTS[-1].lower().startswith("dejavuserif")
    assert reel_text.split_headline("New Year Looks") == ["New Year", "Looks"]
    assert reel_text.split_headline("Sparkle") == ["Sparkle"]


def test_a_plain_caption_is_a_headline_and_poster_lines_win() -> None:
    plain = poster_lines(MotionBrief("lookbook", ("Red Anarkali", "", "Zari work", "x", "y")))
    assert [p.headline for p in plain] == ["Red Anarkali", "Zari work", "x"]
    posters = (PosterLine("Party Pink", "Chic"),)
    chosen = poster_lines(MotionBrief("lookbook", ("ignored",), headlines=posters))
    assert chosen == posters


def test_headlines_and_taglines_reach_the_shots_and_skip_close_up_cards() -> None:
    regions = [_regions(), _regions(), _regions()]
    shots = lookbook(regions, ("Party Pink", "Glow", "Merry"), ("Chic", "Bright", "Cheer"))
    worded = [s for s in shots if s.caption]
    assert [s.caption for s in worded] == ["Party Pink", "Glow", "Merry"]
    assert [s.tagline for s in worded] == ["Chic", "Bright", "Cheer"]
    assert not any(s.card and s.caption for s in shots)


def test_make_video_passes_headlines_and_scene_words(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    def make_video(brand: str, url: str, brief: VideoBrief, animate: bool) -> str:
        seen["brief"] = brief
        return "asset"

    studio = SimpleNamespace(make_video=make_video)
    monkeypatch.setattr(tools, "_asset_out", lambda _s, a: {"asset": a})
    tools._make_video(
        studio,  # type: ignore[arg-type]
        {
            "brand": "ghumr",
            "product_url": "https://ghumr.in/product/x",
            "scenes": '[{"caption": "Red Anarkali", "seconds": 3, "headline": "Merry", '
            '"tagline": "Bright nights"}]',
            "headlines": "Party Pink | Playful, Festive & Chic\nChristmas Red",
        },
    )
    brief = seen["brief"]
    assert brief.headlines == (
        PosterLine("Party Pink", "Playful, Festive & Chic"),
        PosterLine("Christmas Red", ""),
    )
    assert (brief.scenes[0].headline, brief.scenes[0].tagline) == ("Merry", "Bright nights")


def test_mid_frames_come_out_of_a_video_with_ffmpeg(tmp_path: Path) -> None:
    if shutil.which("ffmpeg") is None:
        pytest.skip("ffmpeg is not installed here")
    video = tmp_path / "t.mp4"
    from aos.adapters.media.ffmpeg_tools import run

    run(
        "-f",
        "lavfi",
        "-i",
        "color=c=0x884422:s=216x384:d=2:r=10",
        "-pix_fmt",
        "yuv420p",
        str(video),
    )
    shots = [Shot(0, 1.0, (0, 0, 1, 1), (0, 0, 1, 1)), Shot(0, 1.0, (0, 0, 1, 1), (0, 0, 1, 1))]
    times = reel_check.mid_times(shots)
    assert times == [0.5, 1.5]
    frames = reel_check.extract_mid_frames(video, times, tmp_path / "frames")
    assert [f.name for f in frames] == ["mid-1.png", "mid-2.png"]
    assert all(f.is_file() and Image.open(f).size == (216, 384) for f in frames)


def test_the_canvas_is_the_reels_size() -> None:
    assert (WIDTH, HEIGHT) == SIZE
