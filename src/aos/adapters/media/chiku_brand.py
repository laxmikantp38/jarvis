"""Brand a Chiku reel: the real GHUMR logo on top, the GHUMR end card last, the music mixed in.

The logo and end card are the brand kit's own files, only scaled, never redrawn. The logo
sits top-centre on a soft cream plate so the maroon mark stays readable on dark or red
frames, small enough to clear a headline the video already carries. The end card is held
for END_SECONDS on the brand cream, and the music runs under the whole reel.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

from aos.adapters.media.ffmpeg_video import duration, run

WIDTH, HEIGHT, FPS = 1080, 1920, 30
CREAM = (255, 253, 249)
LOGO_WIDTH = 260
"""About a quarter of the frame: the brand is clear without covering the shot."""
LOGO_TOP = 48
PLATE_PAD = (18, 10)
PLATE_ALPHA = 228
END_SECONDS = 2.0
END_CARD_WIDTH = 940


def logo_plate(logo: Path, out: Path) -> Path:
    """The logo scaled to LOGO_WIDTH on a rounded cream plate (RGBA PNG)."""
    mark = Image.open(logo).convert("RGBA")
    height = round(mark.height * LOGO_WIDTH / mark.width)
    mark = mark.resize((LOGO_WIDTH, height), Image.Resampling.LANCZOS)
    pad_x, pad_y = PLATE_PAD
    plate = Image.new("RGBA", (LOGO_WIDTH + 2 * pad_x, height + 2 * pad_y), (0, 0, 0, 0))
    ImageDraw.Draw(plate).rounded_rectangle(
        (0, 0, plate.width - 1, plate.height - 1), radius=22, fill=(*CREAM, PLATE_ALPHA))
    plate.alpha_composite(mark, (pad_x, pad_y))
    plate.save(out)
    return out


def brand_and_mix(  # noqa: PLR0913 - one reel's facts
    video: Path, track: Path, out: Path, start_seconds: float = 0.0, volume: float = 1.0,
    *, logo: Path, end_card: Path,
) -> None:
    """Muted reel -> 1080x1920 with the logo on top, the end card last and the track mixed in."""
    seconds = duration(video)
    total = seconds + END_SECONDS
    fade_out = min(1.4, total / 2)
    cream = "0x{:02X}{:02X}{:02X}".format(*CREAM)
    with tempfile.TemporaryDirectory() as work:
        plate = logo_plate(logo, Path(work) / "logo-plate.png")
        graph = (
            f"[0:v]scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=decrease,"
            f"pad={WIDTH}:{HEIGHT}:(ow-iw)/2:(oh-ih)/2:color={cream},"
            f"fps={FPS},setsar=1,format=yuv420p[shot];"
            f"[shot][2:v]overlay=(W-w)/2:{LOGO_TOP}:format=auto,format=yuv420p[branded];"
            f"color=c={cream}:s={WIDTH}x{HEIGHT}:r={FPS}:d={END_SECONDS:.3f}[bg];"
            f"[3:v]scale={END_CARD_WIDTH}:-2[card];"
            f"[bg][card]overlay=(W-w)/2:(H-h)/2:format=auto,setsar=1,format=yuv420p[end];"
            f"[branded][end]concat=n=2:v=1:a=0[v];"
            f"[1:a]atrim=0:{total:.3f},asetpts=N/SR/TB,volume={volume:.3f},"
            f"afade=t=in:st=0:d=0.3,afade=t=out:st={max(0.0, total - fade_out):.3f}:"
            f"d={fade_out:.3f},aresample=44100[a]"
        )
        out.parent.mkdir(parents=True, exist_ok=True)
        run(
            "-i", str(video), "-stream_loop", "-1", "-ss", f"{start_seconds:.3f}",
            "-i", str(track), "-i", str(plate), "-i", str(end_card),
            "-filter_complex", graph, "-map", "[v]", "-map", "[a]",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-threads", "2", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "160k", "-t", f"{total:.3f}",
            "-movflags", "+faststart", str(out),
        )  # fmt: skip
