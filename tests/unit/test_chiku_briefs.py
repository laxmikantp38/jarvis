"""Kabir's briefs for Chiku: creation and its gates, the outbox file, the bridge routes, the
review (accept, revise, the revision cap), expiry and the match between a brief and its reel."""

from __future__ import annotations

import importlib.util
import json
import threading
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from aos.app.growth.chiku_tools import BRIEF, BRIEFS, REVIEW, chiku_brief_tools
from aos.app.marketing.chiku.briefs import (
    ACCEPTED,
    EXPIRED,
    FINAL,
    OPEN,
    RETURNED,
    REVISED,
    BriefDesk,
)
from aos.app.marketing.chiku.views import JobViews
from aos.domain.marketing.brief import DO_RULES, DONT_RULES
from tests.unit.chiku_support import PRODUCT
from tests.unit.chiku_support import job as chiku_job

NOW = datetime(2026, 12, 23, 9, 0, tzinfo=UTC)
ZONE = ZoneInfo("Asia/Kolkata")
TOKEN = "test-token-not-real"
_KITS = sorted(Path(__file__).resolve().parents[3].glob("*-bridge-kit"))
KIT = (_KITS[0] if _KITS else Path("missing")) / "chiku_bridge.py"

FIELDS = {
    "product_name": "Romansilk Anarkali Set",
    "product_url": PRODUCT,
    "price_inr": "1979",
    "sizes": "XS,S,M,L,XL,XXL",
    "colourway": "maroon",
    "angle": "One twirl. That's the whole mood.",
    "beat_hook": "Full-length drape, clean first frame, model facing camera",
    "beat_craft_detail": "Close-up of the mirror work and zari border",
    "beat_movement": "A slow twirl so the flare of the skirt shows",
    "beat_hero_return": "Full-length model shot, calm and confident",
    "mood": "festive, warm",
    "music_type": "festive romantic",
    "caption_direction": "Warm Hinglish in Roman letters, short, 3 to 5 hashtags",
}


class Clock:
    def __init__(self) -> None:
        self.at = NOW

    def __call__(self) -> datetime:
        return self.at


class World:
    def __init__(self, tmp: Path, *, plan: bool = True, per_day: int = 2) -> None:
        self.inbox, self.outbox = tmp / "inbox", tmp / "outbox"
        self.inbox.mkdir()
        self.clock = Clock()
        self.plan = plan
        self.told: list[tuple[str, str]] = []
        self.seconds: float | None = 20.0
        self.desk = BriefDesk(
            self.outbox,
            self.inbox,
            self.clock,
            ZONE,
            lambda: self.plan,
            per_day,
            lambda _p: self.seconds,
            lambda t, x: self.told.append((t, x)),
        )

    def tools(self, name: str) -> Any:
        return chiku_brief_tools(self.desk)[name]

    def brief(self, **over: str) -> str:
        done = self.tools(BRIEF).invoke({**FIELDS, **over})
        assert done.ok, done.error
        return done.outputs["brief_id"]

    def reel(self, job_id: str, **over: Any) -> None:
        folder = self.inbox / job_id
        folder.mkdir()
        (folder / "reel-muted.mp4").write_bytes(b"video")
        (folder / "job.json").write_text(
            json.dumps(chiku_job(job_id=job_id, **over)), encoding="utf-8"
        )


@pytest.fixture
def world(tmp_path: Path) -> World:
    return World(tmp_path)


def test_a_brief_is_written_to_the_outbox_with_the_whole_shape(world: World) -> None:
    job_id = world.brief()
    data = json.loads((world.outbox / job_id / "brief.json").read_text(encoding="utf-8"))
    assert data["brief_id"] == data["job_id"] == job_id and data["revision"] == 1
    assert data["status"] == OPEN and data["brand"] == "ghumr"
    assert [s["beat"] for s in data["shot_list"]] == [
        "hook",
        "craft_detail",
        "movement",
        "hero_return",
    ]
    assert data["product"]["colourway"] == "maroon" and data["product"]["price_inr"] == 1979
    assert data["product"]["sizes"][0] == "XS" and data["return_with"]["job_id"] == job_id
    assert data["do"] == list(DO_RULES) and data["dont"] == list(DONT_RULES)
    assert data["length_seconds"] == {"min": 14, "max": 24}
    assert any("UGC" in d and "AI" in d for d in data["dont"]) and any(
        "end card" in d for d in data["dont"]
    )


