"""The desktop.* tools over this OS's adapter, kept off the assistant's own windows."""

from __future__ import annotations

import os

from aos.adapters.desktop import desktop_for_platform, runs_this_service
from aos.app.execution.desktop_match import OwnWindows
from aos.app.execution.desktop_tools import desktop_tools
from aos.ports.execution import Tool


def desktop_tools_for(agent_name: str) -> dict[str, Tool]:
    """Cheap to build: the adapter loads nothing heavy until a tool is called."""
    own = OwnWindows(agent_name, frozenset({os.getpid()}), runs_this_service)
    return {tool.name: tool for tool in desktop_tools(desktop_for_platform(), own)}
