"""A temporary model for one employee, and the history of model lists."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from aos.app.ai.ladder import ModelLadder
from aos.app.ai.registry import AiError, AiRegistry
from aos.app.intake.model_command import ModelCommand
from aos.domain.ai.registry import ModelEntry
from aos.domain.team.members import roster
from aos.ports.channel import InboundMessage
from aos.ports.model import Completion, ModelUnavailable
from tests.unit.sample_models import add_sample_models
from tests.unit.test_intake import NOW
from tests.unit.test_intake import build as build_intake
from tests.unit.test_model_ladder import Keys, Repo

KIMI = "nvidia:moonshotai/kimi-k3.1-pro"
LAGUNA = "nvidia:poolside/laguna-xs-2.1"
LIGHTNING = "nvidia:nvidia/nemotron-3.5-lightning-30b-a3b"
STEADY = "nvidia:sample/steady-70b"
START = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
MEMBERS = tuple(m.key for m in roster("Boss"))


class World:
    def __init__(self, broken: set[str] | None = None) -> None:
        self.at = START
        self.broken = broken or set()
        self.asked: list[str] = []
        self.repo = Repo()
        self.registry = AiRegistry(
            self.repo,  # type: ignore[arg-type]
            Keys({"nvidia_api_key": "k"}),
            lambda p, k: None,  # type: ignore[arg-type,return-value]
            MEMBERS,
            now=lambda: self.at,
        )
        self.registry.seed()
        add_sample_models(self.registry)
        self.ladder = ModelLadder(
            "engineer",
            self.registry,
            lambda provider, model, key: _Adapter(self, model.model_id),
            lambda m, s, t: Completion(text="global", provider="global"),
        )

    def say(self) -> Completion:
        return self.ladder([], "")


class _Adapter:
    def __init__(self, world: World, model: str) -> None:
        self.world, self.model = world, model

    def converse(
        self,
        messages: object,
        system: str = "",
        tools: object = None,
        timeout_s: float | None = None,
    ) -> Completion:
        if self.model in self.world.broken:
            raise ModelUnavailable("503")
        return Completion(text=self.model, provider=self.model)


def test_set_override_puts_the_model_first_and_the_list_follows() -> None:
    w = World()
    assert w.say().text == "moonshotai/kimi-k3.1-pro"
    held, model = w.registry.set_override("engineer", "steady", 120)
    assert model.ref == STEADY
    assert held.expires_at == START + timedelta(hours=2)
    assert w.say().text == "sample/steady-70b"
    refs = [r.model.ref for r in w.registry.ladder("engineer")]
    assert refs == [STEADY, KIMI, LAGUNA, LIGHTNING]
    assert w.registry.assignments()["engineer"] == [
        KIMI,
        LAGUNA,
        LIGHTNING,
    ]  # the saved list is untouched


def test_expired_override_is_ignored_and_deleted() -> None:
    w = World()
    w.registry.set_override("engineer", "steady", 120)
    w.at = START + timedelta(hours=2, seconds=1)
    assert w.say().text == "moonshotai/kimi-k3.1-pro"
    assert w.repo.overrides() == []


def test_default_is_four_hours_and_more_than_a_day_is_refused() -> None:
    w = World()
    held, _ = w.registry.set_override("qa", "kimi")
    assert held.expires_at == START + timedelta(hours=4)
    with pytest.raises(AiError, match="24 hours"):
        w.registry.set_override("qa", "kimi", 25 * 60)


def test_clear_one_and_clear_all() -> None:
    w = World()
    w.registry.set_override("engineer", "steady")
    w.registry.set_override("qa", "kimi")
    assert w.registry.clear_override("engineer") == 1
    assert [o.member for o in w.registry.overrides()] == ["qa"]
    assert w.registry.clear_override() == 1
    assert w.registry.overrides() == []


def test_ambiguous_and_unknown_models_set_nothing() -> None:
    w = World()
    with pytest.raises(AiError) as caught:
        w.registry.set_override("engineer", "nemotron")
    assert "Nemotron 3.5 Lightning" in str(caught.value)
    assert "Nemotron 3.5 VL" in str(caught.value)
    with pytest.raises(AiError, match="no model matches"):
        w.registry.set_override("engineer", "gpt")
    assert w.repo.overrides() == []


def test_disabled_model_and_provider_are_refused_with_the_reason() -> None:
    w = World()
    w.registry.set_model_enabled(STEADY, enabled=False)
    with pytest.raises(AiError, match="Steady 70B is disabled"):
        w.registry.set_override("engineer", "steady")
    w.registry.set_model_enabled(STEADY, enabled=True)
    w.registry.update_provider(
        "nvidia", "NVIDIA", "https://integrate.api.nvidia.com/v1", enabled=False
    )
    with pytest.raises(AiError, match="provider of Steady 70B is disabled"):
        w.registry.set_override("engineer", "steady")


def test_a_model_without_chat_is_refused() -> None:
    w = World()
    w.repo.save_model(ModelEntry("nvidia", "some/embedder", "Embedder", ()))
    with pytest.raises(AiError, match="not a chat model"):
        w.registry.set_override("engineer", "embedder")


def test_failing_override_falls_back_to_the_list_and_says_so() -> None:
    w = World(broken={"sample/steady-70b"})
    w.registry.set_override("engineer", "steady")
    done = w.say()
    assert done.text == "moonshotai/kimi-k3.1-pro"
    assert "Steady 70B failed" in done.fell_back_from


def test_override_survives_a_restart() -> None:
    w = World()
    w.registry.set_override("engineer", "steady")
    again = AiRegistry(
        w.repo,  # type: ignore[arg-type]
        Keys({"nvidia_api_key": "k"}),
        lambda p, k: None,  # type: ignore[arg-type,return-value]
        MEMBERS,
        now=lambda: w.at,
    )
    assert [o.model_ref for o in again.overrides()] == [STEADY]


def test_changed_list_is_written_to_history_and_restore_brings_it_back() -> None:
    w = World()
    before = w.registry.assignments()["qa"]
    w.registry.set_ladder("qa", [KIMI])
    (entry,) = [h for h in w.registry.history("qa") if h.source == "control center"]
    assert list(entry.refs) == before
    w.registry.restore(entry.id)
    assert w.registry.assignments()["qa"] == before
    sources = [h.source for h in w.registry.history("qa")]
    assert sources.count("restore") == 1  # the replaced list is kept
    assert entry.id in {h.id for h in w.registry.history("qa")}  # and so is the old version


def test_restore_skips_models_that_are_gone_and_names_them() -> None:
    w = World()
    w.registry.set_ladder("qa", [KIMI])
    entry = next(h for h in w.registry.history("qa") if h.source == "control center")
    w.repo.delete_model(LIGHTNING)
    kept, skipped = w.registry.restore(entry.id)
    assert skipped == [LIGHTNING]
    assert kept == [KIMI]
    with pytest.raises(AiError, match="no saved version"):
        w.registry.restore(9999)


def test_history_keeps_the_newest_fifty() -> None:
    w = World()
    for i in range(60):
        w.registry.set_ladder("qa", [KIMI] if i % 2 else [LIGHTNING])
    assert len(w.registry.history("qa")) == 50


def test_shared_lists_have_history_too() -> None:
    w = World()
    w.registry.set_ladder("default", [KIMI])
    w.registry.set_ladder("default", [LIGHTNING])
    assert list(w.registry.history("default")[0].refs) == [KIMI]


class TestCommand:
    def command(self, w: World) -> ModelCommand:
        return ModelCommand(w.registry, lambda: roster("Boss"), ZoneInfo("UTC"), lambda: w.at)

    def test_show_lists_first_models_and_the_override_with_its_expiry(self) -> None:
        w = World()
        cmd = self.command(w)
        shown = cmd.run("")
        assert "Kimi K3.1 Pro" in shown
        assert "override" not in shown
        cmd.run("cto steady for 2h")
        assert "override: Steady 70B until 14:00" in cmd.run("")

    def test_set_replies_with_the_expiry_and_clear_forms_work(self) -> None:
        w = World()
        cmd = self.command(w)
        said = cmd.run("cto steady for 2h")
        assert "Steady 70B" in said
        assert "14:00" in said
        assert w.say().text.startswith("sample/steady")
        assert "back on the saved list" in cmd.run("cto auto")
        assert "Nothing was switched" in cmd.run("auto")
        cmd.run("qa kimi for 30m")
        assert w.registry.overrides()[0].expires_at == START + timedelta(minutes=30)
        assert "back on its saved list" in cmd.run("auto")

    def test_people_match_by_key_first_name_or_title_word(self) -> None:
        w = World()
        cmd = self.command(w)
        for word, key in (
            ("dev", "engineer"), ("engineer", "engineer"), ("ananya", "qa"), ("qa", "qa"),
            ("manager", "manager"), ("meera", "manager"), ("zoya", "producer"),
            ("producer", "producer"), ("chief", "chief"), ("ceo", "chief"),
        ):  # fmt: skip
            cmd.run(f"{word} kimi")
            assert [o.member for o in w.registry.overrides()] == [key], word
            cmd.run("auto")

    def test_unknown_person_and_ambiguous_model_get_a_list_of_choices(self) -> None:
        w = World()
        cmd = self.command(w)
        assert "nobody is called 'bob'" in cmd.run("bob kimi")
        said = cmd.run("cto nemotron")
        assert "more than one model" in said
        assert "Nemotron 3.5 Lightning" in said
        assert w.registry.overrides() == []

    def test_router_answers_slash_model_and_the_menu_lists_it(self) -> None:
        from aos.ports.channel import SLASH_COMMANDS

        assert "model" in dict(SLASH_COMMANDS)
        w = World()
        intake, _, _ = build_intake()
        intake = replace(intake, models=self.command(w))
        replies: list[str] = []
        intake.handle(
            InboundMessage("telegram", "1", "42", "/model cto steady for 2h", received_at=NOW),
            replies.append,
        )
        assert "Steady 70B first until 14:00" in replies[-1]


class TestApi:
    def client(self, w: World) -> tuple[object, dict[str, str]]:
        from types import SimpleNamespace

        from fastapi import FastAPI
        from fastapi.testclient import TestClient

        from aos.entrypoints.api.ai_api import register_ai_api

        runtime = SimpleNamespace(
            ai=w.registry,
            settings=SimpleNamespace(server=SimpleNamespace(port=8765), agent_name="Boss"),
        )
        app = FastAPI()
        register_ai_api(app, runtime)  # type: ignore[arg-type]
        return TestClient(app, base_url="http://127.0.0.1:8765"), {
            "Origin": "http://127.0.0.1:8765"
        }

    def test_overrides_are_listed_in_the_registry_and_cleared(self) -> None:
        w = World()
        web, own = self.client(w)
        w.registry.set_override("engineer", "steady", 60)
        body = web.get("/api/ai").json()  # type: ignore[attr-defined]
        engineer = next(e for e in body["employees"] if e["key"] == "engineer")
        assert engineer["override"]["model"] == STEADY
        assert engineer["override"]["expires_at"].startswith("2026-12-05T13:00")
        listed = web.get("/api/ai/overrides").json()["overrides"]  # type: ignore[attr-defined]
        assert [o["member"] for o in listed] == ["engineer"]
        gone = web.delete("/api/ai/overrides/engineer", headers=own)  # type: ignore[attr-defined]
        assert gone.json()["ok"] is True
        assert web.get("/api/ai/overrides").json()["overrides"] == []  # type: ignore[attr-defined]

    def test_history_and_restore(self) -> None:
        w = World()
        web, own = self.client(w)
        before = w.registry.assignments()["qa"]
        web.post("/api/ai/employees/qa", json={"models": [KIMI]}, headers=own)  # type: ignore[attr-defined]
        rows = web.get("/api/ai/history?member=qa").json()["history"]  # type: ignore[attr-defined]
        entry = next(r for r in rows if r["source"] == "control center")
        assert entry["models"] == before
        done = web.post(f"/api/ai/history/{entry['id']}/restore", headers=own)  # type: ignore[attr-defined]
        assert done.json()["ok"] is True
        assert w.registry.assignments()["qa"] == before
        refused = web.post("/api/ai/history/999/restore", headers=own)  # type: ignore[attr-defined]
        assert refused.status_code == 400
        assert web.get("/api/ai/history?member=nobody").status_code == 400  # type: ignore[attr-defined]
