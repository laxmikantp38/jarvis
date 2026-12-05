"""Only one app window at a time: an OS lock on a file, and a nudge file to bring it forward.

The lock is the operating system's own (msvcrt on Windows, flock elsewhere), so it is
released when the process ends however it ends: a crash never leaves a stale lock behind.
A second launch cannot take the lock; it touches the nudge file, which the running window
notices and answers by coming to the front, and then it exits.
"""

from __future__ import annotations

import contextlib
import os
import sys
from pathlib import Path
from types import TracebackType
from typing import IO, Self


class AlreadyRunning(RuntimeError):
    """Another copy holds the lock."""


if sys.platform == "win32":
    import msvcrt

    def _try_lock(handle: IO[bytes]) -> bool:
        try:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True

    def _unlock(handle: IO[bytes]) -> None:
        with contextlib.suppress(OSError):
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)

else:
    import fcntl

    def _try_lock(handle: IO[bytes]) -> bool:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return False
        return True

    def _unlock(handle: IO[bytes]) -> None:
        with contextlib.suppress(OSError):
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


class SingleInstance:
    def __init__(self, folder: Path) -> None:
        self.lock_path = folder / "desktop-app.lock"
        self.nudge_path = folder / "desktop-app.focus"
        self._handle: IO[bytes] | None = None

    def __enter__(self) -> Self:
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        handle = self.lock_path.open("a+b")
        if not _try_lock(handle):
            handle.close()
            raise AlreadyRunning(str(self.lock_path))
        handle.seek(0)
        handle.truncate()
        handle.write(str(os.getpid()).encode())
        handle.flush()
        self._handle = handle
        with contextlib.suppress(OSError):
            self.nudge_path.unlink()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        handle, self._handle = self._handle, None
        if handle is None:
            return
        _unlock(handle)
        handle.close()

    def nudge(self) -> None:
        """Called by a second launch: ask the running copy to come forward."""
        self.nudge_path.parent.mkdir(parents=True, exist_ok=True)
        self.nudge_path.write_text(str(os.getpid()), encoding="utf-8")

    def nudged(self) -> bool:
        """Called by the running copy: True once per nudge."""
        if not self.nudge_path.exists():
            return False
        with contextlib.suppress(OSError):
            self.nudge_path.unlink()
        return True
