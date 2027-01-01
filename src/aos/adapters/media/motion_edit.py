"""The free motion edit: the product's own photos cut like a lookbook or a flat-lay reel.

No AI footage and no cost: crops of the real photos, each with a small camera move, quick
cuts between them, a caption on a few beats and the brand's end card. One music track from
`[studio] music_folder` is faded in and out under it when there is one; otherwise it is silent.
It is always labelled `motion-edit` - edited from product photos, never called AI footage.
"""

from __future__ import annotations

import logging
import random
from collections.abc import Callable, Sequence
from pathlib import Path

from aos.adapters.media import photo_clean, reel_layer
from aos.adapters.media.canvas import open_image
from aos.adapters.media.ffmpeg_editor import _end_frame, _workspace
from aos.adapters.media.ffmpeg_tools import duration, run
from aos.adapters.media.ffmpeg_video import pick_track
from aos.adapters.media.motion_frames import Prepared, prepare
from aos.adapters.media.motion_plan import FLASH, Shot, flatlay, lookbook, single, under
from aos.adapters.media.render_worker import render
from aos.adapters.media.motion_regions import FLATLAY, RegionFinder, Regions
from aos.adapters.media.reel_layout import Placement
from aos.domain.marketing.asset import MOTION_EDIT
from aos.ports.media import (
    BrandKit,
    MediaError,
    MotionBrief,
    PosterLine,
    Rendered,
    Speech,
    VideoBrief,
    Vision,
)

log = logging.getLogger(__name__)

NAME = "motion-edit"
MAX_PHOTOS = 5
MAX_BEATS = 3
"""Shots that carry words; the others show only the logo."""
END_SECONDS = 1.9
NO_MODEL = (
    "poster-warning: no photo of this product shows a model; choose another product if the reel "
    "needs one"
)
MUSIC_IN, MUSIC_OUT = 0.6, 1.4
VOICE_MUSIC = 0.18
"""Under a voiceover, music at about a fifth of full volume stays out of its way."""


