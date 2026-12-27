"""The live adapter's message mapping and config (no network), and the voice-app log channel."""

from __future__ import annotations

from types import SimpleNamespace as NS
from typing import Any

import pytest

from aos.adapters.system.settings import VoiceAppSettings
from aos.app.intake.activity import command_received, logged_channel
from aos.voice_app.live import (
    AudioOut,
    GoAway,
    HeardText,
    Interrupted,
    Resumable,
    SaidText,
    Setup,
    ToolCall,
    TurnComplete,
    config_of,
    events_of,
    refused_handle,
    voice_or_default,
)
from aos.voice_app.persona import TOOLS


def content(**fields: Any) -> NS:
    base: dict[str, Any] = {
        "interrupted": None,
        "input_transcription": None,
        "output_transcription": None,
        "model_turn": None,
        "turn_complete": None,
    }
    return NS(**{**base, **fields})


def message(**fields: Any) -> NS:
    base: dict[str, Any] = {
        "session_resumption_update": None,
        "go_away": None,
        "tool_call": None,
        "server_content": None,
    }
    return NS(**{**base, **fields})


def test_server_messages_become_plain_events() -> None:
    audio = NS(parts=[NS(inline_data=NS(data=b"\x01\x02"))])
    said = message(
        server_content=content(
            model_turn=audio,
            output_transcription=NS(text="Hello"),
            input_transcription=NS(text="hi"),
            turn_complete=True,
        )
    )
    assert events_of(said) == [
        HeardText("hi"),
        AudioOut(b"\x01\x02"),
        SaidText("Hello"),
        TurnComplete(),
    ]
    assert events_of(message(server_content=content(interrupted=True))) == [Interrupted()]
    call = NS(function_calls=[NS(id="1", name="team_status", args=None)])
    assert events_of(message(tool_call=call)) == [ToolCall("1", "team_status", {})]
    assert events_of(message(go_away=NS(time_left="10s"))) == [GoAway()]


def test_only_resumable_handles_are_kept() -> None:
    kept = message(session_resumption_update=NS(resumable=True, new_handle="h1"))
    dropped = message(session_resumption_update=NS(resumable=False, new_handle="h2"))
    assert events_of(kept) == [Resumable("h1")]
    assert events_of(dropped) == []


def test_config_has_audio_voice_tools_transcription_and_resumption() -> None:
    setup = Setup("models/m", "PERSONA", "Leda", TOOLS, handle="h1", proactive=True)
    config = config_of(setup)
    assert config.response_modalities[0].value == "AUDIO"
    voice = config.speech_config.voice_config.prebuilt_voice_config.voice_name
    assert voice == "Leda"
    assert [f.name for f in config.tools[0].function_declarations] == [
        "ask_team",
        "set_reminder",
        "remember",
        "recall",
        "team_updates",
        "stand_by",
        "quit_app",
        "plan_decision",
        "team_hold",
        "team_status",
        "approvals_waiting",
        "system_power",
        "play_media",
        "control_media",
        "open_app",
        "window",
        "browse",
        "find_file",
        "computer_status",
    ]
    assert config.input_audio_transcription is not None
    assert config.output_audio_transcription is not None
    assert config.session_resumption.handle == "h1"
    assert config.realtime_input_config is None  # the server's own turn detection
    assert config.proactivity.proactive_audio is True
    assert config.context_window_compression.sliding_window is not None


def test_optional_settings_can_be_left_out() -> None:
    config = config_of(Setup("models/m", "P", "Puck", TOOLS, optional=False))
    assert config.proactivity is None
    assert config.context_window_compression is None
    assert config.session_resumption.handle is None


def test_proactive_audio_is_off_by_default_and_only_sent_when_on() -> None:
    assert VoiceAppSettings().proactive_audio is False
    config = config_of(Setup("models/m", "P", "Puck", TOOLS))
    assert config.proactivity is None
    assert config.context_window_compression is not None


def test_unknown_voices_fall_back() -> None:
    assert voice_or_default("Kore") == "Kore"
    assert voice_or_default("Robot9") == "Charon"
    assert refused_handle(RuntimeError("invalid session resumption handle"))


class Bus:
    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []

    def emit(self, _kind: str, **fields: Any) -> None:
        self.events.append(fields["data"])


@pytest.mark.parametrize(("label", "expected"), [("", "local-ui"), ("voice-app", "voice-app")])
def test_command_received_names_the_voice_app(label: str, expected: str) -> None:
    bus = Bus()
    team = NS(wiring=NS(events=bus))
    job = NS(id="j1", member="producer", project="ghumr")
    token = logged_channel.set(label)
    try:
        command_received(team, job, "local-ui", "make a reel")  # type: ignore[arg-type]
    finally:
        logged_channel.reset(token)
    assert bus.events[0]["channel"] == expected