@pytest.mark.parametrize(
    ("field", "value", "why"),
    [
        ("colourway", "maroon and teal", "ONE colourway"),
        ("angle", "Only Rs 1979 today", "price"),
        ("beat_hook", "Hurry, selling fast", "urgency"),
        ("beat_movement", "Twirl in this UGC style", "UGC"),
        ("caption_direction", "mention COD and a discount", "Cash on Delivery"),
        ("beat_craft_detail", "render this with Higgsfield", "paid generator"),
        ("product_url", "https://example.com/p", "ghumr.in"),
        ("beat_hero_return", "", "required"),
    ],
)
def test_a_brief_that_breaks_a_rule_is_refused(
    world: World, field: str, value: str, why: str
) -> None:
    done = world.tools(BRIEF).invoke({**FIELDS, field: value})
    assert not done.ok and why in (done.error or "")
    assert not world.outbox.exists() or not list(world.outbox.iterdir())


def test_no_brief_before_the_owner_approved_the_plan(tmp_path: Path) -> None:
    waiting = World(tmp_path, plan=False)
    done = waiting.tools(BRIEF).invoke(FIELDS)
    assert not done.ok and "plan is not approved" in (done.error or "")
    waiting.plan = True
    assert waiting.tools(BRIEF).invoke(FIELDS).ok


def test_briefs_count_against_the_reels_per_day(tmp_path: Path) -> None:
    w = World(tmp_path, per_day=2)
    w.brief()
    w.clock.at += timedelta(minutes=1)
    w.brief()
    w.clock.at += timedelta(minutes=1)
    done = w.tools(BRIEF).invoke(FIELDS)
    assert not done.ok and "daily reel limit" in (done.error or "")
    w.clock.at += timedelta(days=1)  # tomorrow is a new count
    assert w.tools(BRIEF).invoke(FIELDS).ok


def test_a_revision_does_not_use_up_another_reel_of_the_day(tmp_path: Path) -> None:
    w = World(tmp_path, per_day=1)
    first = w.brief()
    w.reel(first)
    w.desk.sweep()
    assert (
        w.tools(REVIEW)
        .invoke({"brief_id": first, "decision": "revise", "feedback": "brighter first frame"})
        .ok
    )
    assert not w.tools(BRIEF).invoke(FIELDS).ok


def test_a_brief_with_no_reel_expires_after_six_hours_and_kabir_is_told(world: World) -> None:
    job_id = world.brief()
    world.clock.at += timedelta(hours=5, minutes=59)
    assert world.desk.sweep() == [] and world.desk.get(job_id)["status"] == OPEN
    world.clock.at += timedelta(minutes=2)
    assert world.desk.sweep() == [job_id]
    assert world.desk.get(job_id)["status"] == EXPIRED
    assert world.told and "expired" in world.told[0][0] and job_id in world.told[0][1]
    world.desk.sweep()
    assert len(world.told) == 1  # told once
    assert not world.desk.hold(job_id)


def test_a_returned_reel_matches_its_brief_and_is_held_until_reviewed(world: World) -> None:
    job_id = world.brief()
    assert world.desk.hold(job_id)  # even before the reel is seen
    world.reel(job_id, status="ready")
    assert world.desk.sweep() == [job_id]
    assert world.desk.get(job_id)["status"] == RETURNED and world.desk.hold(job_id)
    assert "growth.review_chiku_reel" in world.told[0][1]
    seen = world.tools(REVIEW).invoke({"brief_id": job_id})
    assert (
        seen.ok
        and seen.outputs["checks"] == "no problems found"
        and seen.outputs["colourway"] == "maroon"
    )
    accepted = world.tools(REVIEW).invoke({"brief_id": job_id, "decision": "accept"})
    assert accepted.ok and world.desk.get(job_id)["status"] == ACCEPTED
    assert not world.desk.hold(job_id)  # now the normal music + approval card road takes it
    assert world.desk.hold("not-a-brief") is False


