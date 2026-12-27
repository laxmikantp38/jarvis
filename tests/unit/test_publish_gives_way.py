"""A talk that starts in the middle of a publish: the platform under way is finished, the next one
waits, and each is posted exactly once. Fake accounts only: nothing leaves this computer."""

from __future__ import annotations

import threading
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from aos.app.marketing import publishing
from aos.app.marketing.publishing import PUBLISHED, PublicationResult, Publishing
from aos.app.system.talking import Talking
from aos.common.workhold import Hold


class Reel(Publishing):
    """Two platforms, half a second each; everything around the loop is the real one."""

    def __init__(self) -> None:
        asset = SimpleNamespace(id="reel", brand="ghumr", is_story=True, caption_for=lambda _p: "x")
        studio: Any = SimpleNamespace(hold=None, _asset=lambda _id: asset)
        super().__init__(studio, SimpleNamespace(), lambda _brand: "test")  # type: ignore[arg-type]
        self.began: list[str] = []
        self.ended: list[str] = []

    def _chosen(self, _asset: Any, platforms: list[str], _scope: Any) -> list[str]:
        return platforms

    def reconcile(self, _asset_id: str = "") -> list[Any]:
        return []

    def _record_on_asset(self, *_args: Any) -> None: ...

    def _one(self, _asset: Any, platform: str, *_rest: Any) -> PublicationResult:
        self.began.append(platform)
        time.sleep(0.5)
        self.ended.append(platform)
        return PublicationResult(platform, PUBLISHED, "test")


def test_a_publish_finishes_its_step_waits_and_then_completes_once(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    hold, reel, results = Hold(), Reel(), []
    monkeypatch.setattr(publishing, "HOLD", hold)
    talk = Talking(hold, resume_after_s=1.0, report_after_s=0.2)

    def work() -> None:
        with hold.working("Zoya"):
            results.extend(reel.publish("reel", ["instagram", "facebook"]))

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    while not reel.began:
        time.sleep(0.01)
    talk.heard("typing")  # in the middle of Instagram
    time.sleep(0.9)
    assert reel.ended == ["instagram"], "the step under way was not cut"
    assert reel.began == ["instagram"], "the next one waits"
    assert hold.held() == ["Zoya"]
    thread.join(5)
    assert reel.began == reel.ended == ["instagram", "facebook"], "each exactly once"
    assert [r.platform for r in results] == ["instagram", "facebook"]
