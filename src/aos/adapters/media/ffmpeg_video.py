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
from aos.adapters.media.ffmpeg_tools import duration, run
from aos.domain.marketing.asset import TEMPLATE
from aos.ports.media import BrandKit, MediaError, Rendered, Speech, VideoBrief

log = logging.getLogger(__name__)

NAME = "template-ffmpeg"
TRACKS = {".mp3", ".wav", ".m4a", ".ogg", ".aac", ".mp4"}
"""Audio files; an .mp4 counts when it holds audio (Meta Sound Collection downloads are .mp4)."""
NO_MUSIC = "none"
"""The brief's music value that asks for no track at all."""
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
        self._add_music(out, brief.music, notes)
        return Rendered(out, NAME, "video/mp4", tuple(notes), generator=TEMPLATE)

    def finish(
        self, clips: tuple[Path, ...], brief: VideoBrief, kit: BrandKit, out: Path
    ) -> Rendered:
        made = self._editor.finish(clips, brief, kit, out)
        notes = list(made.notes)
        self._add_music(out, brief.music, notes)
        return Rendered(out, NAME, "video/mp4", tuple(notes))

    def _add_music(self, video: Path, wanted: str, notes: list[str]) -> None:
        track = pick_track(self._music_folder(), wanted, self._choose, notes)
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


def music_tracks(folder: Path | None) -> list[Path]:
    """The audio files directly inside the music folder, by name."""
    if folder is None or not folder.is_dir():
        return []
    return sorted(p for p in folder.iterdir() if p.suffix.lower() in TRACKS and p.is_file())


def pick_track(
    folder: Path | None,
    wanted: str,
    choose: Callable[[Sequence[Path]], Path],
    notes: list[str],
) -> Path | None:
    """The named track, none for 'none', or a random one when empty or not in the folder."""
    if wanted.strip().lower() == NO_MUSIC:
        return None
    tracks = music_tracks(folder)
    if wanted.strip():
        named = [t for t in tracks if t.name == wanted.strip()]
        if named:
            return named[0]
        notes.append(
            f"the music track {wanted.strip()!r} is not in the library; a random one was used"
        )
    return choose(tracks) if tracks else None


def mix_local_mp3(video: Path, track: Path, out: Path,
                  start_seconds: float = 0.0, volume: float = 1.0) -> None:
    """Embed one exact local MP3 into a muted reel: the final, approvable file.

    Loops/trims the track to the video's exact duration, fades in/out, AAC audio,
    video stream copied. Raises MediaError on failure - never substitutes a track.
    """
    seconds = duration(video)
    fade_out = min(1.4, seconds / 2)
    graph = (
        f"[1:a]atrim=0:{seconds:.3f},asetpts=N/SR/TB,volume={volume:.3f},"
        f"afade=t=in:st=0:d=0.3,"
        f"afade=t=out:st={max(0.0, seconds - fade_out):.3f}:d={fade_out:.3f},"
        "aresample=44100[a]"
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    run(
        "-i", str(video), "-stream_loop", "-1", "-ss", f"{start_seconds:.3f}",
        "-i", str(track), "-filter_complex", graph, "-map", "0:v", "-map", "[a]",
        "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-t", f"{seconds:.3f}",
        "-shortest", "-movflags", "+faststart", str(out),
    )  # fmt: skip
