"""The live conversation: a Gemini Live session with native audio in and out.

Our own small layer over the public `google-genai` client. It turns the server's messages
into a handful of plain events (audio out, interrupted, turn complete, transcripts, tool
calls, resumption handles, go-away), so the engine never touches the SDK and tests can use a
fake. The SDK is imported on first use only, so the idle wake gate never loads it.

Connection facts verified 2026-12-05: `api_version="v1beta"` and the `models/` prefix are
both required, or the server answers 404.
"""

from __future__ import annotations

import contextlib
import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Protocol

log = logging.getLogger(__name__)

INPUT_MIME = "audio/pcm;rate=16000"
OUTPUT_RATE = 24_000
DEFAULT_VOICE = "Charon"
PREBUILT_VOICES = frozenset(
    {
        "Zephyr", "Puck", "Charon", "Kore", "Fenrir", "Leda", "Orus", "Aoede", "Callirrhoe",
        "Autonoe", "Enceladus", "Iapetus", "Umbriel", "Algieba", "Despina", "Erinome",
        "Algenib", "Rasalgethi", "Laomedeia", "Achernar", "Alnilam", "Schedar", "Gacrux",
        "Pulcherrima", "Achird", "Zubenelgenubi", "Vindemiatrix", "Sadachbia", "Sadaltager",
        "Sulafat",
    }
)  # fmt: skip


# --------------------------------------------------------------------------- events


@dataclass(frozen=True, slots=True)
class AudioOut:
    data: bytes


@dataclass(frozen=True, slots=True)
class Interrupted:
    pass


@dataclass(frozen=True, slots=True)
class TurnComplete:
    pass


@dataclass(frozen=True, slots=True)
class HeardText:
    text: str


@dataclass(frozen=True, slots=True)
class SaidText:
    text: str


@dataclass(frozen=True, slots=True)
class ToolCall:
    id: str
    name: str
    args: dict[str, Any]


@dataclass(frozen=True, slots=True)
class Resumable:
    handle: str


@dataclass(frozen=True, slots=True)
class GoAway:
    pass


Event = AudioOut | Interrupted | TurnComplete | HeardText | SaidText | ToolCall | Resumable | GoAway


# --------------------------------------------------------------------------- setup


@dataclass(frozen=True, slots=True)
class Setup:
    """Everything one connection needs."""

    model: str
    instruction: str
    voice: str
    tools: list[dict[str, Any]]
    handle: str = ""
    optional: bool = True
    """Proactive audio and context compression; dropped on a retry when the server refuses."""
    proactive: bool = False
    """Off by default: proactive audio can make the model ignore the owner."""


def voice_or_default(wanted: str, default: str = DEFAULT_VOICE) -> str:
    """A configured voice the API knows, or the default (the caller logs the swap)."""
    return wanted if wanted in PREBUILT_VOICES else default


def config_of(setup: Setup) -> Any:
    from google.genai import types

    config = types.LiveConnectConfig(
        response_modalities=[types.Modality.AUDIO],
        system_instruction=setup.instruction,
        speech_config=types.SpeechConfig(
            voice_config=types.VoiceConfig(
                prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=setup.voice)
            )
        ),
        tools=[types.Tool(function_declarations=[_declaration(t) for t in setup.tools])],
        input_audio_transcription=types.AudioTranscriptionConfig(),
        output_audio_transcription=types.AudioTranscriptionConfig(),
        # Only a handle the server marked resumable is ever passed; it lives in memory only.
        session_resumption=types.SessionResumptionConfig(handle=setup.handle or None),
    )
    if setup.optional:
        config.context_window_compression = types.ContextWindowCompressionConfig(
            sliding_window=types.SlidingWindow()
        )
        if setup.proactive:
            config.proactivity = types.ProactivityConfig(proactive_audio=True)
    return config


def _declaration(tool: dict[str, Any]) -> Any:
    from google.genai import types

    return types.FunctionDeclaration(
        name=tool["name"],
        description=tool["description"],
        parameters_json_schema=tool.get("parameters") or {"type": "object", "properties": {}},
    )


