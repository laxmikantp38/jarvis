"""The voice's states, their screen colours and the status line by the mic icon."""

from __future__ import annotations

from aos.voice_app.look import State, colour_of, loudness, status_text


def test_each_state_has_its_own_colour() -> None:
    colours = {
        State.LISTENING: "#00d4ff",
        State.WAKE: "#ffb547",
        State.THINKING: "#ff6b00",
        State.SPEAKING: "#20d98a",
        State.MUTED: "#ff3366",
        State.DND: "#ff9500",
        State.ERROR: "#ff3355",
        State.OFF: "#3a4a5a",
    }
    for state, colour in colours.items():
        assert colour_of(state) == colour


def test_loudness_is_bounded() -> None:
    assert loudness(0) == 0.0
    assert loudness(1e9) == 1.0
    assert 0 < loudness(500) < loudness(3000) < 1


def test_status_lines_use_the_configured_name() -> None:
    assert status_text(State.LISTENING, "Marvis") == "Listening for 'Marvis'"
    assert status_text(State.LISTENING, "Marvis", "Zoya") == "Talking to Zoya"
    assert status_text(State.MUTED, "Marvis") == "Muted"
    assert status_text(State.DND, "Marvis") == "Do not disturb — say 'Marvis, I'm back'"
    assert status_text(State.OFF, "Marvis") == "Marvis is off"
    assert status_text(State.ERROR, "Marvis", detail="no microphone found") == (
        "no microphone found"
    )
    assert status_text(State.ERROR, "Marvis") == "Voice unavailable"
