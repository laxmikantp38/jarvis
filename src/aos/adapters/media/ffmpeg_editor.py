"""Local finishing with ffmpeg: stills or clips into a branded vertical video.

Every scene is encoded on its own with identical settings and the pieces are
joined by the concat demuxer with a stream copy, which is the join that never
drifts out of sync. A still's own ends dip through black for a fifth of a second,
so the pieces change with a quick fade rather than a bare cut. Captions and the logo are drawn by
Pillow into a transparent overlay so the type matches the static posts and no
font path ever has to survive ffmpeg's filter escaping.
"""

from __future__ import annotations

import contextlib
import logging
import tempfile
from collections.abc import Iterator
from pathlib import Path

from PIL import Image, ImageDraw

from aos.adapters.media.canvas import (
    SANS_BOLD,
    cover,
    fit,
    line_height,
    load_logo,
    open_image,
    paste_round,
    rgb,
    site_host,
    width_of,
)
from aos.adapters.media.compositor import render_card
from aos.adapters.media.ffmpeg_tools import duration, run
from aos.ports.media import BrandKit, MediaError, Rendered, Speech, VideoBrief

log = logging.getLogger(__name__)

NAME = "local-ffmpeg"
WIDTH, HEIGHT, FPS = 1080, 1920, 30
END_CARD_SECONDS = 2.5
# Reels and Shorts lay their own UI over these bands; captions stay out of them.
TOP_SAFE, BOTTOM_SAFE = round(HEIGHT * 0.12), round(HEIGHT * 0.18)
ZOOM = 0.12
DIP_SECONDS = 0.2
ENCODE = (
    *("-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-threads", "2", "-pix_fmt", "yuv420p"),
    *("-r", str(FPS), "-video_track_timescale", "15360"),
)


