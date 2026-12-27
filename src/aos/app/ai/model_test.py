"""Ask a model three tiny questions and record what really worked.

Chat, a tool call and (for models marked as seeing) a picture. The prompts are
fixed and the picture is generated here, so no owner data is ever sent. It runs
only when the owner asks, and never raises: a failing part is reported as such.
"""

from __future__ import annotations

import base64
import io
import json
import logging
import time
from collections.abc import Callable
from datetime import UTC, datetime

from PIL import Image

from aos.app.ai.ladder import Build, Converser, run_within
from aos.app.ai.registry import AiRegistry
from aos.domain.ai.registry import AiError, ModelEntry, Provider
from aos.ports.model import Completion

log = logging.getLogger(__name__)

PART_TIMEOUT_S = 60.0
CHAT_PROMPT = "Reply with the single word: ready"
TOOL_PROMPT = "Call the tool report_number with the number 7. Do not answer in words."
SEE_PROMPT = "What colour fills this whole picture? Answer with one word."
TOOL: dict[str, object] = {
    "name": "report_number",
    "description": "Report a number.",
    "input_schema": {
        "type": "object",
        "properties": {"number": {"type": "integer"}},
        "required": ["number"],
    },
}


def _blocks(done: Completion) -> list[dict[str, object]]:
    try:
        found = json.loads(done.text)
    except json.JSONDecodeError:
        return [{"type": "text", "text": done.text}]
    return [b for b in found if isinstance(b, dict)] if isinstance(found, list) else []


def _text(done: Completion) -> str:
    return " ".join(str(b.get("text", "")) for b in _blocks(done) if b.get("type") == "text")


def test_picture() -> dict[str, object]:
    """A generated 64x64 solid red picture, as an Anthropic-style image block."""
    buffer = io.BytesIO()
    Image.new("RGB", (64, 64), (230, 20, 20)).save(buffer, format="PNG")
    return {
        "type": "image",
        "source": {
            "type": "base64",
            "media_type": "image/png",
            "data": base64.standard_b64encode(buffer.getvalue()).decode("ascii"),
        },
    }


def _part(  # noqa: PLR0913, PLR0917 - one part's facts
    adapter: Converser,
    messages: list[dict[str, object]],
    tools: list[dict[str, object]] | None,
    judge: Callable[[Completion], bool],
    errors: dict[str, str],
    name: str,
) -> bool:
    try:
        done = run_within(
            lambda: adapter.converse(messages, "", tools, timeout_s=PART_TIMEOUT_S),
            PART_TIMEOUT_S,
        )
    except Exception as failure:  # a provider error is an answer for this part
        errors[name] = str(failure)[:300]
        return False
    if judge(done):
        return True
    errors[name] = "the model answered, but not as asked"
    return False


def run_model_test(
    registry: AiRegistry,
    build: Build,
    ref: str,
    clock: Callable[[], float] = time.monotonic,
) -> dict[str, object]:
    """Test one registered model and save the result on it. Raises only AiError for a bad ref."""
    model: ModelEntry = registry.find_model(ref)
    provider: Provider | None = next(
        (p for p in registry.providers() if p.id == model.provider_id), None
    )
    errors: dict[str, str] = {}
    started = clock()
    result: dict[str, object] = {"chat": False, "tools": False, "vision": None}
    key = registry.key_of(provider) if provider else ""
    if provider is None or not key:
        errors["chat"] = "no key stored for this model's provider"
    else:
        try:
            adapter = build(provider, model, key)
            ask: list[dict[str, object]] = [{"role": "user", "content": CHAT_PROMPT}]
            result["chat"] = _part(
                adapter, ask, None, lambda d: bool(_text(d).strip()), errors, "chat"
            )
            result["tools"] = _part(
                adapter,
                [{"role": "user", "content": TOOL_PROMPT}],
                [TOOL],
                lambda d: any(b.get("type") == "tool_use" for b in _blocks(d)),
                errors,
                "tools",
            )
            if model.sees:
                look: list[dict[str, object]] = [
                    {
                        "role": "user",
                        "content": [test_picture(), {"type": "text", "text": SEE_PROMPT}],
                    }
                ]
                result["vision"] = _part(
                    adapter, look, None, lambda d: "red" in _text(d).lower(), errors, "vision"
                )
        except Exception as failure:  # building the adapter must not break the page either
            log.warning("model test could not start: %s", type(failure).__name__)
            errors["chat"] = f"could not start the test ({type(failure).__name__})"
    if provider is not None and result["chat"]:
        registry.retired.answered(provider, ref)
    result["latency_ms"] = int((clock() - started) * 1000)
    result["checked_at"] = datetime.now(UTC).isoformat(timespec="seconds")
    result["errors"] = errors
    try:
        registry.set_model_verified(ref, result)
    except AiError:
        raise
    except Exception:
        log.warning("could not save the model test result", exc_info=True)
    return result
