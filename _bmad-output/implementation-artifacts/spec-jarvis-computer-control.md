---
title: 'Jarvis: control apps and windows by name, and type or click inside apps, with read-back and approvals for risky steps'
type: 'feature'
created: '2026-12-06'
status: 'in-progress'
baseline_commit: '1a3a235ca5df25e7bda421449ca956cb3e4eb621'
route: 'dispatch'
review_loop_iteration: 0
context:
  - 'D:\projects\jarvis\_bmad-output\planning-artifacts\prds\prd-jarvis-intelligence-platform-2026-12-05.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The owner wants the assistant to "handle any app as per the command" (2026-12-06). Today the CEO has `system.open`, `system.kill`, `system.processes`, `system.powershell`, `system.screenshot`, `system.clipboard`, `system.notify` and `system.power`. It cannot do any of these:
- open an installed app by its name ("open Excel");
- control a window by app name (minimise, maximise, restore, snap, focus, move to another monitor, close);
- type into or click a named control inside an app.

**Approach:** A `desktop.*` tool family for the CEO (and Mona for opening apps), implemented per OS behind one small port.
1. **`desktop.apps(query)`** (L0) lists installed apps matching a name: Windows Start-menu shortcuts and the registry App Paths; Linux `.desktop` files; macOS `/Applications`.
2. **`desktop.open(app)`** (L0) opens the best match. It reads back that a new process or window for that app appeared within 5 s. It returns `status=done` (verified), `unverified` (launched but no window seen) or `failed`.
3. **`desktop.window(app, action, [monitor])`** (L0): actions minimise | maximise | restore | focus | snap_left | snap_right | move_monitor | close.
   - It acts on that app's own windows, never the assistant's own window.
   - It reads back the resulting state from the system.
   - `close` asks the window to close gracefully. It never kills the process; force-kill stays with `system.kill` at its existing level.
4. **`desktop.type(app, text)`** (L1) focuses the app's window and types the text with simulated keystrokes.
5. **`desktop.click(app, control)`** (L1) clicks a named control found through the accessibility tree on Windows (UI Automation, via `pywinauto` if installed; otherwise "unsupported here"). It matches by the control's name or label, never by guessed coordinates.
   - Clicks whose control name means sending, paying, buying, deleting or submitting (send, pay, buy, purchase, delete, remove, submit, confirm, place order) are raised to L2 and need the owner's approval.
6. **`desktop.read(app)`** (L0) returns the visible text of the app's main window through the accessibility tree (capped), so the assistant can verify what happened.

Owner decisions (2026-12-06): the assistant should control apps on command. The recommendation accepted: it runs as the normal user, not admin, with approvals for risky steps.

## Boundaries & Constraints

**Always:**
- **Light:** no background watcher. Tools run only when called. Heavy libraries (pywinauto, pygetwindow) are imported lazily; a missing library gives `status=failed` naming what to install.
- **OS support:** Windows full; Linux via `wmctrl`/`xdotool` if present (else `status=failed` with the install hint); macOS via `osascript` for open, focus, close and minimise, with type and click "unsupported here" unless accessibility permission is granted (documented).
- **Read-back:** every action reads the result back from the system. Report `done` only when verified, else `unverified`.
- **Never act on the assistant's own windows** (the app window title and process) or on the Jarvis service process.
- **Levels and approvals:** `desktop.apps`, `open`, `window` and `read` are L0; `type` and `click` are L1; risky clicks are L2. `close` of an app with unsaved work: if the app shows a save prompt, report it and stop. Never press "Don't save".
- **Logging:** every call is logged through the executor (`tool.ran`). Typed text is summarised, not logged in full, if it is longer than 80 characters.

**Never:**
- No admin elevation. No keylogging or reading other apps' input. No coordinate guessing. No change to `system.*` levels.
- No git commits. Never write the assistant's name in source.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Open | "open Excel" | Excel launched; window seen → done | Not installed: lists close matches |
| Ambiguous | "open Code" (VS Code, Claude Code…) | Lists the matches; asks which | — |
| Minimise | "minimise Chrome" | Chrome's windows minimised; read back | Not running: says so |
| Snap | "snap Notepad left" | Snapped; read back | — |
| Monitor | "move Spotify to second monitor" | Moved | One monitor: says so |
| Close | "close Spotify" | Graceful close; read back closed | Save prompt: reports and stops |
| Type | "in Notepad type hello" | Focused and typed; read back the text | — |
| Click | "click Save in Notepad" | Clicked by name; read back | Control not found: lists the visible controls |
| Risky click | "click Send in Outlook" | L2 approval first | — |
| Own window | "minimise Jarvis" | Refused: own window | — |

</frozen-after-approval>

## Code Map

- New port `src/aos/ports/desktop.py`. Adapters `src/aos/adapters/desktop/{windows.py,linux.py,macos.py}`, chosen by platform.
- New tools `src/aos/app/execution/desktop_tools.py`. Register specs in their own catalogue module (`catalogue.py` is near 488 lines; add a `desktop_specs.py` the way `routine_specs.py` was done). Wire them in the tool wiring, `team_tools_wiring.py` or a new `desktop_wiring.py`.
- `src/aos/domain/team/members.py`: add `desktop.` to the chief, and `desktop.apps` / `desktop.open` to Mona. Work strings stay. Check the persona tests.
- Tests: pure logic (matching app names, risky-click detection, read-back verdicts) with a fake adapter. The Windows adapter's logic is tested by monkeypatching the low-level calls. No real windows are opened in tests.

## Tasks & Acceptance

**Execution:**
- [ ] port, adapters (Windows full; Linux and macOS best effort), tools, specs, wiring, member tools.
- [ ] tests; full pytest, ruff, mypy.
- [ ] Live: I (the orchestrator) try "open Notepad", "type hello", "minimise Notepad" and "close Notepad".

**Acceptance Criteria:**
- Given "Jarvis, open Notepad and type hello", then Notepad opens, "hello" appears (read back), and the reply says done.
- Given "click Send in Outlook", then an approval is requested before any click.

## Implementation Notes

- Risky clicks: `ToolSpec` gained `raises` (inputs -> bool) and `level_for(inputs)`; the executor (run, request, record) and the agent loop use the per-call level, so `desktop.click` on send/pay/buy/... is L2 while the tool stays L1. No `system.*` level changed.
- Windows adapter needs nothing installed for apps, windows and typing (Win32 via ctypes, Start menu + App Paths, Store apps via `Get-StartApps` only when nothing else matches). Click and read need `pywinauto` (imported lazily via importlib; missing -> `status=failed` with the pip line). pywinauto is not installed in the venv yet, so `desktop.type` reads back as `unverified` until it is.
- Own window: the service pid, any Python process running `aos`, and windows titled exactly with the agent name (or "<name> - <browser>").
- All desktop tools are `idempotent=True` (like `system.open`) so "open Notepad" can be asked twice.

## Spec Change Log

## Review Triage Log

## Verification

**Commands:**
- `.venv\Scripts\python.exe -m pytest -q`, `ruff check src tests`, `mypy src`: expected clean
