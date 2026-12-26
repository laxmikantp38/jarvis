"""Small pieces macOS and Linux share, so neither folder repeats the other."""

from __future__ import annotations

import re
from pathlib import Path

RESTART_S = 30


def local_paths(text: str, root: Path, home: Path) -> str:
    """The example config's Windows folders as this computer's (used once, for a new config)."""
    projects = root.parent.as_posix()
    text = re.sub(r'(?m)^(assistant = )"D:/projects/[^"/]+"', rf'\1"{root.as_posix()}"', text)
    text = re.sub(r'"D:/projects(?=[/"])', f'"{projects}', text)
    return re.sub(r'"C:/Users/[^/"]+(?=[/"])', f'"{home.as_posix()}', text)


def keeper_script(root: Path, environment: str, boot_seconds: str, modified: str) -> str:
    """The shell loop that keeps the service running, the same rules as Windows' own keeper:
    start it, start it again 30 s after it ends, and stop for a quit or another running copy.

    `boot_seconds` and `modified` are the commands that differ: when the computer started, and
    when the quit flag was written.
    """
    return f"""#!/bin/sh
# Written by `python run.py --install-autostart`; run that again after moving the project.
cd "{root}" || exit 1
flag="{root}/data/{environment}/state/quit-requested"
if [ -f "$flag" ]; then
  # A quit from before this start of the computer is over; one from this session still counts.
  if [ "$({modified} "$flag")" -lt "$({boot_seconds})" ]; then rm -f "$flag"; else exit 0; fi
fi
stop=""
trap 'stop=1' TERM INT  # the service gets the same signal and is waited for
while :; do
  "{root}/.venv/bin/python" "{root}/run.py" --env {environment}
  code=$?
  if [ -n "$stop" ] || [ -f "$flag" ] || [ "$code" -eq 2 ]; then break; fi
  sleep {RESTART_S}
  if [ -n "$stop" ] || [ -f "$flag" ]; then break; fi
done
"""


def write_keeper(path: Path, script: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(script, encoding="utf-8")
    path.chmod(0o755)