def test_a_reel_with_problems_cannot_be_accepted_only_revised(world: World) -> None:
    job_id = world.brief()
    world.reel(job_id, status="ready", caption_instagram="Big discount today")
    world.desk.sweep()
    seen = world.tools(REVIEW).invoke({"brief_id": job_id})
    assert "discount" in seen.outputs["checks"]
    assert "revision" in (
        world.tools(REVIEW).invoke({"brief_id": job_id, "decision": "accept"}).error or ""
    )
    world.seconds = 40.0
    assert "length" in world.tools(REVIEW).invoke({"brief_id": job_id}).outputs["checks"]


def test_revise_makes_revision_two_of_the_same_brief_and_closes_the_first_reel(
    world: World,
) -> None:
    first = world.brief()
    world.reel(first, status="ready")
    world.desk.sweep()
    done = world.tools(REVIEW).invoke(
        {"brief_id": first, "decision": "revise", "feedback": "hook frame is too dark"}
    )
    assert done.ok and done.outputs["revision"] == "2" and done.outputs["job_id"] == f"{first}-r2"
    old, new = world.desk.get(first), world.desk.get(f"{first}-r2")
    assert old["status"] == REVISED and old["kabir_feedback"] == "hook frame is too dark"
    assert (
        new["status"] == OPEN
        and new["brief_id"] == first
        and new["feedback"] == "hook frame is too dark"
    )
    assert new["revision"] == 2 and new["product"] == old["product"]
    job = json.loads((world.inbox / first / "job.json").read_text(encoding="utf-8"))
    assert job["status"] == "changes_requested"
    result = json.loads((world.inbox / first / "result.json").read_text(encoding="utf-8"))
    assert result["status"] == "changes_requested"
    assert (
        not world.tools(REVIEW)
        .invoke({"brief_id": first, "decision": "revise", "feedback": "x"})
        .ok
    )


def test_revise_needs_specific_feedback(world: World) -> None:
    job_id = world.brief()
    world.reel(job_id, status="ready")
    world.desk.sweep()
    done = world.tools(REVIEW).invoke({"brief_id": job_id, "decision": "revise", "feedback": " "})
    assert not done.ok and "feedback" in (done.error or "")


def test_after_two_revisions_the_third_reel_goes_to_the_owner_as_it_is(world: World) -> None:
    job_id = world.brief()
    for number in (1, 2):
        world.reel(job_id, status="ready")
        world.desk.sweep()
        done = world.tools(REVIEW).invoke(
            {"brief_id": job_id, "decision": "revise", "feedback": f"change {number}"}
        )
        assert done.ok
        job_id = done.outputs["job_id"]
    world.reel(job_id, status="ready")
    world.desk.sweep()
    last = world.tools(REVIEW).invoke(
        {"brief_id": job_id, "decision": "revise", "feedback": "still not right"}
    )
    assert last.ok and last.outputs["status"] == FINAL and "as it is" in last.outputs["note"]
    assert not world.desk.hold(job_id)  # released; never a fourth brief
    assert not [r for r in world.desk.listing() if r["revision"] > 3]


def test_a_reel_nobody_reviews_is_released_after_six_hours(world: World) -> None:
    job_id = world.brief()
    world.reel(job_id, status="ready")
    world.desk.sweep()
    world.clock.at += timedelta(hours=6, minutes=1)
    world.desk.sweep()
    assert world.desk.get(job_id)["status"] == FINAL and not world.desk.hold(job_id)


def test_ack_marks_a_brief_taken_and_the_list_tool_shows_it(world: World) -> None:
    job_id = world.brief()
    assert world.desk.ack(job_id) and world.desk.get(job_id)["status"] == "acked"
    assert world.desk.hold(job_id) and not world.desk.ack("nope-nope")
    listing = world.tools(BRIEFS).invoke({})
    assert job_id in listing.outputs["briefs"] and "[acked]" in listing.outputs["briefs"]


