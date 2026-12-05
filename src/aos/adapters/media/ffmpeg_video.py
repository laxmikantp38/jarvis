"""The template video pipeline: real MP4s from the product's own stills, no AI footage.

Vertical 1080x1920 by default. Each still gets a slow Ken Burns move and a quick
dip between pieces, the script is burned in as captions, the voiceover is
Magpie TTS, the brand end card closes it, and music is mixed under it when the
owner has put tracks in `[studio] music_folder` (with none, there is none).
It is always labelled `generator: template`: this is edited stills, and nothing
here ever claims otherwise.
"""

from __future__ import annotations

import logging
import random
from collections.abc import Callable, Sequence
from pathlib import Path

from aos.adapters.media.ffmpeg_editor import FfmpegEditor
from aos.adapters.media.ffmpeg_tools import run
from aos.domain.marketing.asset import TEMPLATE
from aos.ports.media import BrandKit, MediaError, Rendered, Speech, VideoBrief

log = logging.getLogger(__name__)

NAME = "template-ffmpeg"
TRACKS = {".mp3", ".wav", ".m4a", ".ogg", ".aac"}
MUSIC_VOLUME = 0.18
"""Under a voiceover, music at about a fifth of full volume stays out of its way."""


class TemplateVideo:
    """Implements VideoEditor, adding music and the honest label to the ffmpeg editor."""

    def __init__(
        self,
        speech: Speech | None = None,
        music_folder: Callable[[], Path | None] = lambda: None,
        choose: Callable[[Sequence[Path]], Path] = random.choice,
    ) -> None:
        self._editor = FfmpegEditor(speech)
        self._music_folder = music_folder
        self._choose = choose

    @property
    def name(self) -> str:
        return NAME

    def slideshow(self, brief: VideoBrief, kit: BrandKit, out: Path) -> Rendered:
        made = self._editor.slideshow(brief, kit, out)
        notes = list(made.notes)
        self._add_music(out, notes)
        return Rendered(out, NAME, "video/mp4", tuple(notes), generator=TEMPLATE)

    def finish(
        self, clips: tuple[Path, ...], brief: VideoBrief, kit: BrandKit, out: Path
    ) -> Rendered:
        made = self._editor.finish(clips, brief, kit, out)
        notes = list(made.notes)
        self._add_music(out, notes)
        return Rendered(out, NAME, "video/mp4", tuple(notes))

    def _add_music(self, video: Path, notes: list[str]) -> None:
        track = self._track()
        if track is None:
            return
        mixed = video.with_name(f"{video.stem}.music.mp4")
        graph = (
            f"[1:a]volume={MUSIC_VOLUME}[m];"
            "[0:a][m]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[a]"
        )
        try:
            run(
                "-i", str(video), "-stream_loop", "-1", "-i", str(track),
                "-filter_complex", graph, "-map", "0:v", "-map", "[a]",
                "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-shortest",
                "-movflags", "+faststart", str(mixed),
            )  # fmt: skip
            mixed.replace(video)
        except MediaError as failure:
            notes.append(f"music was skipped: {failure}")
        finally:
            mixed.unlink(missing_ok=True)

    def _track(self) -> Path | None:
        folder = self._music_folder()
        if folder is None or not folder.is_dir():
            return None
        tracks = sorted(p for p in folder.iterdir() if p.suffix.lower() in TRACKS and p.is_file())
        return self._choose(tracks) if tracks else None
