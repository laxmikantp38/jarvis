"""The company the team works for, from `company.toml`; the owner may rename it at any time."""

from __future__ import annotations

import logging
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

FILE = "company.toml"
LONGEST = 40
ROOT = Path(__file__).resolve().parents[3]


@dataclass(frozen=True, slots=True)
class Company:
    name: str = ""
    tagline: str = ""
    logo: str = ""
    """The first part of the mark's file names; empty when there is none."""


def company(root: Path = ROOT) -> Company:
    """Read on each use, so a new name shows without a restart. No usable file means no name."""
    try:
        raw = tomllib.loads((root / FILE).read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as failure:
        log.warning("%s could not be read: %s", FILE, failure)
        return Company()
    logo = _words(raw.get("logo"))
    safe = logo if re.fullmatch(r"[\w-]+", logo) else ""
    return Company(_words(raw.get("name")), _words(raw.get("tagline")), safe)


def _words(value: object) -> str:
    return " ".join(value.split())[:LONGEST] if isinstance(value, str) else ""
