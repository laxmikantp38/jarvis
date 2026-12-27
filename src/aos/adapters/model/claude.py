"""A hosted model, behind the same port as any other.

No SDK type escapes this file: the agent loop sees plain dicts, so switching
provider stays configuration rather than a refactor (AD-10). The router still
decides whether this provider may see a piece of context at all.

Web search and fetch are Anthropic-hosted tools. They run on the provider's
side and come back inside the same response, so they never pass through the
executor - which is fine for reading the public web, and is the reason they
are the only server tools switched on.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any, cast

import anthropic

from aos.ports.model import Completion, ContextItem, ModelRetired, ModelTimeout, ModelUnavailable

log = logging.getLogger(__name__)

DEFAULT_MODEL = "claude-opus-5-5"
MAX_TOKENS = 32_000
# A paused server-tool turn is resumed by sending it back; a handful of
# resumes is plenty for a search-heavy step.
MAX_RESUMES = 4
FALLBACK_BETA = "server-side-fallback-2026-07-01"
WEB_TOOLS: tuple[dict[str, object], ...] = (
    {"type": "web_search_20260209", "name": "web_search", "max_uses": 5},
    {"type": "web_fetch_20260209", "name": "web_fetch", "max_uses": 5},
)


__all__ = ["ClaudeProvider", "ModelUnavailable"]


@dataclass
class ClaudeProvider:
    api_key: str
    model: str = DEFAULT_MODEL
    effort: str = "high"
    web_search: bool = True
    _client: anthropic.Anthropic | None = field(default=None, init=False, repr=False)

    @property
    def name(self) -> str:
        return f"claude:{self.model}"

    @property
    def runs_locally(self) -> bool:
        return False

    def complete(self, prompt: str, context: list[ContextItem]) -> Completion:
        completion = self.converse([{"role": "user", "content": _with(context, prompt)}])
        return Completion(
            text=_prose(json.loads(completion.text)),
            provider=completion.provider,
            input_tokens=completion.input_tokens,
            output_tokens=completion.output_tokens,
        )

    def converse(
        self,
        messages: list[dict[str, object]],
        system: str = "",
        tools: list[dict[str, object]] | None = None,
        timeout_s: float | None = None,
    ) -> Completion:
        """A full turn. `text` carries the raw content blocks as JSON.

        `timeout_s` caps the whole call; the ladder enforces it as a hard deadline.

        The loop needs tool calls and thinking blocks back exactly as sent, so
        the blocks are returned whole rather than flattened to prose.
        """
        history = list(messages)
        blocks: list[dict[str, object]] = []
        tokens_in = tokens_out = 0
        deadline = time.monotonic() + timeout_s if timeout_s else None
        for _ in range(MAX_RESUMES + 1):
            if deadline is not None and deadline - time.monotonic() <= 0:
                raise ModelTimeout(_late(timeout_s))
            left = deadline - time.monotonic() if deadline is not None else None
            response = self._send(history, system, tools, left, timeout_s)
            payload = response.to_dict()
            usage = payload.get("usage") or {}
            tokens_in += int(usage.get("input_tokens") or 0)
            tokens_out += int(usage.get("output_tokens") or 0)
            blocks = list(payload.get("content") or [])
            stop = payload.get("stop_reason")
            if stop == "refusal":
                log.warning("model declined: %s", payload.get("stop_details"))
            if stop != "pause_turn":
                break
            # The server paused a long search; hand its partial turn back.
            history = [*history, {"role": "assistant", "content": blocks}]
        return Completion(
            text=json.dumps(blocks),
            provider=self.name,
            input_tokens=tokens_in,
            output_tokens=tokens_out,
        )

    def _send(
        self,
        messages: list[dict[str, object]],
        system: str,
        tools: list[dict[str, object]] | None,
        timeout: float | None = None,
        limit: float | None = None,
    ) -> Any:
        every_tool = [*(tools or []), *(WEB_TOOLS if self.web_search else ())]
        request: dict[str, Any] = {
            "model": self.model,
            "max_tokens": MAX_TOKENS,
            "messages": messages,
            "output_config": {"effort": self.effort},
            "betas": [FALLBACK_BETA],
            "fallbacks": "default",
        }
        if system:
            request["system"] = system
        if every_tool:
            request["tools"] = every_tool
        try:
            # Streamed so a long answer cannot trip the HTTP timeout.
            client = self._sdk()
            if timeout is not None:
                client = client.with_options(timeout=timeout, max_retries=2)
            with client.beta.messages.stream(**cast(Any, request)) as stream:
                return stream.get_final_message()
        except anthropic.APITimeoutError as failure:
            raise ModelTimeout(_late(limit)) from failure
        except anthropic.AuthenticationError as failure:
            msg = "the model key was rejected - store a new one with --set-secret"
            raise ModelUnavailable(msg) from failure
        except anthropic.RateLimitError as failure:
            msg = "the model is rate limited right now; try again in a minute"
            raise ModelUnavailable(msg) from failure
        except anthropic.APIStatusError as failure:
            msg = f"the model refused the request ({failure.status_code}): {failure.message}"
            kind = ModelRetired if failure.status_code in {404, 410} else ModelUnavailable
            raise kind(msg) from failure
        except anthropic.APIConnectionError as failure:
            msg = f"could not reach the model: {failure}"
            raise ModelUnavailable(msg) from failure

    def _sdk(self) -> anthropic.Anthropic:
        if self._client is None:
            self._client = anthropic.Anthropic(api_key=self.api_key, max_retries=3)
        return self._client


def _late(limit: float | None) -> str:
    if not limit:
        return "the model did not answer in time"
    return f"the model did not answer within {limit:g} seconds"


def _prose(blocks: object) -> str:
    if not isinstance(blocks, list):
        return ""
    return "\n".join(
        str(b.get("text", "")) for b in blocks if isinstance(b, dict) and b.get("type") == "text"
    ).strip()


def _with(context: list[ContextItem], prompt: str) -> str:
    if not context:
        return prompt
    blocks = "\n\n".join(f"[{item.source}]\n{item.text}" for item in context)
    return f"{blocks}\n\n{prompt}"