def events_of(message: Any) -> list[Event]:
    """One server message as our events, in the order they matter."""
    found: list[Event] = []
    update = getattr(message, "session_resumption_update", None)
    if update is not None and getattr(update, "resumable", False) and update.new_handle:
        found.append(Resumable(str(update.new_handle)))
    if getattr(message, "go_away", None) is not None:
        found.append(GoAway())
    call = getattr(message, "tool_call", None)
    for fc in getattr(call, "function_calls", None) or []:
        found.append(ToolCall(str(fc.id or ""), str(fc.name or ""), dict(fc.args or {})))
    content = getattr(message, "server_content", None)
    if content is not None:
        found.extend(_content_events(content))
    return found


def _content_events(content: Any) -> list[Event]:
    found: list[Event] = []
    if content.interrupted:
        found.append(Interrupted())
    heard = getattr(content.input_transcription, "text", None)
    if heard:
        found.append(HeardText(str(heard)))
    turn = content.model_turn
    for part in getattr(turn, "parts", None) or []:
        blob = getattr(part, "inline_data", None)
        if blob is not None and blob.data:
            found.append(AudioOut(bytes(blob.data)))
    said = getattr(content.output_transcription, "text", None)
    if said:
        found.append(SaidText(str(said)))
    if content.turn_complete:
        found.append(TurnComplete())
    return found


# --------------------------------------------------------------------------- session


class Session(Protocol):
    async def send_audio(self, pcm: bytes) -> None: ...
    async def send_text(self, text: str) -> None: ...
    async def send_picture(self, jpeg: bytes) -> None: ...
    async def send_tool_result(self, call: ToolCall, result: dict[str, Any]) -> None: ...
    def events(self) -> AsyncIterator[Event]: ...


class Connector(Protocol):
    def connect(self, setup: Setup) -> contextlib.AbstractAsyncContextManager[Session]: ...


@dataclass
class GeminiSession:
    raw: Any

    async def send_audio(self, pcm: bytes) -> None:
        from google.genai import types

        await self.raw.send_realtime_input(audio=types.Blob(data=pcm, mime_type=INPUT_MIME))

    async def send_picture(self, jpeg: bytes) -> None:
        from google.genai import types

        await self.raw.send_realtime_input(video=types.Blob(data=jpeg, mime_type="image/jpeg"))

    async def send_text(self, text: str) -> None:
        await self.raw.send_realtime_input(text=text)

    async def send_tool_result(self, call: ToolCall, result: dict[str, Any]) -> None:
        from google.genai import types

        await self.raw.send_tool_response(
            function_responses=[types.FunctionResponse(id=call.id, name=call.name, response=result)]
        )

    async def events(self) -> AsyncIterator[Event]:
        # receive() ends after each turn; keep reading until the connection itself closes.
        while True:
            async for message in self.raw.receive():
                for event in events_of(message):
                    yield event


@dataclass
class GeminiConnector:
    key: str
    _client: Any = field(default=None, repr=False)

    def _get_client(self) -> Any:
        if self._client is None:
            from google import genai

            self._client = genai.Client(api_key=self.key, http_options={"api_version": "v1beta"})
        return self._client

    @contextlib.asynccontextmanager
    async def connect(self, setup: Setup) -> AsyncIterator[Session]:
        client = self._get_client()
        async with client.aio.live.connect(model=setup.model, config=config_of(setup)) as raw:
            yield GeminiSession(raw)


def close_code(failure: BaseException) -> str:
    """A short reason for the log: the websocket close code when there is one."""
    for attr in ("code", "status_code"):
        value = getattr(failure, attr, None)
        if value:
            return str(value)
    rcvd = getattr(failure, "rcvd", None)
    if rcvd is not None and getattr(rcvd, "code", None):
        return str(rcvd.code)
    return type(failure).__name__


def refused_handle(failure: BaseException) -> bool:
    text = str(failure).lower()
    return "handle" in text or "resum" in text


def refused_option(failure: BaseException) -> bool:
    text = str(failure).lower()
    return any(w in text for w in ("proactiv", "compression", "sliding", "unknown name", "invalid"))
