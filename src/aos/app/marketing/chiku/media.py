"""The exact file the owner will approve: the muted reel as sent, or with a local track mixed in.

`reel-muted.mp4` is never touched; the mix is written next to it as `reel-final.mp4`. The plan
(the pick, why, the settings, the digests) is written into the job's state BEFORE the mix starts, so
a crash mid-mix resumes with the same track, and a restart with the final file present reuses it
without mixing again. The finished file must not be silent.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from aos.app.marketing.chiku.files import Job, save_state, sha256, state_of
from aos.app.marketing.chiku.jobspec import MAX_REEL_BYTES, BlockedError, Music, Spec
from aos.app.marketing.chiku.tracks import (
    inside,
    pick_random,
    relative_of,
    resolve_exact,
)

Mixer = Callable[[Path, Path, Path, float, float], None]
"""(muted video, the track, final out, start_seconds, volume) -> mixed MP4. ffmpeg in the
composition root; tests give a fake."""
Volume = Callable[[Path], float | None]
"""A file's mean loudness in dB, None when it has no audio at all."""
SILENT_DB = -60.0


@dataclass
class ReelMaker:
    music_folder: Path | None = None
    """[studio] music_folder: the ONLY place local tracks come from."""
    mixer: Mixer | None = None
    volume: Volume | None = None

    def final_for(  # noqa: PLR0913 - one reel's facts
        self, folder: Path, job: Job, spec: Spec, *,
        version: int = 1, exclude: frozenset[str] = frozenset(), fresh: bool = False,
    ) -> Path:
        """The reel to approve. `fresh` ignores any earlier mix and makes a new one (reshuffle)."""
        music = spec.music
        source = folder / "reel-muted.mp4"
        if music is None:
            return source
        final = folder / "reel-final.mp4"
        state = state_of(job)
        recorded = state.get("music") if isinstance(state.get("music"), dict) else {}
        if not fresh and final.is_file() and recorded:
            self._reuse(music, recorded, source, final)
            return final
        if not fresh and final.is_file():
            raise BlockedError("reel-final.mp4 already exists for this job but no matching "
                               "music plan is recorded; send a new job id for changed media")
        track = self._choose(music, spec.job_id, version, exclude)
        plan = _plan(music, track, spec.job_id, version, source)
        state = {**state, "music": plan}
        save_state(folder, job, state)
        self._mix(source, track, final, music)
        state = {**state, "music": {**plan, "final_sha256": sha256(final)}}
        save_state(folder, job, state)
        return final

    def _choose(self, music: Music, job_id: str, version: int, exclude: frozenset[str]) -> Path:
        if music.random:
            pick = pick_random(self.music_folder, job_id, music, exclude,
                               salt="" if version <= 1 else f"#v{version}")
            music.chosen_track, music.reason = pick.relative, pick.reason
            music.candidates, music.matched = pick.candidates, pick.matched
            return pick.track
        track = resolve_exact(self.music_folder, music.track)
        music.chosen_track = relative_of(self.music_folder, track)
        music.reason = "exact track named in the job"
        return track

    def _mix(self, source: Path, track: Path, final: Path, music: Music) -> None:
        if self.mixer is None:
            raise BlockedError("local music requested but no ffmpeg mixer is wired in; "
                               "nothing was imported or published")
        staging = final.with_name(f"{final.stem}.part{final.suffix}")  # ffmpeg needs the .mp4
        staging.unlink(missing_ok=True)
        try:
            self.mixer(source, track, staging, music.start_seconds, music.volume)
            _check(staging, track, self.volume)
        except BlockedError:
            staging.unlink(missing_ok=True)
            raise
        except Exception as failure:
            staging.unlink(missing_ok=True)
            raise BlockedError(
                f"mixing {track.name!r} into the reel failed: {failure}") from failure
        staging.replace(final)

    def _reuse(self, music: Music, recorded: dict[str, Any], source: Path, final: Path) -> None:
        """A restart with the final file present: only the recorded plan, nothing re-picked."""
        same = (
            recorded.get("mode", "local_mp3") == music.mode
            and recorded.get("type", "") == music.type
            and recorded.get("mood", "") == music.mood
            and recorded.get("category", "") == music.category
            and list(recorded.get("keywords") or []) == list(music.keywords)
            and recorded.get("start_seconds") == music.start_seconds
            and recorded.get("volume") == music.volume
            and (music.random or recorded.get("track") in {music.track, f"{music.track}.mp3"})
        )
        relative = str(recorded.get("track_path") or recorded.get("track") or "")
        track = inside(self.music_folder, relative)
        if (not same or track is None
                or recorded.get("source_sha256") != sha256(source)
                or recorded.get("track_sha256") != sha256(track)
                or recorded.get("final_sha256") not in (None, sha256(final))):
            raise BlockedError(
                "reel-final.mp4 already exists for this job but the video, track or music "
                "settings changed; send a new job id for changed media")
        adopt(music, recorded)


def adopt(music: Music, plan: dict[str, Any]) -> None:
    """Take the pick already recorded for the job (a restart never picks again)."""
    music.chosen_track = str(plan.get("track_path") or plan.get("track") or "")
    music.reason = str(plan.get("reason") or plan.get("selection_reason") or "")
    music.candidates = int(plan.get("candidates") or 0)
    music.matched = int(plan.get("matched") or 0)
    music.title = music.title or str(plan.get("title") or "")
    music.artist = music.artist or str(plan.get("artist") or "")


def _check(staging: Path, track: Path, volume: Volume | None) -> None:
    if not staging.is_file() or staging.stat().st_size == 0:
        raise BlockedError(f"mixing {track.name!r} produced no final reel")
    if staging.stat().st_size > MAX_REEL_BYTES:
        raise BlockedError("final reel with music is over 49 MB, so Telegram could not show "
                           "the exact reel on the approval card")
    if volume is not None:
        loudness = volume(staging)
        if loudness is None or loudness <= SILENT_DB:
            raise BlockedError(f"the final reel with {track.name!r} is silent "
                               f"(mean volume {loudness} dB); it was not offered for approval")


def _plan(
    music: Music, track: Path, job_id: str, version: int, source: Path
) -> dict[str, Any]:
    return {
        "mode": music.mode, "track": track.name,
        "track_path": music.chosen_track, "title": music.title, "artist": music.artist,
        "type": music.type, "mood": music.mood, "category": music.category,
        "keywords": list(music.keywords),
        "reason": music.reason, "candidates": music.candidates, "matched": music.matched,
        "seed": (f"job_id:{job_id}" + (f"#v{version}" if version > 1 else ""))
        if music.random else "",
        "version": version,
        "start_seconds": music.start_seconds, "volume": music.volume,
        "source_sha256": sha256(source), "track_sha256": sha256(track),
    }
