"""Retired models (404/410), the short cap for simple requests, the swap and the refresh."""

from __future__ import annotations

import importlib.util
import io
import urllib.error
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from aos.adapters.model import nvidia
from aos.app.ai import refresh
from aos.app.ai.ladder import ModelLadder
from aos.app.ai.model_test import run_model_test
from aos.app.ai.registry import AiRegistry
from aos.app.ai.retired import SKIP_S, RetiredModels, suggest_replacement
from aos.app.ai.usage import UsageRecorder
from aos.domain.ai.registry import QUICK_LIST, SHORT_TIMEOUT_S, ModelEntry, ProbeResult, Provider
from aos.domain.ai.usage import Attempt, Outcome
from aos.entrypoints.api.ai_retired_api import retirement_rows
from aos.ports.model import Completion, ModelRetired, ModelUnavailable
from tests.unit.test_model_ladder import Keys, Repo

VL = "nvidia:nvidia/nemotron-3.5-super-vl-120b-a12b"
LAGUNA = "nvidia:poolside/laguna-xs-2.1"
KIMI = "nvidia:moonshotai/kimi-k3.1-pro"
ROOT = Path(__file__).resolve().parents[2]


def _id(ref: str) -> str:
    return ref.split(":", 1)[1]


class Rig:
    def __init__(self, path: Path | None = None, *, listing: bool = True) -> None:
        self.now = 1_000_000.0
        self.calls: list[tuple[str, float | None]] = []
        self.gone: set[str] = set()
        self.listing = listing
        self.rows: list[Attempt] = []
        self.notices: list[str] = []
        self.repo = Repo()
        self.registry = AiRegistry(
            self.repo,
            Keys({"nvidia_api_key": "k"}),  # type: ignore[arg-type]
            self.probe,
            ("engineer",),
        )
        self.registry.retired = self.store(path)
        self.registry.seed()
        self.registry.set_ladder("engineer", [KIMI, LAGUNA])
        ledger = type("Ledger", (), {"record": lambda _, a: self.rows.append(a)})()
        recorder = UsageRecorder(ledger, lambda: "job", lambda: datetime.now(UTC))
        self.ladder = ModelLadder(
            "engineer",
            self.registry,
            lambda provider, model, key: self.adapter(model.model_id),
            lambda m, s, t: Completion(text="global", provider="global"),
            recorder,
        )

    def store(self, path: Path | None) -> RetiredModels:
        store = RetiredModels(path, clock=lambda: self.now)
        store.on_new = lambda provider, model: self.notices.append(model.ref)
        return store

    def probe(self, provider: Provider, key: str) -> ProbeResult:
        return ProbeResult(ok=self.listing, message="", models=("any",) if self.listing else ())

    def adapter(self, model: str) -> Any:
        rig = self

        class Adapter:
            def converse(
                self,
                messages: object,
                system: str = "",
                tools: object = None,
                timeout_s: Any = None,
            ) -> Completion:
                rig.calls.append((model, timeout_s))
                if model in rig.gone:
                    raise ModelRetired("the model refused the request (404): gone")
                return Completion(text=model, provider=model)

        return Adapter()

    def asked(self) -> list[str]:
        return [model for model, _ in self.calls]


def test_a_404_skips_the_model_for_a_day_and_is_not_a_failure(tmp_path: Path) -> None:
    rig = Rig(tmp_path / "retired.json")
    rig.gone.add(_id(KIMI))
    done = rig.ladder([], "")
    assert done.text == _id(LAGUNA)
    assert "retired by the provider" in done.fell_back_from
    assert [r.outcome for r in rig.rows] == [Outcome.SKIPPED, Outcome.OK]
    rig.calls.clear()
    rig.ladder([], "")
    assert rig.asked() == [_id(LAGUNA)]
    assert rig.notices == [KIMI]


