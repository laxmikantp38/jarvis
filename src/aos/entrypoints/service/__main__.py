"""`python -m aos.entrypoints.service`

Startup failure is surfaced to the user, not buried in a log file (FR-97).
"""

from __future__ import annotations

import sys

from aos.adapters.system.settings import load_settings
from aos.entrypoints.service.host import ServiceHost
from aos.platforms import part
from aos.ports.system.instance_lock import LockHeldError

EXIT_LOCK_HELD = 2
EXIT_STARTUP_FAILED = 3


def _make_output_safe() -> None:
    """A Windows console defaults to a codepage that cannot encode much.

    Without this an ordinary character in a project name or a note raises
    UnicodeEncodeError and takes the service down, which is an absurd way to
    lose a scheduler.
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")


def main() -> int:
    _make_output_safe()
    part("machine").prepare()
    try:
        settings = load_settings()
    except Exception as exc:
        print(f"\n  Could not start: configuration is invalid.\n  {exc}\n", file=sys.stderr)
        return EXIT_STARTUP_FAILED

    try:
        return ServiceHost(settings).run()
    except LockHeldError as exc:
        print(f"\n  Not starting: {exc}\n", file=sys.stderr)
        return EXIT_LOCK_HELD
    except Exception as exc:
        print(f"\n  Startup failed: {exc}\n", file=sys.stderr)
        return EXIT_STARTUP_FAILED


if __name__ == "__main__":
    raise SystemExit(main())
