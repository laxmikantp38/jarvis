"""Any OpenAI-compatible chat endpoint (NVIDIA NIM, OpenAI, OpenRouter), behind the port.

These speak the OpenAI chat-completions format; the agent loop speaks
Anthropic-style content blocks. This file translates both ways, so the loop
never learns which provider answered (AD-10):

    tool_use    -> assistant.tool_calls      tool_calls -> tool_use
    tool_result -> role "tool" message       content    -> text block

Two things Claude does that this does not: web search and fetch are Anthropic
server tools, so they are simply absent here; and most of these models do not
take images, so an image a tool produced is replaced by a short note saying so.
A model marked `vision` gets the image as an `image_url` data URI instead.
"""

from __future__ import annotations

import http.client
import json
import logging
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any

from aos.common import service_wait
from aos.ports.model import (
    Completion,
    ContextItem,
    ModelRetired,
    ModelTimeout,
    ModelUnavailable,
)

log = logging.getLogger(__name__)

NVIDIA_BASE = "https://integrate.api.nvidia.com/v1"
DEFAULT_MODEL = "nvidia/nemotron-3.5-super-vl-120b-a12b"
MAX_TOKENS = 16_384
CLOUDFLARE_MAX_TOKENS = 8_192
# No streaming, so the socket is silent until the whole answer is ready.
TIMEOUT = 600
RATE_LIMITED = 429
GONE = {404, 410}
RETRY_STATUSES = {RATE_LIMITED, 500, 502, 503, 504}
RETRY_WAITS = (3, 10)
NO_IMAGES = "[An image was produced here, but this model cannot see images.]"
SEE_BELOW = "[An image was produced here; it is attached below.]"

Block = dict[str, Any]


