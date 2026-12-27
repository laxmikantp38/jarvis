"""The Win32 structures, keystroke encoding and UI Automation helpers the Windows adapter uses.

Split from `windows.py` only for its length.
"""

from __future__ import annotations

import ctypes
import logging
from ctypes import wintypes
from typing import Any

from aos.ports.desktop import DesktopUnavailable

log = logging.getLogger(__name__)

INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP, KEYEVENTF_UNICODE = 0x0002, 0x0004
VK_RETURN, VK_TAB, VK_MENU = 0x0D, 0x09, 0x12


class _Rect(ctypes.Structure):
    _fields_ = (
        ("left", wintypes.LONG),
        ("top", wintypes.LONG),
        ("right", wintypes.LONG),
        ("bottom", wintypes.LONG),
    )


class _MonitorInfo(ctypes.Structure):
    _fields_ = (
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", _Rect),
        ("rcWork", _Rect),
        ("dwFlags", wintypes.DWORD),
    )


class _KeybdInput(ctypes.Structure):
    _fields_ = (
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    )


class _MouseInput(ctypes.Structure):
    """Only here so the INPUT union has its real size."""

    _fields_ = (
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    )


class _InputUnion(ctypes.Union):
    _fields_ = (("ki", _KeybdInput), ("mi", _MouseInput))


class _Input(ctypes.Structure):
    _fields_ = (("type", wintypes.DWORD), ("u", _InputUnion))


PROCESS_QUERY_LIMITED_INFORMATION, TOKEN_QUERY = 0x1000, 0x0008
TOKEN_ELEVATION_TYPE, ELEVATION_FULL = 18, 2
"""Full: more rights than his other programs. With UAC off nothing has more than the rest."""
ERROR_ACCESS_DENIED = 5


def _win32() -> tuple[Any, Any, Any]:
    """user32, kernel32 and dwmapi, or DesktopUnavailable off Windows."""
    windll = getattr(ctypes, "windll", None)
    if windll is None:
        msg = "this desktop adapter only runs on Windows"
        raise DesktopUnavailable(msg)
    return windll.user32, windll.kernel32, windll.dwmapi


def is_elevated(pid: int) -> bool:
    """Whether that program was started "as administrator". One that may not be looked at is."""
    if getattr(ctypes, "WinDLL", None) is None:
        return False
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined,unused-ignore]
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)  # type: ignore[attr-defined,unused-ignore]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    process = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not process:
        denied: int = ctypes.get_last_error()  # type: ignore[attr-defined,unused-ignore]
        return denied == ERROR_ACCESS_DENIED  # else it has ended
    token = wintypes.HANDLE()
    try:
        if not advapi32.OpenProcessToken(
            wintypes.HANDLE(process), TOKEN_QUERY, ctypes.byref(token)
        ):
            return True
        kind, size = wintypes.DWORD(0), wintypes.DWORD(0)
        read = advapi32.GetTokenInformation(
            token, TOKEN_ELEVATION_TYPE, ctypes.byref(kind), ctypes.sizeof(kind), ctypes.byref(size)
        )
        return not read or kind.value == ELEVATION_FULL
    finally:
        if token:
            kernel32.CloseHandle(token)
        kernel32.CloseHandle(wintypes.HANDLE(process))


def _keys(text: str) -> list[tuple[int, int, int]]:
    """(virtual key, scan code, flags) for each key down and up that types `text`."""
    events: list[tuple[int, int, int]] = []
    for char in text.replace("\r\n", "\n"):
        if char in "\n\t":
            vk = VK_RETURN if char == "\n" else VK_TAB
            events += [(vk, 0, 0), (vk, 0, KEYEVENTF_KEYUP)]
            continue
        units = char.encode("utf-16-le")
        for i in range(0, len(units), 2):
            code = int.from_bytes(units[i : i + 2], "little")
            events += [(0, code, KEYEVENTF_UNICODE), (0, code, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP)]
    return events


def _same(name: str, wanted: str, *, exact: bool) -> bool:
    folded = name.casefold()
    return folded == wanted if exact else folded.startswith(wanted)


def _name_of(element: Any) -> str:
    try:
        return str(element.window_text() or element.element_info.name or "").strip()
    except Exception:  # an element can vanish while it is read
        return ""


def _type_of(element: Any) -> str:
    try:
        return str(element.element_info.control_type or "")
    except Exception:
        return ""


def _text_of(element: Any) -> str:
    if _type_of(element) in ("Edit", "Document"):
        try:
            value = str(element.iface_value.CurrentValue or "")
        except Exception:
            value = ""
        if value:
            return value
    return _name_of(element)


def _press(element: Any) -> None:
    """Invoke through the accessibility tree; click its reported rectangle only as a fallback."""
    try:
        element.invoke()
    except Exception:
        log.info("invoke failed; clicking the control's own rectangle", exc_info=True)
        element.click_input()
