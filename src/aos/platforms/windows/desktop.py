"""Windows desktop control: Win32 through ctypes for windows and typing, UI Automation for inside.

Windows and keystrokes need nothing installed: they go through user32 directly. Clicking and
reading a control go through UI Automation via pywinauto, loaded only when first used; without
it those two fail with the install line. It runs as the normal user, never elevated, so it
cannot reach an app running as administrator, and says so through the read-back.

The low-level calls are small methods (`_hwnds`, `_title`, `_show`...) so the logic above them
can be tested with the calls replaced, without a screen.
"""

from __future__ import annotations

import ctypes
import importlib
import logging
import os
from ctypes import wintypes
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import psutil  # type: ignore[import-untyped,unused-ignore]

from aos.platforms.process import SHORT_TIMEOUT_SECONDS
from aos.platforms.windows.machine import run_script as run_powershell
from aos.platforms.windows.win32_parts import (
    INPUT_KEYBOARD,
    KEYEVENTF_KEYUP,
    VK_MENU,
    _Input,
    _KeybdInput,
    _keys,
    _MonitorInfo,
    _name_of,
    _press,
    _Rect,
    _same,
    _text_of,
    _type_of,
    _win32,
    is_elevated,
)
from aos.ports.desktop import (
    MAXIMISED,
    MINIMISED,
    NORMAL,
    ControlNotFound,
    DesktopUnavailable,
    InstalledApp,
    Monitor,
    Window,
)

log = logging.getLogger(__name__)

PYWINAUTO_HINT = (
    "clicking and reading inside apps needs pywinauto: .venv\\Scripts\\python.exe -m pip "
    "install pywinauto"
)

SW_MAXIMIZE, SW_MINIMIZE, SW_RESTORE = 3, 6, 9
WM_CLOSE = 0x0010
GW_OWNER = 4
GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x80
SWP_NOZORDER, SWP_NOACTIVATE = 0x0004, 0x0010
MONITORINFOF_PRIMARY = 1
DWMWA_CLOAKED = 14
DIALOG_CLASS = "#32770"

_SHELL_CLASSES = frozenset({"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"})
_CLICKABLE = frozenset(
    {"Button", "MenuItem", "Hyperlink", "TabItem", "ListItem", "CheckBox", "RadioButton",
     "SplitButton", "TreeItem", "MenuBar", "ComboBox"}
)  # fmt: skip
_SHORTCUTS = (".lnk", ".url", ".appref-ms")
_APP_PATHS = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths"
_START_APPS = 'Get-StartApps | ForEach-Object { "$($_.Name)`t$($_.AppID)" }'


def start_menu_dirs() -> list[Path]:
    found = []
    for base in (os.environ.get("PROGRAMDATA", ""), os.environ.get("APPDATA", "")):
        if base:
            found.append(Path(base) / "Microsoft" / "Windows" / "Start Menu" / "Programs")
    return found


