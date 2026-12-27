"""The voice's states, the colour the screen shows for each, and the line by the mic icon.

Pure data: the service publishes the state, and the interface paints it (`ScreenGlow`, the
office centrepiece and the mic icon use the same colours).
"""

from __future__ import annotations

import math
from enum import StrEnum


class State(StrEnum):
    LISTENING = "listening"
    """The wake gate, or a conversation waiting for the owner."""
    WAKE = "wake"
    THINKING = "thinking"
    SPEAKING = "speaking"
    MUTED = "muted"
    DND = "dnd"
    """Do not disturb: the mic is open but only "<name>, I'm back" is answered."""
    ERROR = "error"
    OFF = "off"


PHASES: dict[State, str] = {
    State.WAKE: "activated",
    State.THINKING: "processing",
    State.SPEAKING: "responding",
    State.DND: "sleeping",
}


def phase_of(state: State, member: str = "", hint: str = "") -> str:
    """The conversation's step: idle, activated, listening, processing, executing,
    responding, follow_up or sleeping. `hint` is what only the talk itself knows."""
    if state is State.LISTENING:
        return hint or ("listening" if member else "idle")
    if state is State.THINKING and hint:
        return hint
    return PHASES.get(state, "idle")


COLOURS: dict[State, str] = {
    State.LISTENING: "#00d4ff",
    State.WAKE: "#ffb547",
    State.THINKING: "#ff6b00",
    State.SPEAKING: "#20d98a",
    State.MUTED: "#ff3366",
    State.DND: "#ff9500",
    State.ERROR: "#ff3355",
    State.OFF: "#3a4a5a",
}


def colour_of(state: State) -> str:
    return COLOURS[state]


def loudness(level: float, full: float = 6000.0) -> float:
    """A 16-bit RMS level as 0..1, on a gentle curve so quiet speech still shows."""
    return max(0.0, min(1.0, math.sqrt(max(level, 0.0) / full)))


def status_text(state: State, name: str, member: str = "", detail: str = "") -> str:
    """The short line by the mic icon."""
    texts = {
        State.LISTENING: f"Talking to {member}" if member else f"Listening for '{name}'",
        State.WAKE: f"Heard you{f' — {member}' if member else ''}",
        State.THINKING: f"{member or name} is working on it…",
        State.SPEAKING: f"{member or name} is speaking",
        State.MUTED: detail or "Muted",
        State.DND: f"Do not disturb — say '{name}, I'm back'",
        State.ERROR: detail or "Voice unavailable",
        State.OFF: f"{name} is off",
    }
    return texts[state]
