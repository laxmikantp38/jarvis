"""Fit a run's prompt to a working budget before each model call.

Pure functions, no model and no tokenizer: the size of a prompt is estimated from its
characters (about four per token, a flat 1,500 per image). What the current step needs is never
cut: the system prompt, the current request and the newest round (the last assistant turn and the
tool results answering it). Everything older gives way, oldest first: tool results are shortened
and old images removed, then the earliest conversation turns are dropped. Results are shortened,
never deleted, so every tool call keeps its answer.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterable
from typing import Any, Protocol

log = logging.getLogger(__name__)

Block = dict[str, object]

CHARS_PER_TOKEN = 4
IMAGE_TOKENS = 1500
KEEP_CHARS = 800
"""What an older, shortened tool result keeps."""
MIN_BUDGET = 4000
RESULT_CAP = 10_000
HEAD_SHARE = 0.8
"""A result capped on arrival keeps this share of the cap from its start, the rest from its end."""
IMAGE_GONE = "[earlier image removed to save room]"
SHORTENED = "[shortened to save room: {n} characters left out; run the tool again if you need them]"
SHORTENED_MARK = "[shortened to save room:"
CLOSE_TAG = "</untrusted-content>"
OPEN_TAG = "<untrusted-content>"


class Sizing(Protocol):
    working_tokens: int
    reserve_tokens: int


def budget_for(limits: Iterable[int | None], settings: Sizing) -> int:
    """Smaller of the working cap and the smallest real model limit, less the answer room."""
    known = [n for n in limits if n]
    cap = min([settings.working_tokens, *known])
    return max(MIN_BUDGET, cap - settings.reserve_tokens)


def cap_result(text: str, cap: int = RESULT_CAP) -> str:
    """A result as it arrives: head and tail kept, the middle left out with a count."""
    if cap <= 0 or len(text) <= cap:
        return text
    head = int(cap * HEAD_SHARE)
    tail = cap - head
    left_out = len(text) - head - tail
    middle = f"\n[... {left_out} characters left out of the middle ...]\n"
    return text[:head] + middle + (text[-tail:] if tail else "")


def estimate(messages: list[Block], system: str, tools: list[Block]) -> int:
    chars = len(system) + len(json.dumps(tools, ensure_ascii=False, default=str))
    images = 0
    for message in messages:
        text, pictures = _measure(message.get("content"))
        chars += text
        images += pictures
    return chars // CHARS_PER_TOKEN + images * IMAGE_TOKENS


def fit(messages: list[Block], system: str, tools: list[Block], budget: int) -> int:
    """Shrink `messages` in place until the estimate fits `budget`; returns the tokens removed."""
    before = estimate(messages, system, tools)
    if budget <= 0 or before <= budget:
        return 0
    over = before - budget
    protected = _newest_round(messages)
    over = _shorten_results(messages, protected, over)
    if over > 0:
        over = _drop_turns(messages, over)
    after = estimate(messages, system, tools)
    if after > budget:
        log.info("prompt of about %d tokens is over its budget of %d; sent as it is", after, budget)
    return before - after


# --- results ----------------------------------------------------------------


def _newest_round(messages: list[Block]) -> int:
    """Index where the newest round starts: its assistant turn, then the results to it."""
    for index in range(len(messages) - 1, -1, -1):
        if messages[index].get("role") == "assistant":
            return index
    return len(messages)


def _shorten_results(messages: list[Block], protected: int, over: int) -> int:
    for message in messages[:protected]:
        content = message.get("content")
        if message.get("role") != "user" or not isinstance(content, list):
            continue
        for position, block in enumerate(content):
            if over <= 0:
                return over
            if isinstance(block, dict) and block.get("type") == "tool_result":
                smaller = _shrunk(block)
                over -= _tokens(block) - _tokens(smaller)
                content[position] = smaller
    return over


def _shrunk(block: Block) -> Block:
    body = block.get("content")
    if isinstance(body, str):
        return {**block, "content": _shortened(body)}
    if isinstance(body, list):
        parts: list[Block] = []
        for part in body:
            if isinstance(part, dict) and part.get("type") == "image":
                parts.append({"type": "text", "text": IMAGE_GONE})
            elif isinstance(part, dict) and part.get("type") == "text":
                parts.append({**part, "text": _shortened(str(part.get("text", "")))})
            else:
                parts.append(part)
        return {**block, "content": parts}
    return block


def _shortened(text: str) -> str:
    if SHORTENED_MARK in text:
        return text
    contained = OPEN_TAG in text[:KEEP_CHARS] and text.rstrip().endswith(CLOSE_TAG)
    keep = len(text) - len(CLOSE_TAG) - 1 if contained else len(text)
    if keep <= KEEP_CHARS:
        return text
    marker = SHORTENED.format(n=keep - KEEP_CHARS)
    shortened = text[:KEEP_CHARS] + "\n" + marker
    return shortened + "\n" + CLOSE_TAG if contained else shortened


# --- earlier turns ----------------------------------------------------------


def _drop_turns(messages: list[Block], over: int) -> int:
    """Drop the oldest earlier turns; the last plain message of the lead is the request."""
    lead = 0
    while lead < len(messages) and isinstance(messages[lead].get("content"), str):
        lead += 1
    droppable = lead - 1
    dropped = 0
    while over > 0 and dropped + 2 <= droppable:
        over -= sum(_measure_tokens(m) for m in messages[dropped : dropped + 2])
        dropped += 2
    del messages[:dropped]
    return over


# --- measuring --------------------------------------------------------------


def _measure_tokens(message: Block) -> int:
    text, pictures = _measure(message.get("content"))
    return text // CHARS_PER_TOKEN + pictures * IMAGE_TOKENS


def _tokens(block: Block) -> int:
    text, pictures = _measure(block)
    return text // CHARS_PER_TOKEN + pictures * IMAGE_TOKENS


def _measure(content: Any) -> tuple[int, int]:
    """(characters, images) of a message body, a block, or a list of blocks."""
    if isinstance(content, str):
        return len(content), 0
    if isinstance(content, list):
        chars = images = 0
        for item in content:
            text, pictures = _measure(item)
            chars += text
            images += pictures
        return chars, images
    if isinstance(content, dict):
        if content.get("type") == "image":
            return 0, 1
        if content.get("type") == "text":
            return len(str(content.get("text", ""))), 0
        if content.get("type") == "tool_result":
            return _measure(content.get("content"))
        return len(json.dumps(content, ensure_ascii=False, default=str)), 0
    return 0, 0