class MotionEdit:
    """Implements MotionEditor with Pillow for the frames and ffmpeg for the file."""

    def __init__(
        self,
        vision: Vision | None = None,
        speech: Speech | None = None,
        music_folder: Callable[[], Path | None] = lambda: None,
        choose: Callable[[Sequence[Path]], Path] = random.choice,
    ) -> None:
        self._regions = RegionFinder(vision)
        self._speech = speech
        self._music_folder = music_folder
        self._choose = choose

    @property
    def name(self) -> str:
        return NAME

    def edit(
        self, stills: tuple[Path, ...], brief: MotionBrief, kit: BrandKit, out: Path
    ) -> Rendered:
        usable = [s for s in stills[:MAX_PHOTOS] if s.is_file()]
        if not usable:
            msg = "there is no product photo to edit"
            raise MediaError(msg)
        cleaned = [
            photo_clean.clean(open_image(s), self._regions.regions(s, brief.style)) for s in usable
        ]
        kept = photo_clean.usable([r for _, r in cleaned])
        photos, regions = [cleaned[i][0] for i in kept], [cleaned[i][1] for i in kept]
        recipe = flatlay if brief.style == FLATLAY else lookbook
        lines = poster_lines(brief)
        shots = recipe(
            regions, tuple(line.headline for line in lines), tuple(line.tagline for line in lines)
        )
        notes: list[str] = (
            []
            if any(r.found_by == "vision" for r in regions)
            else ["crops placed by fixed proportions (no vision answer)"]
        )
        if brief.style != FLATLAY and not any(r.person for r in regions):
            notes.append(NO_MODEL)
        with _workspace(out) as work:
            ready = []
            for shot in shots:
                layer, placed = reel_layer.build(shot, kit)
                notes += poster_notes(shot, placed, kit)
                below = under(shot, regions[shot.photo], placed.header)
                ready.append(prepare(below, photos[shot.photo], layer))
            ready.append(_end_card(brief, kit, work))
            silent = work / "picture.mp4"
            render(ready, silent)
            self._sound(silent, brief, out, notes)
        return Rendered(
            out, NAME, "video/mp4", tuple(dict.fromkeys(notes)), generator=MOTION_EDIT
        )

    def clip(self, still: Path, style: str, seconds: float, out: Path) -> Path:
        photo = open_image(still)
        regions = self._regions.regions(still, style)
        ready = [prepare(s, photo, None) for s in single(regions, seconds)]
        out.parent.mkdir(parents=True, exist_ok=True)
        render(ready, out)
        return out

    def plan(self, stills: tuple[Path, ...], style: str) -> list[Regions]:
        """Where the person and details are in each photo (cached beside each photo)."""
        return [self._regions.regions(s, style) for s in stills[:MAX_PHOTOS] if s.is_file()]

    # --- sound ---------------------------------------------------------------------------

    def _sound(self, silent: Path, brief: MotionBrief, out: Path, notes: list[str]) -> None:
        seconds = duration(silent)
        track = pick_track(self._music_folder(), brief.music, self._choose, notes)
        voice = self._voice(brief, silent.parent, notes)
        out.parent.mkdir(parents=True, exist_ok=True)
        tail = ("-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(out))
        if voice is None and track is None:
            run(
                "-i", str(silent), "-f", "lavfi",
                "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
                "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-t", f"{seconds:.3f}", *tail,
            )  # fmt: skip
            return
        fade = (
            f"afade=t=in:st=0:d={MUSIC_IN},"
            f"afade=t=out:st={max(0.0, seconds - MUSIC_OUT):.3f}:d={MUSIC_OUT}"
        )
        if voice is None:
            assert track is not None  # noqa: S101 - one of the two is there
            graph = f"[1:a]atrim=0:{seconds:.3f},asetpts=N/SR/TB,{fade},aresample=44100[a]"
            inputs: tuple[str, ...] = ("-i", str(silent), "-stream_loop", "-1", "-i", str(track))
        elif track is None:
            graph = f"[1:a]apad,atrim=0:{seconds:.3f},aresample=44100[a]"
            inputs = ("-i", str(silent), "-i", str(voice))
        else:
            graph = (
                f"[1:a]apad,atrim=0:{seconds:.3f},aresample=44100[v];"
                f"[2:a]volume={VOICE_MUSIC},atrim=0:{seconds:.3f},asetpts=N/SR/TB,{fade},"
                "aresample=44100[m];"
                "[v][m]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[a]"
            )
            inputs = ("-i", str(silent), "-i", str(voice), "-stream_loop", "-1", "-i", str(track))
        try:
            run(
                *inputs, "-filter_complex", graph, "-map", "0:v", "-map", "[a]",
                "-c:v", "copy", "-t", f"{seconds:.3f}", *tail,
            )  # fmt: skip
        except MediaError as failure:
            notes.append(f"the sound was skipped: {failure}")
            run(
                "-i", str(silent), "-f", "lavfi",
                "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
                "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-t", f"{seconds:.3f}", *tail,
            )  # fmt: skip

    def _voice(self, brief: MotionBrief, work: Path, notes: list[str]) -> Path | None:
        if not brief.voiceover.strip():
            return None
        if self._speech is None:
            notes.append("voiceover written but no voice provider; it has music or silence")
            return None
        try:
            return self._speech.speak(brief.voiceover, work / "voice.wav", brief.voice)
        except MediaError as failure:
            notes.append(f"voiceover failed: {failure}")
            return None


def poster_notes(shot: Shot, placed: Placement, kit: BrandKit) -> list[str]:
    """What QA reads back from the asset's notes: the logo, the words, any layout warning."""
    notes = [f"poster-logo: {'yes' if kit.logo is not None and kit.logo.is_file() else 'no'}"]
    if shot.caption and placed.block is not None:
        notes.append(f"poster-text: {shot.caption} | {shot.tagline}".rstrip(" |"))
    if placed.note:
        notes.append(f"poster-warning: {placed.note} ({shot.caption})")
    return notes


def poster_lines(brief: MotionBrief) -> tuple[PosterLine, ...]:
    """The words per beat: the poster lines, or the plain captions as headlines (at most three)."""
    lines = brief.headlines or tuple(PosterLine(c) for c in brief.captions)
    return tuple(line for line in lines if line.headline.strip())[:MAX_BEATS]


def _end_card(brief: MotionBrief, kit: BrandKit, work: Path) -> Prepared:
    card = _end_frame(VideoBrief("", (), end_card_text=brief.end_card_text), kit, work / "end.png")
    photo = open_image(card)
    whole = (0.0, 0.0, float(photo.width), float(photo.height))
    inner = (photo.width * 0.05, photo.height * 0.05, photo.width * 0.95, photo.height * 0.95)
    # The card settles in from a little closer than it ends: the logo arrives, it is not a still.
    return prepare(Shot(0, END_SECONDS, inner, whole, into=FLASH), photo, None)