def test_the_mark_survives_a_restart_and_is_tried_once_after_a_day(tmp_path: Path) -> None:
    path = tmp_path / "retired.json"
    rig = Rig(path)
    rig.gone.add(_id(KIMI))
    rig.ladder([], "")
    rig.registry.retired = rig.store(path)
    rig.calls.clear()
    rig.ladder([], "")
    assert rig.asked() == [_id(LAGUNA)]
    rig.now += SKIP_S + 1
    rig.calls.clear()
    rig.ladder([], "")
    rig.ladder([], "")
    assert rig.asked() == [_id(KIMI), _id(LAGUNA), _id(LAGUNA)]
    assert rig.notices == [KIMI], "one notice per model"
    rig.now += SKIP_S + 1
    rig.gone.clear()
    assert rig.ladder([], "").text == _id(KIMI)
    assert not rig.registry.retired.retired(rig.registry.providers()[0], KIMI)


def test_a_404_with_no_sign_the_provider_works_marks_nothing() -> None:
    rig = Rig(listing=False)
    rig.gone.update({_id(KIMI), _id(LAGUNA)})
    with pytest.raises(ModelUnavailable):
        rig.ladder([], "")
    assert [r.outcome for r in rig.rows] == [Outcome.FAILED, Outcome.FAILED]
    assert rig.notices == []


def test_a_recent_answer_from_another_model_is_enough_proof() -> None:
    rig = Rig(listing=False)
    rig.registry.set_ladder("engineer", [LAGUNA])
    rig.ladder([], "")
    rig.registry.set_ladder("engineer", [KIMI, LAGUNA])
    rig.gone.add(_id(KIMI))
    rig.ladder([], "")
    assert rig.notices == [KIMI]


def test_every_model_retired_says_so() -> None:
    rig = Rig()
    rig.gone.update({_id(KIMI), _id(LAGUNA)})
    for _ in range(2):
        with pytest.raises(ModelUnavailable, match="retired by the provider"):
            rig.ladder([], "")
    assert len(rig.calls) == 2


def test_a_changed_address_drops_the_mark() -> None:
    rig = Rig()
    rig.gone.add(_id(KIMI))
    rig.ladder([], "")
    rig.registry.update_provider("nvidia", "NVIDIA", "https://other.example/v1", enabled=True)
    rig.gone.clear()
    assert rig.ladder([], "").text == _id(KIMI)


def test_a_passing_model_test_clears_the_mark() -> None:
    rig = Rig()
    rig.gone.add(_id(KIMI))
    rig.ladder([], "")
    rig.gone.clear()
    adapter = rig.adapter(_id(KIMI))
    adapter.converse = lambda *a, **k: Completion(
        text='[{"type": "text", "text": "ready"}]', provider="x"
    )
    run_model_test(rig.registry, lambda p, m, k: adapter, KIMI)
    assert not rig.registry.retired.retired(rig.registry.providers()[0], KIMI)


@pytest.mark.parametrize("status", [404, 410])
def test_the_adapter_names_a_gone_model(monkeypatch: pytest.MonkeyPatch, status: int) -> None:
    def refuse(*args: object, **kwargs: object) -> None:
        raise urllib.error.HTTPError("u", status, "gone", {}, io.BytesIO(b"gone"))  # type: ignore[arg-type]

    monkeypatch.setattr(nvidia.urllib.request, "urlopen", refuse)
    with pytest.raises(ModelRetired):
        nvidia.OpenAICompatibleProvider("k").converse([{"role": "user", "content": "hi"}])


def test_a_simple_request_waits_less_while_another_model_is_left() -> None:
    rig = Rig()
    rig.registry.set_ladder(QUICK_LIST, [KIMI])
    rig.ladder([], "", prefer=QUICK_LIST)
    rig.registry.set_ladder("engineer", [KIMI])
    rig.ladder([], "", prefer=QUICK_LIST)
    rig.ladder([], "")
    assert [limit for _, limit in rig.calls] == [SHORT_TIMEOUT_S, 300, 300]


