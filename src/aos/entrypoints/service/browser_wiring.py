"""The browser.*, media.* and file-finder tools, and when the browser ones are held."""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path

from aos.adapters.browser import system_player
from aos.adapters.browser.ad_skipper import AdSkipper
from aos.adapters.browser.controls import PagePin
from aos.adapters.browser.media import media_tools
from aos.adapters.browser.own_browser import OwnPlayer, own_browser_tools
from aos.adapters.browser.own_networks import own_networks
from aos.adapters.browser.session import BrowserSession
from aos.adapters.browser.tools import browser_tools
from aos.adapters.browser.window import launch
from aos.adapters.execution.finder import finder_tools
from aos.adapters.system.settings import Settings
from aos.app.devices.orders import standby_hold
from aos.app.execution.browser_guard import AddressGuard
from aos.app.execution.executor import Executor
from aos.app.execution.screen_specs import ACTING
from aos.app.system.role import RoleKeeper
from aos.app.system.state import SystemState
from aos.common import paths
from aos.platforms import part
from aos.ports.execution import Tool

SWITCHED_OFF = "the system is switched off; turn it on first"


def screen_tools(settings: Settings, roots: tuple[Path, ...]) -> dict[str, Tool]:
    """Cheap to build: no browser library is imported and nothing starts until a call."""
    browser = settings.browser
    guard = AddressGuard(own=own_networks)
    profile = paths.data_dir(settings.environment) / "browser-profile"
    session = BrowserSession(
        lambda: launch(profile, guard, browser.channel), browser.idle_close_minutes * 60
    )
    found = [
        *browser_tools(session, guard, enabled=browser.enabled, engine=browser.search_engine),
        *(
            own_browser_tools(his_player(settings), enabled=browser.enabled)
            if system_player.available()
            else media_tools(session, guard, enabled=browser.enabled)
        ),
        *finder_tools(roots),
    ]
    return {tool.name: tool for tool in found}


def his_player(settings: Settings) -> OwnPlayer:
    """Songs play in the browser he uses himself, where this computer has media controls."""
    return OwnPlayer(
        system_player.SystemPlayer(),
        part("machine").shell_open,
        quiet=settings.computer.talk_volume,
        watch=AdSkipper(os.getpid(), settings.agent_name),
    )


def hold_screen(executor: Executor, role: RoleKeeper, switch: SystemState) -> None:
    """Held like publishing: not on a standby computer (except for an order from the main one),
    nor while switched off. Closing and
    reading stay. An approved click is also pinned to the page it was asked on."""

    def why() -> str | None:
        return SWITCHED_OFF if switch.paused else standby_hold(role)

    held: Callable[[], str | None] = why
    executor.holds.update(dict.fromkeys(ACTING, held))
    click = executor.tools.get("browser.click")
    if click is not None:
        executor.snapshots["browser.click"] = PagePin(click.session)  # type: ignore[attr-defined]
