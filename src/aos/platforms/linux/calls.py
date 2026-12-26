"""Telegram calls: the call library runs here directly."""

from __future__ import annotations

import importlib
from collections.abc import Callable
from typing import Any


def library() -> Callable[[str], Any]:
    return importlib.import_module
