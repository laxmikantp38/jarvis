"""The desktop family of the catalogue: apps and windows by name, and typing or clicking in them.

Kept apart from `catalogue.py` only for its length. Opening, arranging and reading are L0;
typing and clicking are L1; a click on a control that sends, pays, buys, deletes or submits is
raised to L2 by its inputs, so it waits for his tap every time. So is anything to do with a
terminal or another program that runs commands (`launch_guard.py`).
"""

from __future__ import annotations

from aos.app.execution.launch_guard import is_risky_app, is_risky_press, is_risky_typing
from aos.domain.execution.permission import Level
from aos.domain.execution.registry import ToolSpec

_APP = (
    "app is the app's name as he says it (Excel, Chrome, Notepad). Never the assistant's own "
    "window. Every result has status: done (read back from the system), unverified (asked, "
    "but the system does not show it yet) or a failure; say done only for done."
)


def _spec(
    name: str, capability: str, effects: str, level: Level, *inputs: str, **extra: object
) -> ToolSpec:
    mine = {"reads_untrusted_content": False, "idempotent": True, **extra}
    return ToolSpec(name, capability, effects, level, inputs=inputs, **mine)  # type: ignore[arg-type]


DESKTOP = (
    _spec(
        "desktop.apps",
        "list the installed apps matching a name",
        "none",
        Level.OBSERVE,
        optional=("query",),
        guidance="query is part of an app name; empty lists every app found.",
    ),
    _spec(
        "desktop.open",
        "open an installed app by its name and check its window appeared",
        "the app starts and its window opens on his screen",
        Level.OBSERVE,
        "app",
        raises=is_risky_app,
        guidance=(
            f"{_APP} status ambiguous lists the matches: ask him which, then open the full "
            "name. Not installed fails with close matches. For URLs and files use system.open. "
            "A terminal, script host, interpreter or installer needs his approval."
        ),
    ),
    _spec(
        "desktop.window",
        "minimise, maximise, restore, focus, snap or move an app's window, or close it",
        "the window changes; close asks the app to close as its close button would",
        Level.OBSERVE,
        "app",
        "action",
        optional=("monitor",),
        guidance=(
            f"{_APP} action: minimise, maximise, restore, focus, snap_left, snap_right, "
            "move_monitor or close. monitor (for move_monitor) is the screen number from 1; "
            "empty moves it to the next screen. close never kills the app: status save_prompt "
            "means it asks to save, so stop and tell him; force-ending stays with system.kill."
        ),
    ),
    _spec(
        "desktop.read",
        "read the visible text of an app's main window",
        "none",
        Level.OBSERVE,
        "app",
        reads_untrusted_content=True,
        guidance=f"{_APP} Up to 4,000 characters. Use it to check what an action did.",
    ),
    _spec(
        "desktop.type",
        "type text into an app's window with simulated keystrokes",
        "the text is typed wherever the cursor is in that app",
        Level.SAFE,
        "app",
        "text",
        raises=is_risky_typing,
        guidance=(
            f"{_APP} The app is brought to the front first; nothing is typed if it cannot be. "
            "A new line presses Enter. Into a terminal, Explorer or the Run box it needs his "
            "approval."
        ),
    ),
    _spec(
        "desktop.click",
        "click a named button, menu item or link inside an app",
        "whatever that control does in the app",
        Level.SAFE,
        "app",
        "control",
        reads_untrusted_content=True,
        raises=is_risky_press,
        guidance=(
            f"{_APP} control is the control's visible name or label (Save, File, OK); never "
            "coordinates. A missing control fails with the visible ones. A click on send, pay, "
            "buy, purchase, delete, remove, submit, confirm or place order needs his approval."
        ),
    ),
)
