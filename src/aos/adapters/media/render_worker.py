"""Drawing a reel's frames in a process of its own, so the service's own threads stay free.

`render` writes the prepared shots to a scratch file and runs this module on it; the process
draws every frame and feeds ffmpeg. It has the lowest priority and is suspended while the owner
is talking (`workhold`), then goes on with the next frame.
"""

from __future__ import annotations

import pickle
import subprocess
import sys
import tempfile
from pathlib import Path

from aos.adapters.media.ffmpeg_tools import encode
from aos.adapters.media.motion_frames import FPS, Prepared, frames
from aos.adapters.media.motion_plan import HEIGHT, WIDTH
from aos.common.workhold import run_heavy
from aos.ports.media import MediaError

RENDER_SECONDS = 1200


def render(ready: list[Prepared], out: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="aos-render-") as folder:
        job = Path(folder) / "shots.pickle"
        job.write_bytes(pickle.dumps(ready, pickle.HIGHEST_PROTOCOL))
        command = [sys.executable, "-m", __name__, str(job), str(out)]
        try:
            done = run_heavy(command, RENDER_SECONDS, "drawing a reel")
        except subprocess.TimeoutExpired as failure:
            msg = f"drawing the reel took longer than {RENDER_SECONDS}s"
            raise MediaError(msg) from failure
    if done.returncode != 0:
        tail = "\n".join(done.stderr.strip().splitlines()[-4:])
        msg = f"the reel could not be drawn: {tail or f'exit {done.returncode}'}"
        raise MediaError(msg)


def main(job: str, out: str) -> int:
    # Only ever our own file, written a moment ago into a private scratch folder by `render`.
    ready = pickle.loads(Path(job).read_bytes())  # noqa: S301
    encode(frames(ready), (WIDTH, HEIGHT), FPS, Path(out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:3]))
