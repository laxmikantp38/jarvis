"""A publish approval covers one exact post; any change needs a new approval (PRD 13.1, J-20).

Nothing here posts anywhere: publishing goes through dry-run publishers and a temp folder.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

from aos.app.execution.catalogue import build_registry
from aos.app.execution.executor import DIFFERENT_INPUTS, Executor
from aos.app.marketing.destinations import as_owner
from aos.app.marketing.post_snapshot import (
    PostSnapshots,
    approved_followups,
    open_publish_approvals,
)
from aos.app.marketing.tools import studio_tools
from aos.domain.execution.action import Action, Result
from aos.domain.execution.approval import Channel, Outcome
from aos.domain.execution.brief import brief_of
from aos.domain.marketing.asset import Asset, AssetKind
from aos.ports.execution import ToolResult
from tests.unit.test_approvals_api import Approvals
from tests.unit.test_four_workspaces import NOW, studio_with

PUBLISH = "marketing.publish"
CAPTION = "Festive red anarkali, hand finished. #ghumr #festive"


class Log:
    def __init__(self) -> None:
        self.rows: list[Action] = []

    def append(self, action: Action) -> None:
        self.rows.append(action)

    def recent(self, limit: int = 50) -> list[Action]:
        return self.rows[-limit:]

    def completed_fingerprints(self) -> set[str]:
        return {a.fingerprint for a in self.rows if a.result is Result.SUCCEEDED}


def setup(tmp_path: Path, connected: set[tuple[str, str]] | None = None) -> Any:
    studio, dry, _ = studio_with(connected or {("ghumr", "instagram")}, tmp_path)
    media = tmp_path / "ghumr" / "reel.mp4"
    media.parent.mkdir(parents=True)
    media.write_bytes(b"first cut")
    studio.assets.save(
        Asset("reel", "ghumr", AssetKind.VIDEO, "ghumr/reel.mp4", NOW, caption=CAPTION)
    )
    approvals, events = Approvals(), []
    tools = {t.name: t for t in studio_tools(studio, lambda: ("", ""))}
    executor = Executor(
        registry=build_registry(),
        tools=tools,  # type: ignore[arg-type]
        approvals=approvals,  # type: ignore[arg-type]
        actions=Log(),
        now=lambda: NOW,
        announce=lambda kind, data: events.append((kind, data)),
    )
    executor.snapshots[PUBLISH] = PostSnapshots(studio)
    return executor, studio, dry, events, media


def approved(executor: Executor, inputs: dict[str, str]) -> str:
    request = executor.request(PUBLISH, inputs, target=inputs["asset_id"])
    executor.decide(request.id, granted=True, via=Channel.LOCAL_UI)
    return request.id


def publish(executor: Executor, inputs: dict[str, str], approval_id: str) -> Action:
    with as_owner():
        outcome = executor.run(PUBLISH, inputs, target=inputs["asset_id"], approval_id=approval_id)
    assert isinstance(outcome, Action)
    return outcome


def refusals(events: list[tuple[str, dict[str, str]]]) -> list[dict[str, str]]:
    return [data for kind, data in events if kind == "approval.refused_changed"]


def test_an_unchanged_post_publishes_once_and_spends_the_approval(tmp_path: Path) -> None:
    executor, _, dry, events, _ = setup(tmp_path)
    inputs = {"asset_id": "reel", "platforms": "instagram"}
    approval_id = approved(executor, inputs)
    done = publish(executor, inputs, approval_id)
    assert done.result is Result.SUCCEEDED, done.error
    assert len(dry[("ghumr", "instagram")].sent) == 1
    assert executor.approvals.get(approval_id).outcome is Outcome.USED  # type: ignore[union-attr]
    assert not refusals(events)


def test_a_caption_changed_after_approval_is_refused_and_logged(tmp_path: Path) -> None:
    executor, studio, dry, events, _ = setup(tmp_path)
    inputs = {"asset_id": "reel", "platforms": "instagram"}
    approval_id = approved(executor, inputs)
    studio.caption("reel", "A different caption entirely")
    done = publish(executor, inputs, approval_id)
    assert done.result is Result.REFUSED
    assert "the caption" in done.error and "changed after approval" in done.error
    assert "new approval" in done.error
    assert dry[("ghumr", "instagram")].sent == []
    logged = refusals(events)
    assert logged and logged[0]["approval_id"] == approval_id
    assert "caption" in logged[0]["changed"]


def test_a_first_comment_changed_after_approval_is_refused(tmp_path: Path) -> None:
    executor, studio, dry, _, _ = setup(tmp_path)
    inputs = {"asset_id": "reel", "platforms": "instagram"}
    asset = replace(studio.assets.get("reel"), followups={"instagram": "Love it"})
    studio.assets.save(asset)
    approval_id = approved(executor, inputs)
    request = executor.approvals.get(approval_id)
    assert request is not None and "first comment on instagram: Love it" in request.consequences
    assert approved_followups(request, asset) == {"instagram": "Love it"}
    changed = replace(asset, followups={"instagram": "Something else"})
    studio.assets.save(changed)
    assert approved_followups(request, changed) == {}
    done = publish(executor, inputs, approval_id)
    assert done.result is Result.REFUSED and "the first comment" in done.error
    assert dry[("ghumr", "instagram")].sent == []


def test_a_replaced_video_file_is_refused(tmp_path: Path) -> None:
    executor, _, dry, events, media = setup(tmp_path)
    inputs = {"asset_id": "reel", "platforms": "instagram"}
    approval_id = approved(executor, inputs)
    media.write_bytes(b"a different cut")
    done = publish(executor, inputs, approval_id)
    assert done.result is Result.REFUSED
    assert "the video file changed after approval" in done.error
    assert dry[("ghumr", "instagram")].sent == []
    assert refusals(events)


def test_a_platform_added_after_approval_is_refused(tmp_path: Path) -> None:
    executor, _, dry, events, _ = setup(tmp_path, {("ghumr", "instagram"), ("ghumr", "facebook")})
    approval_id = approved(executor, {"asset_id": "reel", "platforms": "instagram"})
    done = publish(executor, {"asset_id": "reel", "platforms": "instagram,facebook"}, approval_id)
    assert done.result is Result.REFUSED
    assert "the platforms" in done.error
    assert all(p.sent == [] for p in dry.values())
    assert refusals(events)


class Recorder:
    name = "shell.run"

    def __init__(self) -> None:
        self.calls: list[dict[str, str]] = []

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        self.calls.append(inputs)
        return ToolResult(ok=True, outputs={"stdout": "ok"})


def generic(tmp_path: Path) -> tuple[Executor, Recorder]:
    tool = Recorder()
    executor = Executor(
        registry=build_registry(),
        tools={"shell.run": tool},  # type: ignore[dict-item]
        approvals=Approvals(),  # type: ignore[arg-type]
        actions=Log(),
        now=lambda: NOW,
    )
    return executor, tool


def test_any_gated_tool_called_with_other_inputs_is_refused(tmp_path: Path) -> None:
    executor, tool = generic(tmp_path)
    request = executor.request("shell.run", {"command": "dir"}, target="dir")
    executor.decide(request.id, granted=True, via=Channel.LOCAL_UI)
    done = executor.run("shell.run", {"command": "del *"}, target="del *", approval_id=request.id)
    assert isinstance(done, Action)
    assert done.result is Result.REFUSED
    assert done.error == DIFFERENT_INPUTS
    assert tool.calls == []
    same = executor.run("shell.run", {"command": "dir"}, target="dir", approval_id=request.id)
    assert isinstance(same, Action) and same.result is Result.SUCCEEDED


def test_a_legacy_approval_without_a_fingerprint_keeps_todays_behaviour(tmp_path: Path) -> None:
    executor, tool = generic(tmp_path)
    request = executor.request("shell.run", {"command": "dir"}, target="dir")
    executor.approvals.save(replace(request, fingerprint=""))
    executor.decide(request.id, granted=True, via=Channel.LOCAL_UI)
    done = executor.run("shell.run", {"command": "dir"}, target="dir", approval_id=request.id)
    assert isinstance(done, Action) and done.result is Result.SUCCEEDED
    assert tool.calls == [{"command": "dir"}]


def test_the_card_shows_exactly_what_will_be_posted(tmp_path: Path) -> None:
    executor, _, _, _, _ = setup(tmp_path)
    request = executor.request(PUBLISH, {"asset_id": "reel", "platforms": "instagram"}, "reel")
    shown = brief_of(request).summary
    assert "platform: instagram" in shown
    assert "ghumr/ghumr.in" in shown  # the destination account
    assert "caption: Festive red anarkali" in shown
    assert "hashtags: #ghumr #festive" in shown
    assert "scheduled: now" in shown
    assert "reel.mp4" in shown
    assert "version check" not in shown
    assert "Post exactly this" in request.prompt()


def test_editing_the_caption_says_a_new_approval_is_needed(tmp_path: Path) -> None:
    executor, studio, _, _, _ = setup(tmp_path)
    approval_id = approved(executor, {"asset_id": "reel", "platforms": "instagram"})
    open_for = open_publish_approvals(executor.approvals, lambda: NOW)
    caption = next(
        t for t in studio_tools(studio, lambda: ("", ""), open_for) if t.name == "marketing.caption"
    )
    said = caption.invoke({"asset_id": "reel", "caption": "new words #ghumr"})
    assert said.ok
    assert approval_id in said.outputs["note"] and "new approval" in said.outputs["note"]
