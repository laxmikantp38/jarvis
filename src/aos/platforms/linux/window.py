"""The app window's native touches; the window library does all of them here."""

from __future__ import annotations

from pathlib import Path
from typing import Any


def icon_for(png: Path, name: str) -> Path:
    del name
    return png


def dress(window: Any, icon: Path, name: str) -> None:
    del window, icon, name


def zoom(window: Any, factor: float) -> None:
    """Not offered by the window library here: the page stays at 100%."""
    del window, factor


def own_entry(name: str, shortcuts: list[Path]) -> None:
    del name, shortcuts


def gui_python(here: Path) -> Path:
    return here


def console_python(here: Path) -> Path:
    return here