def test_dashboard_rows_carry_the_brief(world: World) -> None:
    job_id = world.brief()
    waiting = JobViews(world.inbox, None, lambda _i: None, world.clock, lambda: "test", world.desk)
    assert waiting.briefs()[0]["job_id"] == job_id  # no reel yet: a brief row
    world.reel(job_id, status="ready")
    row = waiting.jobs()[0]
    assert row["brief"]["brief_id"] == job_id and row["brief"]["revision"] == 1
    assert row["brief"]["status"] == OPEN and waiting.briefs() == []
    done = world.desk.sweep()
    assert done and waiting.jobs()[0]["brief"]["status"] == RETURNED


def test_the_inbox_holds_a_briefed_reel_until_kabir_accepts(tmp_path: Path) -> None:
    from tests.unit.chiku_support import make_world

    big = make_world(tmp_path)
    big.tracks("festive/song.mp3")
    desk = BriefDesk(
        tmp_path / "outbox", big.inbox_dir, Clock(), ZONE, lambda: True, 2, lambda _p: 20.0, None
    )
    subject = big.restart(briefs=desk)
    record = desk.create(
        name="Romansilk Anarkali Set",
        url=PRODUCT,
        price_inr="1979",
        sizes="S,M",
        colourway="maroon",
        angle="One twirl",
        shots={"hook": "a", "craft_detail": "b", "movement": "c", "hero_return": "d"},
        mood="festive",
        music_type="festive",
        caption_direction="warm Hinglish",
    )
    folder = big.drop(chiku_job(job_id=record["job_id"]))
    subject.run_once()
    assert not big.notified and not (folder / "result.json").exists()  # held, no card
    assert desk.get(record["job_id"])["status"] == RETURNED
    desk.accept(record["job_id"])
    subject.run_once()
    assert len(big.notified) == 1  # the normal music + approval card road
    assert big.result(folder)["status"] == "awaiting_approval"


# --- the bridge kit's routes (the one edit there) ---------------------------------------------


@pytest.fixture
def bridge(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    if not KIT.is_file():
        pytest.skip("the bridge kit is not beside the project")
    monkeypatch.setenv("CHIKU_BRIDGE_TOKEN", TOKEN)
    spec = importlib.util.spec_from_file_location("chiku_bridge_under_test", KIT)
    module = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    module.OUTBOX = tmp_path / "outbox"
    module.INBOX = tmp_path / "inbox"
    server = ThreadingHTTPServer(("127.0.0.1", 0), module.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield module, f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def call(
    url: str, method: str = "GET", token: str | None = TOKEN
) -> tuple[int, Any]:
    request = urllib.request.Request(url, method=method, data=b"" if method == "POST" else None)  # noqa: S310
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(request, timeout=5) as response:  # noqa: S310
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as failure:
        return failure.code, json.loads(failure.read())


def test_the_bridge_serves_open_briefs_one_brief_and_the_ack(tmp_path: Path, bridge: Any) -> None:
    module, base = bridge
    w = World(tmp_path)
    w.outbox = module.OUTBOX
    w.desk.outbox = module.OUTBOX
    job_id = w.brief()
    code, body = call(f"{base}/briefs?status=open")
    assert code == 200 and [b["job_id"] for b in body["briefs"]] == [job_id]
    code, body = call(f"{base}/briefs/{job_id}")
    assert code == 200 and body["brief"]["shot_list"][0]["beat"] == "hook"
    assert call(f"{base}/briefs/{job_id}/ack", "POST")[1]["status"] == "acked"
    assert call(f"{base}/briefs?status=open")[1]["briefs"] == []
    assert w.desk.get(job_id)["status"] == "acked"  # the desk reads the same file
    assert call(f"{base}/briefs/nope-nope")[0] == 404


def test_the_brief_routes_need_the_token(tmp_path: Path, bridge: Any) -> None:
    _module, base = bridge
    assert call(f"{base}/briefs?status=open", token=None)[0] == 401
    assert call(f"{base}/briefs/abc-123", token="wrong")[0] == 401  # noqa: S106
    assert call(f"{base}/briefs/abc-123/ack", "POST", token=None)[0] == 401
