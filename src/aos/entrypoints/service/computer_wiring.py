"""The quick computer commands: one `ComputerControl`, shared by the app, chat and Telegram."""

from __future__ import annotations

from dataclasses import replace
from importlib.util import find_spec
from typing import TYPE_CHECKING

from aos.adapters.browser.media import has_player, silence
from aos.app.computer.commands import ComputerCommands
from aos.app.computer.control import ComputerControl, Switch
from aos.app.devices.orders import standby_hold
from aos.common import paths
from aos.domain.execution.approval import Request
from aos.entrypoints.service.browser_wiring import SWITCHED_OFF
from aos.entrypoints.service.device_wiring import with_devices
from aos.entrypoints.service.notify_wiring import TeamNotify
from aos.entrypoints.service.tool_wiring import tool_roots

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime

GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Open apps and arrange their windows", ("desktop.open", "desktop.window")),
    ("Browser: open, search, tabs, scroll", ("browser.open", "browser.search", "browser.tabs",
                                             "browser.go", "browser.scroll", "browser.close")),
    ("Music and video", ("media.play", "media.control")),
    ("Find files and disk space", ("files.find", "files.large", "files.usage")),
    ("System status", ("system.info",)),
    ("Screenshot", ("system.screenshot",)),
)  # fmt: skip


def capability_rows(runtime: Runtime) -> list[dict[str, object]]:
    registry, tools = runtime.executor.registry, runtime.executor.tools
    browser = runtime.settings.browser.enabled and find_spec("playwright") is not None
    rows: list[dict[str, object]] = []
    for label, names in GROUPS:
        wired = all(name in tools and registry.get(name).enabled for name in names)
        his_own = hasattr(tools.get(names[0]), "player")  # songs in the browser he uses
        needs_browser = names[0].startswith(("browser.", "media.")) and not his_own
        ready = wired and (browser or not needs_browser)
        note = ""
        if needs_browser and not browser:
            note = "browser control is off, or Playwright is not installed"
        elif not wired:
            note = "not available on this computer"
        rows.append({"label": label, "available": ready, "note": note})
    return rows


def with_computer(runtime: Runtime) -> Runtime:
    settings, executor = runtime.settings, runtime.executor
    session = getattr(executor.tools.get("browser.close"), "session", None)
    own = getattr(executor.tools.get("media.play"), "player", None)
    channels = TeamNotify(runtime.channels)

    def held() -> str | None:
        return SWITCHED_OFF if runtime.system.state.paused else standby_hold(runtime.role)

    def hush() -> str:
        window = silence(session) if session is not None else ""
        return (own.silence() if own else "") or window

    def ask_owner(request: Request) -> None:
        channels.approval(request.prompt(), (request.id,), ())

    control = ComputerControl(
        executor=executor,
        switch=Switch(
            paths.state_dir(settings.environment) / "computer.json", settings.computer.enabled
        ),
        held=held,
        player_open=own.is_open if own else lambda: session is not None and has_player(session),
        silence=hush,
        ask_owner=ask_owner,
        tell=lambda text: channels("approval", text, ()),
        talk_volume=settings.computer.talk_volume,
        folders=tuple(str(root) for root in tool_roots(settings)),
        capabilities=lambda: capability_rows(runtime),
    )
    executor.decisions.append(lambda request, granted: control.decided(request, granted=granted))
    runtime.system.on_emergency.append(control.stop)
    commands = ComputerCommands(control, settings.agent_name)
    ready = replace(runtime, computer=control, intake=replace(runtime.intake, computer=commands))
    return with_devices(ready)
