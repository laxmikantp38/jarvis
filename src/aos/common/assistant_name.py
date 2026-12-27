"""What the assistant is called on this computer, and how its Telegram messages are signed.

The names live in `assistant-names.toml`, one for each system; `ASSISTANT_NAME` in the environment
or `.env` wins. Standard library only: the login start-up reads it before any dependency exists.
"""

from __future__ import annotations

import os
import re
import sys
import tomllib
from functools import lru_cache
from pathlib import Path

ENV = "ASSISTANT_NAME"
FILE = "assistant-names.toml"
NEUTRAL = "Assistant"
LONGEST = 30
SYSTEMS = {"darwin": "mac", "win32": "windows"}
MARK = ":- "

ROOT = Path(__file__).resolve().parents[3]


@lru_cache(maxsize=4)
def _known(root: Path) -> dict[str, dict[str, str]]:
    try:
        return tomllib.loads((root / FILE).read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return {}


def from_env_file(root: Path, wanted: str = ENV) -> str:
    try:
        lines = (root / ".env").read_text(encoding="utf-8").splitlines()
    except OSError:
        return ""
    for line in lines:
        key, found, value = line.partition("=")
        if found and key.strip() == wanted:
            return value.strip().strip("\"'")
    return ""


def assistant_name(root: Path = ROOT, platform: str = sys.platform) -> str:
    """The override, else this system's own name, else a neutral word."""
    own = _known(root).get(SYSTEMS.get(platform, ""), {}).get("name", "")
    name = os.environ.get(ENV, "").strip() or from_env_file(root) or own or NEUTRAL
    return " ".join(name.split())[:LONGEST]


def meaning_of(name: str, root: Path = ROOT) -> str:
    """What the name stands for, when it is one of the known ones."""
    for entry in _known(root).values():
        if entry.get("name", "").casefold() == name.casefold():
            return entry.get("meaning", "")
    return ""


def signed(name: str, text: str) -> str:
    """`text` as this computer sends it on Telegram: the name first, once."""
    prefix = f"{name}{MARK}"
    return text if text.startswith(prefix) else f"{prefix}{text}"


def unsigned(name: str, text: str, root: Path = ROOT) -> str:
    """`text` without the name in front, this computer's or the other one's (he quotes both)."""
    names = {name, *(e.get("name", "") for e in _known(root).values())} - {""}
    either = "|".join(re.escape(n) for n in sorted(names))
    return re.sub(rf"^(?:{either}){MARK.rstrip()}\s*", "", text, count=1)
