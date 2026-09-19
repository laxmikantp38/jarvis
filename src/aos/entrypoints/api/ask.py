"""Where you tell it what you want.

The same path a Telegram message takes, so anything that works here works from
a phone and neither has to be wired twice (AD-6). No JavaScript: a form post
and a redirect, which means it works on a bad connection and there is nothing
to keep alive.

The transcript is kept in memory only. A record of what was asked is a record
of how he thinks, and that does not need a table.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from html import escape
from typing import TYPE_CHECKING

from fastapi import FastAPI
from fastapi import Request as HttpRequest
from fastapi.responses import HTMLResponse, RedirectResponse

from aos.common.timeutil import utc_now
from aos.entrypoints.api.render import Chrome, empty, instrument, page
from aos.ports.channel import InboundMessage

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime

# Enough to see the thread, few enough that the page stays instant.
KEPT_TURNS = 20

SUGGESTIONS = (
    "what should I do now",
    "read pyproject.toml and tell me what this project depends on",
    "list everything in src/aos/domain and summarise what each part does",
    "brief",
)


@dataclass(frozen=True, slots=True)
class Turn:
    you: str
    it: str


def register_ask(app: FastAPI, runtime: Runtime, chrome: Callable[[], Chrome]) -> None:
    transcript: list[Turn] = []

    @app.get("/ask", response_class=HTMLResponse)
    def ask() -> str:
        form = (
            '<form class="ask" method="post" action="/ask">'
            '<input name="text" autofocus autocomplete="off" '
            'placeholder="Tell it what you want done...">'
            "<button>Send</button></form>"
        )

        if transcript:
            name = runtime.settings.agent_name
            thread = "".join(_turn(turn, name) for turn in reversed(transcript[-KEPT_TURNS:]))
        else:
            thread = instrument(
                "Nothing asked yet",
                empty(
                    "Say it in your own words",
                    "It will use its tools and tell you what it did. Try: ",
                    SUGGESTIONS[1],
                )
                + _hints(),
            )

        return page(chrome(), "/ask", "Ask", _state(runtime), form + thread)

    @app.post("/ask")
    async def submit(http: HttpRequest) -> RedirectResponse:
        submitted = await http.form()
        text = str(submitted.get("text", "")).strip()
        if text:
            transcript.append(Turn(you=text, it=_answer(runtime, text)))
        return RedirectResponse("/ask", status_code=303)


def _answer(runtime: Runtime, text: str) -> str:
    """Straight through the router, so commands and jobs both work here."""
    captured: list[str] = []
    runtime.intake.handle(
        InboundMessage(
            channel="local-ui",
            external_id="",
            sender="owner",
            text=text,
            received_at=utc_now(),
        ),
        captured.append,
    )
    return "\n\n".join(captured) or "(no reply)"


def _state(runtime: Runtime) -> str:
    if runtime.agent is None:
        return (
            "Commands work. Plain requests need a model - run "
            "python run.py --set-secret anthropic_api_key"
        )
    return "Ask for anything. It will use its tools and tell you what it actually did."


def _turn(turn: Turn, name: str) -> str:
    """The name comes from configuration. It is never written in source (AD-9)."""
    return (
        f'<div class="turn you"><p class="who">You</p>'
        f"<pre>{escape(turn.you)}</pre></div>"
        f'<div class="turn it"><p class="who">{escape(name)}</p>'
        f"<pre>{escape(turn.it)}</pre></div>"
    )


def _hints() -> str:
    items = "".join(f"<li><code>{escape(s)}</code></li>" for s in SUGGESTIONS)
    return (
        '<ul style="list-style:none;padding:0;margin:14px 0 0;text-align:left;'
        'font-size:13px;line-height:2">' + items + "</ul>"
    )