def test_the_page_offers_a_replacement_and_the_swap_changes_every_list() -> None:
    rig = Rig()
    rig.gone.add(_id(KIMI))
    rig.ladder([], "")
    rows = retirement_rows(rig.registry, [{"ref": m.ref} for m in rig.registry.models()])
    by_ref = {r["ref"]: r for r in rows}
    assert by_ref[KIMI]["retired"] is True
    assert by_ref[KIMI]["replacement"] == {"ref": VL, "label": "Nemotron 3.5 VL"}
    assert rig.registry.assignments()["engineer"] == [KIMI, LAGUNA], "nothing changes by itself"
    changed = rig.registry.swap_model(KIMI, VL)
    assert "engineer" in changed
    assert rig.registry.assignments()["engineer"] == [VL, LAGUNA]
    assert any(KIMI in h.refs for h in rig.registry.history("engineer"))


def test_no_replacement_is_offered_that_cannot_be_used() -> None:
    models = [ModelEntry("nvidia", "untested", "U", ())]
    assert suggest_replacement(KIMI, models, lambda m: True) is None


def test_new_installs_start_on_working_models() -> None:
    rig = Rig()
    assigned = rig.registry.assignments()
    assert assigned["chief"] == [VL, LAGUNA]
    assert assigned[QUICK_LIST] == [LAGUNA, VL]
    assert not {r for refs in assigned.values() for r in refs} & set(refresh.DEAD)


ULTRA, MISTRAL = refresh.DEAD


def _old_database() -> Repo:
    repo = Repo()
    repo.save_provider(Rig().registry.providers()[0])
    repo.set_assignments("chief", [ULTRA, MISTRAL])
    repo.set_assignments("engineer", [KIMI, LAGUNA, ULTRA])
    repo.set_assignments("qa", ["anthropic:claude-x", MISTRAL])
    repo.set_assignments("growth", [KIMI])
    return repo


def test_the_refresh_proposes_without_changing_then_applies() -> None:
    repo = _old_database()
    proposal = refresh.propose(repo)
    assert proposal.lists["chief"][1] == [VL, LAGUNA]
    assert proposal.lists["engineer"][1] == [LAGUNA, VL, KIMI]
    assert proposal.lists["qa"][1] == ["anthropic:claude-x", VL, LAGUNA]
    assert "growth" not in proposal.lists
    assert repo.assignments()["chief"] == [ULTRA, MISTRAL] and not repo.models()
    refresh.apply(repo, proposal, datetime.now(UTC))
    assert repo.assignments()["chief"] == [VL, LAGUNA]
    assert {m.ref for m in repo.models()} == {VL, LAGUNA, KIMI}
    assert refresh.propose(repo).lists == {}


def test_the_script_changes_nothing_without_apply(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from aos.adapters.persistence.sqlite.ai_repository import SqliteAiRepository
    from aos.adapters.persistence.sqlite.engine import create_sqlite_engine, session_factory
    from aos.adapters.persistence.sqlite.models import Base
    from aos.common import paths

    monkeypatch.setattr(paths, "project_root", lambda: tmp_path)
    database = paths.database_file("dev")
    engine = create_sqlite_engine(database)
    Base.metadata.create_all(engine)
    repo = SqliteAiRepository(session_factory(engine))
    repo.save_provider(Rig().registry.providers()[0])
    repo.set_assignments("chief", [ULTRA])
    spec = importlib.util.spec_from_file_location(
        "refresh_script", ROOT / "scripts" / "refresh_model_lists.py"
    )
    assert spec and spec.loader
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)

    assert script.main(["--env", "dev"]) == 0
    assert repo.assignments()["chief"] == [ULTRA]
    assert "Nothing was changed" in capsys.readouterr().out
    assert not paths.backup_dir("dev").exists()
    assert script.main(["--env", "dev", "--apply"]) == 0
    assert repo.assignments()["chief"] == [VL, LAGUNA]
    assert list(paths.backup_dir("dev").glob("before-model-refresh-*.db"))
    engine.dispose()
