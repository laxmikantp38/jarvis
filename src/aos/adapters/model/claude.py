"""A hosted model, behind the same port as any other.

No SDK type escapes this file. Switching provider is a line of configuration
rather than a refactor (AD-10), and the router decides whether this one is
allowed to see a given piece of context at all - this adapter never makes that
judgement itself.
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from dataclasses import dataclass

from aos.ports.model import Completion, ContextItem

log = logging.getLogger(__name__)

API_URL = "https://api.anthropic.com/v1/messages"
API_VERSION = "2023-06-01"
DEFAULT_MODEL = "claude-sonnet-5"
MAX_TOKENS = 4096
TIMEOUT_SECONDS = 120


class ModelUnavailable(RuntimeError):
    """The call did not happen. Never confused with an empty answer."""


@dataclass(frozen=True)
class ClaudeProvider:
    api_key: str
    model: str = DEFAULT_MODEL

    @property
    def name(self) -> str:
        return f"claude:{self.model}"

    @property
    def runs_locally(self) -> bool:
        return False

    def complete(self, prompt: str, context: list[ContextItem]) -> Completion:
        return self.converse([{"role": "user", "content": _with(context, prompt)}])

    def converse(
        self,
        messages: list[dict[str, object]],
        system: str = "",
        tools: list[dict[str, object]] | None = None,
    ) -> Completion:
        """A full turn, so the agent loop can carry tools and history.

        Returns the raw content blocks as JSON in `text` when tools are in
        play, because the loop needs to see tool calls rather than prose.
        """
        body: dict[str, object] = {
            "model": self.model,
            "max_tokens": MAX_TOKENS,
            "messages": messages,
        }
        if system:
            body["system"] = system
        if tools:
            body["tools"] = tools

        payload = self._post(body)
        usage = payload.get("usage", {})
        counts = usage if isinstance(usage, dict) else {}
        return Completion(
            text=json.dumps(payload.get("content", [])),
            provider=self.name,
            input_tokens=int(counts.get("input_tokens", 0)),
            output_tokens=int(counts.get("output_tokens", 0)),
        )

    def _post(self, body: dict[str, object]) -> dict[str, object]:
        request = urllib.request.Request(
            API_URL,
            data=json.dumps(body).encode(),
            headers={
                "content-type": "application/json",
                "x-api-key": self.api_key,
                "anthropic-version": API_VERSION,
            },
        )
        try:
            # The URL is a module constant over https; nothing here is built
            # from anything the model or the user supplied.
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310
                payload: dict[str, object] = json.load(response)
                return payload
        except urllib.error.HTTPError as failure:
            detail = failure.read().decode(errors="replace")[:400]
            msg = f"the model refused the request ({failure.code}): {detail}"
            raise ModelUnavailable(msg) from failure
        except (urllib.error.URLError, TimeoutError) as failure:
            msg = f"could not reach the model: {failure}"
            raise ModelUnavailable(msg) from failure


def _with(context: list[ContextItem], prompt: str) -> str:
    if not context:
        return prompt
    blocks = "\n\n".join(f"[{item.source}]\n{item.text}" for item in context)
    return f"{blocks}\n\n{prompt}"
