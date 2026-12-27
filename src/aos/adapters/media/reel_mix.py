"""A Muse reel, checked and given music: ffmpeg only, nothing is ever sent from here.

`reel_facts` reads what is in a file (a video stream, how long, sound or none, the codec, the
shape) and refuses a file that cannot be decoded. `add_music` writes a new file with the track
mixed in (fades, steady loudness, the video stream copied when it is H.264) and proves the result
is not silent. The owner's source file is only ever read.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from aos.adapters.media.ffmpeg_tools import banner, binary, call, duration, mean_volume, run
from aos.ports.media import MediaError

MIN_SECONDS = 5.0
MAX_SECONDS = 90.0
SILENT_DB = -60.0
"""A mean volume at or below this is silence."""
_SIZE = re.compile(r", (\d{2,5})x(\d{2,5})")
_CODEC = re.compile(r"Video: (\w+)")
VERTICAL = 9 / 16


@dataclass(frozen=True, slots=True)
class ReelFacts:
    width: int
    height: int
    seconds: float
    has_audio: bool
    codec: str

    @property
    def vertical(self) -> bool:
        """About 9:16 (Reels and Shorts need it); anything else is warned about, not changed."""
        return abs(self.width / self.height - VERTICAL) < 0.03


def reel_facts(path: Path) -> ReelFacts:
    """What the file holds; MediaError says why it is not a usable reel."""
    text = banner(path)
    found = _SIZE.search(text) if "Video:" in text else None
    if found is None:
        msg = "no video stream in the file"
        raise MediaError(msg)
    seconds = duration(path)
    if not MIN_SECONDS <= seconds <= MAX_SECONDS:
        msg = f"the reel is {seconds:.0f} s; it must be {MIN_SECONDS:.0f} to {MAX_SECONDS:.0f} s"
        raise MediaError(msg)
    _decodes(path)
    codec = _CODEC.search(text)
    return ReelFacts(
        int(found.group(1)),
        int(found.group(2)),
        seconds,
        "Audio:" in text,
        codec.group(1) if codec else "",
    )


def _decodes(path: Path) -> None:
    result = call([binary(), "-v", "error", "-i", str(path), "-map", "0:v:0", "-f", "null", "-"])
    if result.returncode != 0 or result.stderr.strip():
        first = (result.stderr.strip().splitlines() or ["cannot be decoded"])[0]
        msg = f"the video is damaged: {first[:160]}"
        raise MediaError(msg)


def add_music(  # noqa: PLR0913 - one mix and its few choices
    video: Path,
    facts: ReelFacts,
    track: Path,
    out: Path,
    *,
    keep_original_audio: bool = False,
    volume: float = 0.85,
) -> list[str]:
    """Write `out`: the reel with the track under it. Returns notes about what was done."""
    seconds = facts.seconds
    fade_out = min(1.4, seconds / 2)
    music = (
        f"[1:a]atrim=0:{seconds:.3f},asetpts=N/SR/TB,loudnorm=I=-16:TP=-1.5:LRA=11,"
        f"volume={volume:.2f},afade=t=in:st=0:d=0.3,"
        f"afade=t=out:st={max(0.0, seconds - fade_out):.3f}:d={fade_out:.3f},aresample=44100"
    )
    mixing = keep_original_audio and facts.has_audio
    graph = (
        f"{music}[m];[0:a]aresample=44100[o];"
        "[o][m]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[a]"
        if mixing
        else f"{music}[a]"
    )
    copy = facts.codec == "h264"
    notes = ["the video stream was copied as it is" if copy else "the video was re-encoded to H.264"]
    notes.append("the original sound was kept under the music" if mixing else "no original sound")
    codec = ["-c:v", "copy"] if copy else [
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-threads", "2", "-pix_fmt", "yuv420p",
    ]  # fmt: skip
    out.parent.mkdir(parents=True, exist_ok=True)
    run(
        "-i", str(video), "-stream_loop", "-1", "-i", str(track),
        "-filter_complex", graph, "-map", "0:v:0", "-map", "[a]", *codec,
        "-c:a", "aac", "-b:a", "160k", "-t", f"{seconds:.3f}", "-shortest",
        "-movflags", "+faststart", str(out),
    )  # fmt: skip
    loud = mean_volume(out)
    if loud is None or loud <= SILENT_DB:
        out.unlink(missing_ok=True)
        msg = "the mixed reel came out silent; the track was not added"
        raise MediaError(msg)
    if abs(duration(out) - seconds) > 0.6:
        out.unlink(missing_ok=True)
        msg = "the mixed reel has the wrong length"
        raise MediaError(msg)
    notes.append(f"mean volume {loud:.1f} dB")
    return notes
