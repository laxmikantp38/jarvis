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

from aos.adapters.media import reel_check, reel_layer, reel_layout, reel_text
from aos.adapters.media.motion_edit import poster_lines
from aos.adapters.media.motion_plan import HEIGHT, WIDTH, Shot, cover_view, lookbook
from aos.adapters.media.motion_regions import Regions, heuristic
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


def test_text_goes_in_the_free_area_and_not_over_the_face() -> None:
    regions, photo = _regions(), _photo((238, 228, 214))
    shot = _shot(regions)
    layer, placed = reel_layer.build(shot, photo, regions, KIT, person=True)
    seen = reel_layout.look(shot, photo, regions, person=True)
    assert placed.block is not None and placed.box is not None
    assert reel_check.covers(placed.box, seen.zones.head) == 0.0
    assert reel_check.covers(placed.box, seen.zones.body) < 0.2
    assert placed.anchor == "left"  # the model is on the right, the free side is the left
    assert placed.box[2] <= reel_layout.BUTTON_EDGE or placed.box[3] <= reel_layout.BUTTONS_FROM
    assert placed.box[3] <= reel_layout.BOTTOM_LIMIT  # out of the bottom 20 %
    assert layer.parts


def test_the_logo_keeps_clear_of_the_head() -> None:
    regions = _regions((300, 780))  # head at top-centre of the frame
    seen = reel_layout.look(
        _shot(regions), _photo((238, 228, 214), (300, 780)), regions, person=True
    )
    at, size, anchor = reel_layout._logo_spot(seen, (380, 136))
    box = (float(at[0]), float(at[1]), float(at[0] + size[0]), float(at[1] + size[1]))
    assert reel_check.covers(box, seen.zones.head) == 0.0
    assert anchor in {"left", "right", "centre"}


def test_ink_follows_the_light_behind_it() -> None:
    light = reel_layout.place(_look((235, 228, 215)), "Party Pink", "Festive & Chic")
    dark = reel_layout.place(_look((30, 14, 22)), "Party Pink", "Festive & Chic")
    assert light.ink == reel_layout.DARK_DEFAULT and not light.scrim
    assert dark.ink in {reel_layout.GOLD_DEFAULT, reel_layout.CREAM} and not dark.scrim
    assert light.contrast >= reel_layout.MIN_CONTRAST
    assert dark.contrast >= reel_layout.MIN_CONTRAST


def test_a_scrim_is_added_only_when_contrast_would_be_poor() -> None:
    middling = reel_layout.place(_look((125, 125, 125)), "Party Pink", "Festive & Chic")
    assert middling.scrim
    assert middling.contrast >= reel_layout.MIN_CONTRAST


def test_words_are_dropped_rather_than_laid_over_the_face(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(reel_layout, "HEIGHTS", (None,))
    regions = Regions(SIZE, (0.0, 0.0, 1080.0, 1920.0), (), found_by="vision")
    placed = reel_layout.place(
        reel_layout.look(_shot(regions), _photo((235, 228, 215), (0, 1080)), regions, person=True),
        "Party Pink",
        "Festive & Chic",
    )
    assert placed.block is None and placed.note.startswith("words dropped")


def test_the_rendered_words_are_readable_and_clear_of_the_face() -> None:
    regions, photo = _regions(), _photo((238, 228, 214))
    shot = _shot(regions)
    layer, placed = reel_layer.build(shot, photo, regions, KIT, person=True)
    frame = photo.convert("RGBA")
    layer.apply(frame, 40)  # every part has arrived by now
    assert placed.box is not None
    assert reel_check.measured_contrast(frame, placed.box, placed.ink) >= 4.5
    head = reel_layout.look(shot, photo, regions, person=True).zones.head
    assert reel_check.covers(placed.box, head) == 0.0


def test_the_words_arrive_in_turn() -> None:
    regions, photo = _regions(), _photo((238, 228, 214))
    layer, _ = reel_layer.build(_shot(regions), photo, regions, KIT, person=True)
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


def _look(colour: tuple[int, int, int]) -> reel_layout.Look:
    regions = _regions()
    return reel_layout.look(_shot(regions), Image.new("RGB", SIZE, colour), regions, person=True)


def test_the_canvas_is_the_reels_size() -> None:
    assert (WIDTH, HEIGHT) == SIZE