class FfmpegEditor:
    """Implements VideoEditor with the ffmpeg binary that ships in imageio-ffmpeg."""

    def __init__(self, speech: Speech | None = None) -> None:
        self._speech = speech

    @property
    def name(self) -> str:
        return NAME

    def slideshow(self, brief: VideoBrief, kit: BrandKit, out: Path) -> Rendered:
        """Stills with a slow Ken Burns move, captions, logo, end card, sound."""
        if not brief.scenes:
            msg = f"{brief.title!r} has no scenes to show"
            raise MediaError(msg)
        notes: list[str] = []
        with _workspace(out) as work:
            segments: list[Path] = []
            for index, scene in enumerate(brief.scenes):
                caption = scene.caption
                still = scene.image
                if still is None or not still.is_file():
                    notes.append(f"scene {index + 1} had no image; used a branded card")
                    still = render_card(
                        [scene.caption], kit, (WIDTH, HEIGHT), work / f"c{index}.png"
                    )
                    caption = ""
                overlay = _overlay(caption, kit, work / f"o{index}.png")
                segments.append(self._still(still, overlay, scene.seconds, index, work))
            seconds = sum(scene.seconds for scene in brief.scenes)
            return self._assemble(segments, seconds, (brief, kit), out, notes)

    def finish(
        self, clips: tuple[Path, ...], brief: VideoBrief, kit: BrandKit, out: Path
    ) -> Rendered:
        """Generated clips made uniform, captioned, branded and joined."""
        if not clips:
            msg = f"{brief.title!r} has no clips to finish"
            raise MediaError(msg)
        notes: list[str] = []
        captions = [scene.caption for scene in brief.scenes]
        if len(captions) != len(clips):
            # A caption on the wrong shot is worse than none.
            notes.append(f"{len(clips)} clips but {len(captions)} scenes; captions left off")
            captions = [""] * len(clips)
        with _workspace(out) as work:
            segments = [
                self._clip(clip, _overlay(caption, kit, work / f"o{index}.png"), index, work)
                for index, (clip, caption) in enumerate(zip(clips, captions, strict=True))
            ]
            seconds = sum(duration(segment) for segment in segments)
            return self._assemble(segments, seconds, (brief, kit), out, notes)

    # --- segments --------------------------------------------------------------

    def _still(self, image: Path, overlay: Path, seconds: float, index: int, work: Path) -> Path:
        frames = max(1, round(seconds * FPS))
        # Twice the output size, so zoompan's whole-pixel steps are half as visible.
        source = work / f"s{index}.png"
        cover(open_image(image), (WIDTH * 2, HEIGHT * 2), 0.15).save(source)
        if index % 2 == 0:
            zoom, x = f"1+{ZOOM}*on/{frames}", "(iw-iw/zoom)/2"
        else:
            zoom, x = f"1+{ZOOM}", f"(iw-iw/zoom)*on/{frames}"
        move = (
            f"zoompan=z='{zoom}':x='{x}':y='(ih-ih/zoom)*0.3'"
            f":d={frames}:s={WIDTH}x{HEIGHT}:fps={FPS}"
        )
        dips = _dips(frames / FPS, first=index == 0)
        graph = f"[0:v]{move},setsar=1[bg];[bg][1:v]overlay=0:0,format=yuv420p{dips}[v]"
        target = work / f"seg{index:03d}.mp4"
        run(
            "-i", str(source), "-i", str(overlay), "-filter_complex", graph, "-map", "[v]",
            "-frames:v", str(frames), "-an", *ENCODE, str(target),
        )  # fmt: skip
        return target

    def _clip(self, clip: Path, overlay: Path, index: int, work: Path) -> Path:
        fill = (
            f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase,"
            f"crop={WIDTH}:{HEIGHT},fps={FPS},setsar=1"
        )
        graph = f"[0:v]{fill}[bg];[bg][1:v]overlay=0:0:eof_action=repeat,format=yuv420p[v]"
        target = work / f"seg{index:03d}.mp4"
        run(
            "-i", str(clip), "-i", str(overlay), "-filter_complex", graph, "-map", "[v]",
            "-an", *ENCODE, str(target),
        )  # fmt: skip
        return target

    def _end_card(self, brief: VideoBrief, kit: BrandKit, work: Path) -> Path:
        frame = _end_frame(brief, kit, work / "end.png")
        target = work / "seg999.mp4"
        run(
            "-loop", "1", "-framerate", str(FPS), "-t", str(END_CARD_SECONDS), "-i", str(frame),
            "-vf", "setsar=1,format=yuv420p", "-an", *ENCODE, str(target),
        )  # fmt: skip
        return target

    # --- assembly --------------------------------------------------------------

    def _assemble(
        self,
        segments: list[Path],
        seconds: float,
        job: tuple[VideoBrief, BrandKit],
        out: Path,
        notes: list[str],
    ) -> Rendered:
        brief, kit = job
        work = segments[0].parent
        segments = [*segments, self._end_card(brief, kit, work)]
        seconds += END_CARD_SECONDS
        listing = work / "parts.txt"
        listing.write_text(
            "".join(f"file '{_concat_path(segment)}'\n" for segment in segments), "utf-8"
        )
        joined = work / "joined.mp4"
        run("-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy", str(joined))
        out.parent.mkdir(parents=True, exist_ok=True)
        voice = self._voiceover(brief, work, notes)
        if voice is None:
            run(
                "-i", str(joined), "-f", "lavfi",
                "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
                "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "128k",
                "-t", f"{seconds:.3f}", "-movflags", "+faststart", str(out),
            )  # fmt: skip
        else:
            self._mux_voice(joined, voice, seconds, out)
        return Rendered(out, NAME, "video/mp4", tuple(notes))

    def _voiceover(self, brief: VideoBrief, work: Path, notes: list[str]) -> Path | None:
        if not brief.voiceover.strip():
            return None
        if self._speech is None:
            notes.append("voiceover written but no voice provider; the video is silent")
            return None
        try:
            return self._speech.speak(brief.voiceover, work / "voice.wav", brief.voice)
        except MediaError as failure:
            notes.append(f"voiceover failed, the video is silent: {failure}")
            return None

    def _mux_voice(self, joined: Path, voice: Path, seconds: float, out: Path) -> None:
        """Hold the end card for as long as the voice needs, then stop with it."""
        total = max(seconds, duration(voice) + 0.4)
        graph = (
            f"[0:v]tpad=stop_mode=clone:stop_duration={total - seconds:.3f}[v];"
            "[1:a]apad,aresample=44100[a]"
        )
        run(
            "-i", str(joined), "-i", str(voice), "-filter_complex", graph,
            "-map", "[v]", "-map", "[a]", *ENCODE, "-c:a", "aac", "-b:a", "160k",
            "-t", f"{total:.3f}", "-movflags", "+faststart", str(out),
        )  # fmt: skip


