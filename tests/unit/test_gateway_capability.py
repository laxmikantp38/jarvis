"""Images go to a model that can see, a default list, and the model test."""

from __future__ import annotations

import json

import pytest

from aos.adapters.model.nvidia import OpenAICompatibleProvider
from aos.app.ai.images import NO_SIGHT, has_image
from aos.app.ai.ladder import ModelLadder
from aos.app.ai.model_test import run_model_test
from aos.app.ai.registry import AiRegistry
from aos.app.ai.seeds import VISION_MODEL
from aos.domain.ai.registry import DEFAULT_LIST, VISION_LIST, AiError
from aos.ports.model import Completion, ModelUnavailable
from tests.unit.sample_models import add_sample_models
from tests.unit.test_model_ladder import Keys, Repo

IMAGE = {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": "AA=="}}
SEEN = [{"role": "user", "content": [{"type": "text", "text": "look"}, IMAGE]}]
VL = f"nvidia:{VISION_MODEL}"


class Spy:
    def __init__(self, model: str, seen: list[tuple[str, object]], broken: set[str]) -> None:
        self.model, self.seen, self.broken = model, seen, broken

    def converse(self, messages, system="", tools=None, timeout_s=None):  # type: ignore[no-untyped-def]
        self.seen.append((self.model, messages))
        if self.model in self.broken:
            raise ModelUnavailable("down")
        return Completion(text=json.dumps([{"type": "text", "text": "red"}]), provider=self.model)


def make(broken: set[str] | None = None, key: str = "k"):  # type: ignore[no-untyped-def]
    seen: list[tuple[str, object]] = []
    repo = Repo()
    registry = AiRegistry(repo, Keys({"nvidia_api_key": key}), lambda p, k: None, ("engineer",))  # type: ignore[arg-type,return-value]
    registry.seed()
    add_sample_models(registry)
    ladder = ModelLadder(
        "engineer",
        registry,
        lambda provider, model, k: Spy(model.model_id, seen, broken or set()),
        lambda m, s, t: Completion(text="global", provider="global"),
    )
    return ladder, registry, seen


def test_text_turn_is_unchanged() -> None:
    ladder, _, seen = make()
    assert ladder([{"role": "user", "content": "hi"}]).text.count("red") == 1
    assert seen[0][0] == "moonshotai/kimi-k3.1-pro"


def test_image_turn_skips_text_only_and_uses_vision_list() -> None:
    ladder, _, seen = make()
    done = ladder(SEEN)
    assert [m for m, _ in seen] == [VISION_MODEL]
    assert done.answered_by == "Nemotron 3.5 VL"
    assert "cannot see images" in done.fell_back_from


def test_members_own_vision_rung_comes_first() -> None:
    ladder, registry, seen = make()
    registry.add_model("anthropic", "claude-x", "X", ["chat", "vision"])
    registry.set_ladder("engineer", ["anthropic:claude-x", "nvidia:moonshotai/kimi-k3.1-pro"])
    registry._keys.set("anthropic_api_key", "k")  # type: ignore[attr-defined]
    ladder(SEEN)
    assert [m for m, _ in seen] == ["claude-x"]


def test_no_vision_anywhere_runs_text_only_with_placeholder() -> None:
    ladder, registry, seen = make()
    registry.set_ladder(VISION_LIST, [])
    done = ladder(SEEN)
    assert done.text
    assert seen[0][0] == "moonshotai/kimi-k3.1-pro"
    assert NO_SIGHT in json.dumps(seen[0][1])
    assert not has_image(seen[0][1])  # type: ignore[arg-type]


def test_failing_vision_rung_falls_to_placeholder() -> None:
    ladder, _, seen = make({VISION_MODEL})
    ladder(SEEN)
    assert [m for m, _ in seen] == [VISION_MODEL, "moonshotai/kimi-k3.1-pro"]


def test_empty_member_list_uses_default_list() -> None:
    ladder, registry, seen = make()
    registry.set_ladder("engineer", [])
    registry.set_ladder(DEFAULT_LIST, ["nvidia:sample/steady-70b"])
    ladder([{"role": "user", "content": "hi"}])
    assert seen[0][0] == "sample/steady-70b"
    registry.set_ladder(DEFAULT_LIST, [])
    assert ladder([{"role": "user", "content": "hi"}]).text == "global"


def test_vision_list_refuses_text_only_model() -> None:
    _, registry, _ = make()
    with pytest.raises(AiError, match="cannot see"):
        registry.set_ladder(VISION_LIST, ["nvidia:moonshotai/kimi-k3.1-pro"])


def test_model_test_records_every_part() -> None:
    _, registry, _ = make()
    build = lambda provider, model, k: Spy(model.model_id, [], set())  # noqa: E731
    result = run_model_test(registry, build, VL)  # type: ignore[arg-type]
    assert result["chat"] is True
    assert result["tools"] is False  # the spy never calls a tool
    assert result["vision"] is True
    assert registry.find_model(VL).verified == result


def test_model_test_never_raises_on_provider_error() -> None:
    _, registry, _ = make()
    build = lambda provider, model, k: Spy(model.model_id, [], {model.model_id})  # noqa: E731
    result = run_model_test(registry, build, VL)  # type: ignore[arg-type]
    assert result["chat"] is False
    assert "down" in result["errors"]["chat"]  # type: ignore[index]


def test_adapter_sends_image_url_and_thinking_flag_only_when_marked() -> None:
    sent: list[dict[str, object]] = []

    class Capture(OpenAICompatibleProvider):
        def _send(self, request, timeout_s=None):  # type: ignore[no-untyped-def]
            sent.append(request)
            return {"choices": [{"message": {"content": "ok"}}]}

    Capture(api_key="k", vision=True, no_thinking=True).converse(SEEN)
    Capture(api_key="k").converse([{"role": "user", "content": "hi"}])
    first = json.dumps(sent[0])
    assert "data:image/jpeg;base64,AA==" in first
    assert sent[0]["chat_template_kwargs"] == {"enable_thinking": False}
    assert sent[1]["chat_template_kwargs"] == {"enable_thinking": True}
