"""The assistant's own pointer on the screen: a picture of one, never his mouse.

A small window above the others that clicks fall through, shown only while it moves to something
and presses it. When the target's window is covered by another, nothing is drawn.
"""

from __future__ import annotations

import contextlib
import ctypes
import time
from typing import Any

SIZE = (190, 64)
COLOUR, EDGE, CLEAR = "#22d3ee", "#04121f", "#010203"
ARROW = (6, 6, 6, 34, 13, 27, 18, 38, 23, 36, 18, 25, 28, 25)
MOVE_S, HOLD_S = 0.8, 0.6
FRAME_S = 1 / 60
AWAY = 260
"""How far off, in pixels, it starts."""
GWL_EXSTYLE = -20
PASSES_THROUGH = 0x00080000 | 0x00000020 | 0x00000080 | 0x08000000
"""Layered, transparent to clicks, not in the task bar, never takes the focus."""
ROOT_OF = 2


def eased(share: float) -> float:
    """Quick, then slower as it arrives."""
    return 1 - (1 - share) ** 3


class Pointer:
    def __init__(self, name: str) -> None:
        self._name = name
        self._root: Any = None
        self._canvas: Any = None
        self._at = (0, 0)
        with contextlib.suppress(Exception):  # places are given in the screen's real pixels
            ctypes.windll.shcore.SetProcessDpiAwareness(2)  # type: ignore[attr-defined,unused-ignore]

    def go(self, window: int, x: int, y: int) -> None:
        """Appear a little way off and glide to (x, y)."""
        with contextlib.suppress(Exception):  # the press matters, the picture does not
            if not self._in_front(window, x, y):
                return
            self._open()
            began = time.monotonic()
            while (share := (time.monotonic() - began) / MOVE_S) < 1:
                left = round(AWAY * (1 - eased(share)))
                self._place(x - left, y + left // 2)
                time.sleep(FRAME_S)
            self._place(x, y)

    def pressed(self) -> None:
        """A ring where it pressed, then it is gone."""
        if self._root is None:
            return
        with contextlib.suppress(Exception):
            ring = self._canvas.create_oval(0, 0, 14, 14, outline="#ffffff", width=3)
            self._root.update()
            time.sleep(HOLD_S)
            self._canvas.delete(ring)
        with contextlib.suppress(Exception):
            self._root.destroy()
        self._root = None

    @staticmethod
    def _in_front(window: int, x: int, y: int) -> bool:
        import win32gui  # noqa: PLC0415 - Windows only

        return bool(win32gui.GetAncestor(win32gui.WindowFromPoint((x, y)), ROOT_OF) == window)

    def _place(self, x: int, y: int) -> None:
        self._root.geometry(f"{SIZE[0]}x{SIZE[1]}+{x - ARROW[0]}+{y - ARROW[1]}")
        self._root.update()

    def _open(self) -> None:
        import tkinter as tk  # noqa: PLC0415

        root = tk.Tk()
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.attributes("-transparentcolor", CLEAR)
        root.configure(bg=CLEAR)
        canvas = tk.Canvas(root, width=SIZE[0], height=SIZE[1], bg=CLEAR, highlightthickness=0)
        canvas.pack()
        canvas.create_polygon(*ARROW, fill=COLOUR, outline=EDGE, width=2)
        text = canvas.create_text(40, 46, text=self._name, anchor="w", fill=EDGE,
                                  font=("Segoe UI", 10, "bold"))  # fmt: skip
        left, top, right, bottom = canvas.bbox(text)
        plate = canvas.create_rectangle(
            left - 8, top - 4, right + 8, bottom + 4, fill=COLOUR, outline=EDGE
        )
        canvas.tag_lower(plate, text)
        root.update_idletasks()
        user = ctypes.windll.user32  # type: ignore[attr-defined,unused-ignore]
        handle = user.GetParent(root.winfo_id())
        user.SetWindowLongW(
            handle, GWL_EXSTYLE, user.GetWindowLongW(handle, GWL_EXSTYLE) | PASSES_THROUGH
        )
        self._root, self._canvas = root, canvas
