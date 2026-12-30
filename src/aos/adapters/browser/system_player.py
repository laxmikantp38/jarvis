"""What plays in his own browser, seen and steered through Windows' media controls.

The same controls as the keyboard's play and pause keys: the player's title and whether it is
playing, pause, next, previous; the loudness is the browser's own in the volume mixer. Nothing is
attached to his browser and nothing in it is read but that. `available` says whether this computer
has them.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from importlib.util import find_spec
from typing import Any

PLAYING = 4
"""GlobalSystemMediaTransportControlsSessionPlaybackStatus.PLAYING"""
MOVES = {
    "pause": "try_pause_async",
    "resume": "try_play_async",
    "next": "try_skip_next_async",
    "previous": "try_skip_previous_async",
}


def available() -> bool:
    try:
        return all(find_spec(n) is not None for n in ("winrt.windows.media.control", "pycaw"))
    except ImportError:
        return False


@dataclass(frozen=True, slots=True)
class Playing:
    app: str
    title: str
    artist: str
    playing: bool


class SystemPlayer:
    """Each call stands alone, so any thread may make it."""

    def all(self) -> list[Playing]:
        return self._ask(self._all)

    def do(self, app: str, move: str) -> bool:
        """pause, resume, next or previous; False when that program has no player now."""

        async def act(manager: Any) -> bool:
            for session in manager.get_sessions():
                if session.source_app_user_model_id == app:
                    return bool(await getattr(session, MOVES[move])())
            return False

        return self._ask(act)

    def loudness(self, app: str) -> tuple[int, bool] | None:
        """(0-100, muted) of the program in the mixer; None when it has made no sound yet."""
        found = self._mixer(app)
        if not found:
            return None
        return round(found[0].GetMasterVolume() * 100), bool(found[0].GetMute())

    def set_loudness(self, app: str, percent: int) -> None:
        for volume in self._mixer(app):
            volume.SetMasterVolume(percent / 100, None)

    def set_muted(self, app: str, muted: bool) -> None:
        for volume in self._mixer(app):
            volume.SetMute(int(muted), None)

    @staticmethod
    async def _all(manager: Any) -> list[Playing]:
        found = []
        for session in manager.get_sessions():
            about = await session.try_get_media_properties_async()
            status = int(session.get_playback_info().playback_status)
            app = str(session.source_app_user_model_id)
            found.append(Playing(app, about.title or "", about.artist or "", status == PLAYING))
        return found

    @staticmethod
    def _ask[T](job: Callable[[Any], Coroutine[Any, Any, T]]) -> T:
        from winrt.windows.media.control import (  # noqa: PLC0415 - Windows only, on first use
            GlobalSystemMediaTransportControlsSessionManager as Manager,
        )

        async def run() -> T:
            return await job(await Manager.request_async())

        return asyncio.run(run())

    @staticmethod
    def _mixer(app: str) -> list[Any]:
        import comtypes  # noqa: PLC0415
        from pycaw.pycaw import AudioUtilities  # noqa: PLC0415

        begin: Any = comtypes.CoInitialize
        begin()
        name = app.lower()
        return [
            s.SimpleAudioVolume
            for s in AudioUtilities.GetAllSessions()
            if s.Process and s.Process.name().lower().removesuffix(".exe") in name
        ]