@contextlib.contextmanager
def _workspace(out: Path) -> Iterator[Path]:
    """A scratch folder beside the output, removed however the edit ends."""
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix=".edit-", dir=out.parent, ignore_cleanup_errors=True
    ) as folder:
        yield Path(folder)


def _dips(seconds: float, *, first: bool) -> str:
    """Filters that fade a still in from black and out to black; the first one only fades out."""
    fade = min(DIP_SECONDS, seconds / 3)
    out = f",fade=t=out:st={seconds - fade:.3f}:d={fade:.3f}"
    return out if first else f",fade=t=in:st=0:d={fade:.3f}{out}"


def _concat_path(path: Path) -> str:
    return path.resolve().as_posix().replace("'", "'\\''")


def _overlay(caption: str, kit: BrandKit, out: Path) -> Path:
    """A transparent frame: the caption in a dark box, the logo on a paper chip."""
    frame = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    logo = load_logo(kit.logo, (190, 64))
    if logo is not None:
        chip = (WIDTH - logo.width - 40 - 44, TOP_SAFE, WIDTH - 44, TOP_SAFE + logo.height + 28)
        paste_round(frame, chip, 18, rgb(kit.background), 225)
        frame.alpha_composite(logo, (chip[0] + 20, chip[1] + 14))
    if caption.strip():
        _caption(frame, caption.strip())
    frame.save(out)
    return out


def _caption(frame: Image.Image, caption: str) -> None:
    face, lines = fit(caption, SANS_BOLD, (74, 46), WIDTH - 220, 4)
    pitch = round(line_height(face) * 1.18)
    box_w = max(width_of(line, face) for line in lines) + 96
    box_h = pitch * len(lines) + 64
    bottom = HEIGHT - BOTTOM_SAFE - 40
    top = max(TOP_SAFE + 120, bottom - box_h)
    left = (WIDTH - box_w) // 2
    paste_round(frame, (left, top, left + box_w, top + box_h), 30, (12, 12, 12), 178)
    draw = ImageDraw.Draw(frame)
    for index, line in enumerate(lines):
        centre = (WIDTH // 2, top + 32 + index * pitch + pitch // 2)
        draw.text(centre, line, font=face, fill=(255, 255, 255), anchor="mm")


def _end_frame(brief: VideoBrief, kit: BrandKit, out: Path) -> Path:
    if kit.end_card is None or not kit.end_card.is_file():
        lines = [brief.end_card_text or site_host(kit.site), kit.tagline]
        return render_card([line for line in lines if line], kit, (WIDTH, HEIGHT), out)
    page = Image.new("RGBA", (WIDTH, HEIGHT), (*rgb(kit.background), 255))
    card = load_logo(kit.end_card, (WIDTH - 160, round(HEIGHT * 0.5)))
    if card is not None:
        page.alpha_composite(
            card, ((WIDTH - card.width) // 2, round(HEIGHT * 0.44) - card.height // 2)
        )
    if brief.end_card_text:
        face, lines = fit(brief.end_card_text, SANS_BOLD, (56, 36), WIDTH - 200, 2)
        draw = ImageDraw.Draw(page)
        y = round(HEIGHT * 0.44) + (card.height // 2 if card else 0) + 90
        for line in lines:
            draw.text((WIDTH // 2, y), line, font=face, fill=rgb(kit.primary), anchor="ma")
            y += round(line_height(face) * 1.3)
    page.convert("RGB").save(out)
    return out