@dataclass
class OpenAICompatibleProvider:
    api_key: str
    model: str = DEFAULT_MODEL
    effort: str = "high"
    base_url: str = NVIDIA_BASE
    label: str = "nvidia"
    vision: bool = False
    no_thinking: bool = False

    @property
    def name(self) -> str:
        return f"{self.label}:{self.model}"

    @property
    def _endpoint(self) -> str:
        return self.base_url.rstrip("/") + "/chat/completions"

    @property
    def _is_nvidia(self) -> bool:
        host = urllib.parse.urlparse(self.base_url).hostname or ""
        return host == "nvidia.com" or host.endswith(".nvidia.com")

    @property
    def _is_cloudflare(self) -> bool:
        return urllib.parse.urlparse(self.base_url).hostname == "api.cloudflare.com"

    @property
    def runs_locally(self) -> bool:
        return False

    def complete(self, prompt: str, context: list[ContextItem]) -> Completion:
        completion = self.converse([{"role": "user", "content": _with(context, prompt)}])
        blocks = json.loads(completion.text)
        text = "\n".join(b["text"] for b in blocks if b.get("type") == "text").strip()
        return Completion(
            text=text,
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
        """A full turn. `text` carries Anthropic-style content blocks as JSON.

        `timeout_s` caps the whole call, retries and their waits included.
        """
        request: dict[str, Any] = {
            "model": self.model,
            "messages": _to_openai(messages, system, self.vision),
        }
        if self._is_nvidia:
            # Other hosts reject or cap these (reasoning models refuse them outright).
            request.update({"max_tokens": MAX_TOKENS, "temperature": 1, "top_p": 0.95})
            # Low effort skips the reasoning pass; anything else keeps it.
            thinking = self.effort != "low" and not self.no_thinking
            request["chat_template_kwargs"] = {"enable_thinking": thinking}
        elif self._is_cloudflare:
            # Its default is 256 tokens, reasoning included: answers stopped mid-sentence.
            request["max_tokens"] = CLOUDFLARE_MAX_TOKENS
        functions = [_function(tool) for tool in tools or [] if "input_schema" in tool]
        if functions:
            request["tools"] = functions
        # Our names have dots (files.write); NVIDIA allows only [A-Za-z0-9_-].
        original = {_safe(str(tool["name"])): str(tool["name"]) for tool in tools or []}

        payload = self._send(request, timeout_s)
        choice = (payload.get("choices") or [{}])[0]
        if choice.get("finish_reason") == "length":
            log.warning("%s ran out of tokens mid-answer", self.name)
        usage = payload.get("usage") or {}
        return Completion(
            text=json.dumps(_to_blocks(choice.get("message") or {}, original)),
            provider=self.name,
            input_tokens=int(usage.get("prompt_tokens") or 0),
            output_tokens=int(usage.get("completion_tokens") or 0),
        )

    def _send(self, request: dict[str, Any], timeout_s: float | None = None) -> dict[str, Any]:
        body = json.dumps(request).encode()
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            # Some providers' firewalls (Groq's, seen 2026-12-05) refuse Python's default agent.
            "User-Agent": "aos-gateway/1.0",
        }
        limit = timeout_s if timeout_s else TIMEOUT
        deadline = time.monotonic() + limit
        for wait in (*RETRY_WAITS, None):
            left = deadline - time.monotonic()
            if left <= 0:
                raise ModelTimeout(_late(limit))
            call = urllib.request.Request(self._endpoint, data=body, headers=headers)  # noqa: S310
            try:
                with urllib.request.urlopen(call, timeout=left) as response:  # noqa: S310
                    return dict(json.load(response))
            except urllib.error.HTTPError as failure:
                detail = failure.read().decode("utf-8", "replace")[:300]
                # A rate limit from a fallback host is passed straight up: the ladder has
                # other models, and waiting 13 s here made spoken answers time out.
                hold = failure.code != RATE_LIMITED or self._is_nvidia
                if failure.code in RETRY_STATUSES and wait is not None and hold:
                    if time.monotonic() + wait >= deadline:
                        # Out of time to retry: report the real answer, not a timeout.
                        msg = _explain(self.label, failure.code, detail)
                        raise ModelUnavailable(msg) from failure
                    log.warning("%s answered %s; retrying in %ss", self.label, failure.code, wait)
                    with service_wait.waits_on(f"{self.label} answered {failure.code}; retrying"):
                        time.sleep(wait)
                    continue
                kind = ModelRetired if failure.code in GONE else ModelUnavailable
                raise kind(_explain(self.label, failure.code, detail)) from failure
            except TimeoutError as failure:
                raise ModelTimeout(_late(limit)) from failure
            except (OSError, http.client.HTTPException) as failure:
                if isinstance(getattr(failure, "reason", None), TimeoutError):
                    raise ModelTimeout(_late(limit)) from failure
                msg = f"could not reach the model: {failure}"
                raise ModelUnavailable(msg) from failure
            except ValueError as failure:
                msg = f"the model sent an unreadable answer: {failure}"
                raise ModelUnavailable(msg) from failure
        raise ModelUnavailable("the model kept failing; try again in a minute")


def _late(limit: float) -> str:
    return f"the model did not answer within {limit:g} seconds"


def _explain(label: str, status: int, detail: str) -> str:
    if status in {401, 403}:
        return f"the {label} key was rejected - store a new one on the AI Control Center"
    if status == RATE_LIMITED:
        return "the model is rate limited right now; try again in a minute"
    return f"the model refused the request ({status}): {detail}"


NvidiaProvider = OpenAICompatibleProvider


# --- translation ------------------------------------------------------------


def _to_openai(messages: list[dict[str, object]], system: str, vision: bool = False) -> list[Block]:
    out: list[Block] = [{"role": "system", "content": system}] if system else []
    for message in messages:
        role = str(message.get("role"))
        content = message.get("content")
        if isinstance(content, str):
            out.append({"role": role, "content": content})
        elif role == "assistant":
            out.append(_assistant(content if isinstance(content, list) else []))
        else:
            out.extend(_user(content if isinstance(content, list) else [], vision))
    return out