@dataclass
class WindowsDesktop:
    start_menus: list[Path] = field(default_factory=start_menu_dirs)

    # --- apps -------------------------------------------------------------

    def installed(self, query: str) -> list[InstalledApp]:
        found = [*self._shortcuts(), *self._app_paths()]
        words = query.lower().split()
        if words and not any(all(w in app.name.lower() for w in words) for app in found):
            found += self._store_apps()  # Store apps (Calculator...) cost a PowerShell call
        return found

    def _shortcuts(self) -> list[InstalledApp]:
        found = []
        for root in self.start_menus:
            if not root.is_dir():
                continue
            for path in root.rglob("*"):
                if path.suffix.lower() in _SHORTCUTS and "uninstall" not in path.stem.lower():
                    found.append(InstalledApp(path.stem, str(path), "start-menu"))
        return found

    def _app_paths(self) -> list[InstalledApp]:
        winreg = importlib.import_module("winreg")  # Windows only

        found = []
        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                key = winreg.OpenKey(hive, _APP_PATHS)
            except OSError:
                continue
            with key:
                for index in range(winreg.QueryInfoKey(key)[0]):
                    exe = winreg.EnumKey(key, index)
                    try:
                        target = str(winreg.QueryValue(key, exe)).strip('"')
                    except OSError:
                        continue
                    if target:
                        found.append(InstalledApp(Path(exe).stem, target, "app-paths"))
        return found

    def _store_apps(self) -> list[InstalledApp]:
        result = run_powershell(_START_APPS, timeout=SHORT_TIMEOUT_SECONDS)
        if not result.ok:
            return []
        found = []
        for line in result.outputs.get("stdout", "").splitlines():
            name, _, app_id = line.partition("\t")
            if name.strip() and app_id.strip():
                target = f"shell:AppsFolder\\{app_id.strip()}"
                found.append(InstalledApp(name.strip(), target, "store"))
        return found

    def launch(self, app: InstalledApp) -> None:
        os.startfile(app.target)  # type: ignore[attr-defined,unused-ignore]  # noqa: S606

    def processes(self) -> set[int]:
        return set(psutil.pids())

    # --- windows ------------------------------------------------------------

    def windows(self) -> list[Window]:
        front = self._foreground()
        found = []
        for hwnd in self._hwnds():
            if not self._app_window(hwnd):
                continue
            pid = self._pid(hwnd)
            found.append(
                Window(
                    handle=hwnd,
                    title=self._title(hwnd),
                    pid=pid,
                    process=self._process_name(pid),
                    state=self._state(hwnd),
                    rect=self._rect(hwnd),
                    focused=hwnd == front,
                    elevated=self._elevated(pid),
                )
            )
        return found

    def _app_window(self, hwnd: int) -> bool:
        return (
            self._visible(hwnd)
            and bool(self._title(hwnd))
            and not self._owner(hwnd)
            and self._class(hwnd) not in _SHELL_CLASSES
            and not self._tool_window(hwnd)
            and not self._cloaked(hwnd)
        )

    def monitors(self) -> list[Monitor]:
        return self._monitors()

    def act(self, window: Window, action: str, target: Monitor | None = None) -> None:
        hwnd = window.handle
        if action == "minimise":
            self._show(hwnd, SW_MINIMIZE)
        elif action == "maximise":
            self._show(hwnd, SW_MAXIMIZE)
        elif action == "restore":
            self._show(hwnd, SW_RESTORE)
        elif action == "focus":
            self._focus(hwnd, window.state)
        elif action == "close":
            self._post_close(hwnd)
        elif action in ("snap_left", "snap_right") and target is not None:
            self._snap(window, target, action.removeprefix("snap_"))
        elif action == "move_monitor" and target is not None:
            self._move(window, target)
        else:
            msg = f"cannot {action} here"
            raise DesktopUnavailable(msg)

    def _snap(self, window: Window, screen: Monitor, side: str) -> None:
        if window.state != NORMAL:
            self._show(window.handle, SW_RESTORE)
        half = screen.width // 2
        left = screen.left if side == "left" else screen.right - half
        self._place(window.handle, (left, screen.top, left + half, screen.bottom))

    def _move(self, window: Window, screen: Monitor) -> None:
        was = window.state
        if was != NORMAL:
            self._show(window.handle, SW_RESTORE)
        left, top, right, bottom = self._rect(window.handle)
        width = min(right - left, screen.width)
        height = min(bottom - top, screen.bottom - screen.top)
        x = screen.left + max(0, (screen.width - width) // 2)
        y = screen.top + max(0, (screen.bottom - screen.top - height) // 2)
        self._place(window.handle, (x, y, x + width, y + height))
        if was == MAXIMISED:
            self._show(window.handle, SW_MAXIMIZE)

    def _focus(self, hwnd: int, state: str) -> None:
        if state == MINIMISED:
            self._show(hwnd, SW_RESTORE)
        if self._set_foreground(hwnd):
            return
        # Windows keeps a background process from stealing focus; a tap of Alt lifts that.
        self._send([(VK_MENU, 0, 0), (VK_MENU, 0, KEYEVENTF_KEYUP)])
        self._set_foreground(hwnd)

    def save_prompt(self, window: Window) -> str | None:
        for hwnd in self._hwnds():
            if hwnd == window.handle or not self._visible(hwnd) or self._pid(hwnd) != window.pid:
                continue
            title = self._title(hwnd)
            if self._class(hwnd) == DIALOG_CLASS or "save" in title.lower():
                return title or "a dialog"
        return None

    def type_text(self, window: Window, text: str) -> None:
        if self._foreground() != window.handle:
            msg = "the window is not in front; nothing was typed"
            raise RuntimeError(msg)
        self._send(_keys(text))

    # --- inside the window (UI Automation) -------------------------------------

    def _uia(self, window: Window) -> Any:
        try:
            pywinauto = importlib.import_module("pywinauto")
        except ImportError as missing:
            raise DesktopUnavailable(PYWINAUTO_HINT) from missing
        return pywinauto.Desktop(backend="uia").window(handle=window.handle).wrapper_object()

    def click(self, window: Window, control: str) -> str:
        wanted = control.strip().casefold()
        named = [(c, _name_of(c)) for c in self._uia(window).descendants()]
        clickable = [(c, n) for c, n in named if n and _type_of(c) in _CLICKABLE]
        for pool in (clickable, named):
            for exact in (True, False):
                hit = next(((c, n) for c, n in pool if n and _same(n, wanted, exact=exact)), None)
                if hit is not None:
                    _press(hit[0])
                    return hit[1]
        visible = tuple(dict.fromkeys(n for _, n in clickable))
        raise ControlNotFound(control, visible)

    def read(self, window: Window, limit: int) -> str:
        texts: list[str] = []
        for element in self._uia(window).descendants():
            text = _text_of(element)
            if text and text not in texts:
                texts.append(text)
            if sum(len(t) for t in texts) > limit:
                break
        return "\n".join(texts)[:limit]

    # --- low-level calls ----------------------------------------------------

    def _hwnds(self) -> list[int]:
        user32, _, _ = _win32()
        found: list[int] = []

        def each(hwnd: Any, _data: Any) -> bool:
            found.append(int(hwnd or 0))
            return True

        proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(each)  # type: ignore[attr-defined,unused-ignore]
        user32.EnumWindows(proc, 0)
        return found

    def _title(self, hwnd: int) -> str:
        user32, _, _ = _win32()
        size = user32.GetWindowTextLengthW(wintypes.HWND(hwnd))
        buffer = ctypes.create_unicode_buffer(size + 1)
        user32.GetWindowTextW(wintypes.HWND(hwnd), buffer, size + 1)
        return buffer.value

    def _class(self, hwnd: int) -> str:
        user32, _, _ = _win32()
        buffer = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(wintypes.HWND(hwnd), buffer, 256)
        return buffer.value

    def _visible(self, hwnd: int) -> bool:
        user32, _, _ = _win32()
        return bool(user32.IsWindowVisible(wintypes.HWND(hwnd)))

    def _owner(self, hwnd: int) -> int:
        user32, _, _ = _win32()
        user32.GetWindow.restype = wintypes.HWND
        return int(user32.GetWindow(wintypes.HWND(hwnd), GW_OWNER) or 0)

    def _tool_window(self, hwnd: int) -> bool:
        user32, _, _ = _win32()
        return bool(user32.GetWindowLongW(wintypes.HWND(hwnd), GWL_EXSTYLE) & WS_EX_TOOLWINDOW)

    def _cloaked(self, hwnd: int) -> bool:
        """Hidden Store app frames and windows on other virtual desktops."""
        _, _, dwmapi = _win32()
        value = wintypes.DWORD(0)
        size = ctypes.sizeof(value)
        failed = dwmapi.DwmGetWindowAttribute(
            wintypes.HWND(hwnd), DWMWA_CLOAKED, ctypes.byref(value), size
        )
        if failed:
            return False
        return bool(value.value)

    def _pid(self, hwnd: int) -> int:
        user32, _, _ = _win32()
        pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
        return int(pid.value)

    def _process_name(self, pid: int) -> str:
        try:
            return str(psutil.Process(pid).name())
        except (psutil.Error, OSError):
            return ""

    def _elevated(self, pid: int) -> bool:
        return is_elevated(pid)

    def _state(self, hwnd: int) -> str:
        user32, _, _ = _win32()
        if user32.IsIconic(wintypes.HWND(hwnd)):
            return MINIMISED
        return MAXIMISED if user32.IsZoomed(wintypes.HWND(hwnd)) else NORMAL

    def _rect(self, hwnd: int) -> tuple[int, int, int, int]:
        user32, _, _ = _win32()
        rect = _Rect()
        user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(rect))
        return rect.left, rect.top, rect.right, rect.bottom

    def _foreground(self) -> int:
        user32, _, _ = _win32()
        user32.GetForegroundWindow.restype = wintypes.HWND
        return int(user32.GetForegroundWindow() or 0)

    def _set_foreground(self, hwnd: int) -> bool:
        user32, _, _ = _win32()
        return bool(user32.SetForegroundWindow(wintypes.HWND(hwnd)))

    def _show(self, hwnd: int, command: int) -> None:
        user32, _, _ = _win32()
        user32.ShowWindow(wintypes.HWND(hwnd), command)

    def _post_close(self, hwnd: int) -> None:
        user32, _, _ = _win32()
        if not user32.PostMessageW(wintypes.HWND(hwnd), WM_CLOSE, 0, 0):
            msg = "the window did not take the close request"
            raise OSError(msg)

    def _place(self, hwnd: int, rect: tuple[int, int, int, int]) -> None:
        user32, _, _ = _win32()
        left, top, right, bottom = rect
        flags = SWP_NOZORDER | SWP_NOACTIVATE
        user32.SetWindowPos(wintypes.HWND(hwnd), None, left, top, right - left, bottom - top, flags)

    def _monitors(self) -> list[Monitor]:
        user32, _, _ = _win32()
        found: list[tuple[bool, Monitor]] = []

        def each(handle: Any, _dc: Any, _rect: Any, _data: Any) -> bool:
            info = _MonitorInfo()
            info.cbSize = ctypes.sizeof(_MonitorInfo)
            if user32.GetMonitorInfoW(handle, ctypes.byref(info)):
                work = info.rcWork
                primary = bool(info.dwFlags & MONITORINFOF_PRIMARY)
                found.append((primary, Monitor(work.left, work.top, work.right, work.bottom)))
            return True

        proc = ctypes.WINFUNCTYPE(  # type: ignore[attr-defined,unused-ignore]
            wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(_Rect), wintypes.LPARAM
        )(each)
        user32.EnumDisplayMonitors(None, None, proc, 0)
        found.sort(key=lambda pair: (not pair[0], pair[1].left, pair[1].top))
        return [screen for _, screen in found]

    def _send(self, events: list[tuple[int, int, int]]) -> None:
        user32, _, _ = _win32()
        if not events:
            return
        inputs = (_Input * len(events))()
        for slot, (vk, scan, flags) in zip(inputs, events, strict=True):
            slot.type = INPUT_KEYBOARD
            slot.u.ki = _KeybdInput(vk, scan, flags, 0, 0)
        sent = user32.SendInput(len(events), inputs, ctypes.sizeof(_Input))
        if sent != len(events):
            msg = f"only {sent} of {len(events)} key events went through"
            raise OSError(msg)


def create() -> WindowsDesktop:
    return WindowsDesktop()