def _assistant(blocks: list[Block]) -> Block:
    text = "\n".join(str(b.get("text", "")) for b in blocks if b.get("type") == "text").strip()
    calls = [
        {
            "id": str(b.get("id")),
            "type": "function",
            "function": {
                "name": _safe(str(b.get("name"))),
                "arguments": json.dumps(b.get("input") or {}, ensure_ascii=False),
            },
        }
        for b in blocks
        if b.get("type") == "tool_use"
    ]
    # Thinking and server-tool blocks (from an earlier Claude turn) are dropped.
    # Never null: Cloudflare refuses the whole request (400) when a tool-call turn has no text.
    message: Block = {"role": "assistant", "content": text}
    if calls:
        message["tool_calls"] = calls
    return message


def _user(blocks: list[Block], vision: bool = False) -> list[Block]:
    """Tool results become `tool` messages and must come first, right after the call.

    A `tool` message can only carry text, so for a vision model the pictures a tool
    produced follow in a user message.
    """
    results: list[Block] = []
    pictures: list[Block] = []
    for b in blocks:
        if b.get("type") != "tool_result":
            continue
        if vision:
            pictures.extend(_pictures(b.get("content")))
        results.append(
            {
                "role": "tool",
                "tool_call_id": str(b.get("tool_use_id")),
                "content": ("ERROR: " if b.get("is_error") else "")
                + _flat(b.get("content"), vision),
            }
        )
    rest_blocks = [b for b in blocks if b.get("type") != "tool_result"]
    rest = _flat(rest_blocks, vision)
    if vision:
        pictures.extend(_pictures(rest_blocks))
    if pictures:
        parts: list[Block] = [{"type": "text", "text": rest}] if rest else []
        return [*results, {"role": "user", "content": [*parts, *pictures]}]
    return [*results, *([{"role": "user", "content": rest}] if rest else [])]


def _pictures(content: object) -> list[Block]:
    """Image blocks (Anthropic `image` or OpenAI `image_url`) as `image_url` parts."""
    found: list[Block] = []
    for block in content if isinstance(content, list) else []:
        if not isinstance(block, dict):
            continue
        if block.get("type") == "image_url":
            found.append(block)
        elif block.get("type") == "image":
            source = block.get("source") or {}
            if source.get("type") == "base64":
                uri = (
                    f"data:{source.get('media_type', 'image/jpeg')};base64,{source.get('data', '')}"
                )
            else:
                uri = str(source.get("url", ""))
            if uri:
                found.append({"type": "image_url", "image_url": {"url": uri}})
    return found


def _flat(content: object, vision: bool = False) -> str:
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return "" if content is None else str(content)
    parts = []
    for block in content:
        if not isinstance(block, dict):
            parts.append(str(block))
        elif block.get("type") == "text":
            parts.append(str(block.get("text", "")))
        elif block.get("type") in {"image", "image_url"}:
            parts.append(SEE_BELOW if vision else NO_IMAGES)
    return "\n".join(part for part in parts if part)


def _function(tool: dict[str, object]) -> Block:
    return {
        "type": "function",
        "function": {
            "name": _safe(str(tool["name"])),
            "description": tool.get("description", ""),
            "parameters": tool["input_schema"],
        },
    }


def _safe(name: str) -> str:
    """files.write -> files__write. Reversed through the map built per request."""
    return re.sub(r"[^A-Za-z0-9_-]", "__", name)


def _to_blocks(message: Block, original: dict[str, str]) -> list[Block]:
    blocks: list[Block] = []
    if text := (message.get("content") or "").strip():
        blocks.append({"type": "text", "text": text})
    for call in message.get("tool_calls") or []:
        function = call.get("function") or {}
        name = str(function.get("name"))
        blocks.append(
            {
                "type": "tool_use",
                "id": call.get("id"),
                "name": original.get(name, name),
                "input": _arguments(function.get("arguments")),
            }
        )
    return blocks


def _arguments(raw: object) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    try:
        parsed = json.loads(str(raw or "{}"))
    except json.JSONDecodeError:
        log.warning("model sent tool arguments that are not JSON: %.200s", raw)
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _with(context: list[ContextItem], prompt: str) -> str:
    if not context:
        return prompt
    blocks = "\n\n".join(f"[{item.source}]\n{item.text}" for item in context)
    return f"{blocks}\n\n{prompt}"
