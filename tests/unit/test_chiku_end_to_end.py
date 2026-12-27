"""The whole road with real parts: the studio, the executor and its QA gate, the post card, the
guarded publish path (dry-run publishers) and real ffmpeg on a tiny synthetic clip.

Nothing leaves the machine: test mode, dry-run publishers, a fake phone. The job is the shape of
the bridge kit's `ghumr-romansilk-test-2026-12-23` (read from the kit when it is there, read-only,
else an equal inline copy); it is copied into a temp inbox, never run against the real one.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from aos.adapters.media import ffmpeg_tools
from aos.adapters.media.ffmpeg_tools import mean_volume
from aos.adapters.media.ffmpeg_video import mix_local_mp3
from aos.adapters.social.dry_run import DryRunPublisher
from aos.app.execution.catalogue import build_registry
from aos.app.execution.executor import Executor
from aos.app.intake.post_commands import PostCommands
from aos.app.marketing.chiku.followups import FollowUps
from aos.app.marketing.chiku.inbox import ChikuInbox
from aos.app.marketing.chiku.media import ReelMaker
from aos.app.marketing.post_card import Cards
from aos.app.marketing.post_schedule import ScheduledPosts
from aos.app.marketing.post_snapshot import PostSnapshots
from aos.app.marketing.qa import ContentQa
from aos.app.marketing.tools import studio_tools
from aos.entrypoints.api.chiku_status import WIRE_SELF
from aos.ports.media import Product
from tests.unit.chiku_support import Assets
from tests.unit.test_approvals_api import Approvals
from tests.unit.test_exact_publish_approval import Log
from tests.unit.test_four_workspaces import NOW, studio_with
from tests.unit.test_post_approval_card import QaRows, Site, kit

KIT_JOB = Path("D:/projects") / f"{WIRE_SELF}-bridge-kit/inbox/ghumr-romansilk-test-2026-12-23/job.json"
PUBLISH = "marketing.publish"
URL = "https://ghumr.in/product/romansilk-anarkali-set-with-dupatta-in-maroon-and-teal?colour=Maroon"
ALL3 = {("ghumr", "instagram"), ("ghumr", "facebook"), ("ghumr", "youtube")}


def kit_job() -> dict[str, Any]:
    if KIT_JOB.is_file():
        return json.loads(KIT_JOB.read_text(encoding="utf-8"))  # read only
    return {
        "approval": {"channel": "telegram", "method": "inline_buttons", "required": True},
        "brand": "ghumr",
        "caption_facebook": f"Festive Anarkali look\nRomansilk Anarkali Set with Dupatta - "
                            f"Rs 1,979 | XS-XXL\nShop now: {URL}&utm_source=facebook\n#GHUMR",
        "caption_instagram": "Festive Anarkali look\nRomansilk Anarkali Set with Dupatta - "
                             "Rs 1,979 | XS-XXL\nShop now at ghumr.in\n#GHUMR #FestiveWear",
        "job_id": "ghumr-romansilk-test-2026-12-23",
        "music": {"keywords": ["romantic", "festive", "bollywood", "sajna"],
                  "mode": "local_mp3_random", "mood": "romantic Bollywood",
                  "start_seconds": 0, "type": "festive", "volume": 1.0},
        "product": {"name": "Romansilk Anarkali Set with Dupatta in Maroon and Teal",
                    "price_inr": 1979, "sizes": ["XS", "S", "M", "L", "XL", "XXL"], "url": URL},
        "targets": ["instagram:@ghumr.in", "facebook:Ghumr", "youtube"],
        "type": "ghumr_product_ugc_reel", "status": "ready",
    }


class Catalogue:
    def product(self, url: str) -> Product:
        return Product(url, "Romansilk Anarkali Set", price="\u20b9 1,979")


def tiny_media(root: Path) -> tuple[Path, Path]:
    try:
        ffmpeg_tools.binary()
    except Exception:
        pytest.skip("no ffmpeg on this machine")
    clip, tone = root / "clip.mp4", root / "tone.mp3"
    ffmpeg_tools.run("-f", "lavfi", "-i", "testsrc=duration=2:size=160x284:rate=12", "-an",
                     "-pix_fmt", "yuv420p", str(clip))
    ffmpeg_tools.run("-f", "lavfi", "-i", "sine=frequency=440:duration=3", "-c:a", "libmp3lame",
                     str(tone))
    return clip, tone


class Machine:
    def __init__(self, tmp_path: Path) -> None:
        clip, tone = tiny_media(tmp_path)
        self.tmp = tmp_path
        self.studio, self.dry, _ = studio_with(ALL3, tmp_path / "media")
        self.studio.brands = {"ghumr": kit("ghumr", "https://ghumr.in")}
        self.studio.catalogue = Catalogue()  # type: ignore[assignment]
        self.studio.fetcher = Site()  # type: ignore[assignment]
        self.studio.assets = Assets()  # type: ignore[assignment]
        self.qa = ContentQa(self.studio, QaRows(), lambda: NOW)  # type: ignore[arg-type]
        tools = {t.name: t for t in studio_tools(self.studio, lambda: ("", ""))}
        self.executor = Executor(registry=build_registry(), tools=tools,  # type: ignore[arg-type]
                                 approvals=Approvals(), actions=Log(), now=lambda: NOW)  # type: ignore[arg-type]
        self.executor.snapshots[PUBLISH] = PostSnapshots(self.studio)
        self.executor.gates[PUBLISH] = self.qa.gate
        self.phone: list[tuple[str, tuple[str, ...]]] = []
        self.sent: list[Any] = []
        schedule = ScheduledPosts(self.studio, lambda t, r: self.sent.append((t, r)),
                                  ZoneInfo("Asia/Kolkata"))
        self.posts = PostCommands(self.executor, self.studio, self.qa, schedule,
                                  lambda t, r: self.sent.append((t, r)), lambda: NOW)
        self.cards = Cards(self.studio, self.qa.current, ZoneInfo("Asia/Kolkata"))
        self.inbox_dir = tmp_path / "inbox"
        self.music = tmp_path / "music"
        (self.music / "festive").mkdir(parents=True)
        shutil.copy(tone, self.music / "festive" / "shaadi-romantic-bollywood.mp3")
        shutil.copy(tone, self.music / "other-song.mp3")
        self.folder = self.inbox_dir / "ghumr-romansilk-test-2026-12-23"
        self.folder.mkdir(parents=True)
        (self.folder / "job.json").write_text(json.dumps(kit_job()), encoding="utf-8")
        shutil.copy(clip, self.folder / "reel-muted.mp4")
        self.subject = self.start()

    def start(self) -> ChikuInbox:
        self.subject = ChikuInbox(
            self.inbox_dir, self.studio, self.executor,  # type: ignore[arg-type]
            lambda text, ids, files: self.phone.append((text, ids)), lambda: NOW,
            reels=ReelMaker(self.music, mix_local_mp3, mean_volume),
            followups=FollowUps(self.studio, lambda: NOW),  # type: ignore[arg-type]
        )
        self.posts.chiku_approval = self.subject.approval_for
        return self.subject

    def result(self) -> dict[str, Any]:
        return json.loads((self.folder / "result.json").read_text(encoding="utf-8"))


def test_ready_to_music_to_final_reel_to_one_card_to_test_approved(tmp_path: Path) -> None:
    m = Machine(tmp_path)
    muted = (m.folder / "reel-muted.mp4").read_bytes()
    m.subject.run_once()
    result = m.result()
    assert result["status"] == "awaiting_approval", result.get("error")
    assert result["music"]["track"] == "festive/shaadi-romantic-bollywood.mp3"
    assert "festive" in result["music"]["reason"]
    final = m.folder / "reel-final.mp4"
    assert final.is_file() and (m.folder / "reel-muted.mp4").read_bytes() == muted
    loudness = mean_volume(final)
    assert loudness is not None and loudness > -60.0  # audible, not silent
    assert mean_volume(m.folder / "reel-muted.mp4") is None  # the original stays muted
    assert len(m.phone) == 1 and m.phone[0][1] == (result["approval_id"],)

    request = m.executor.approvals.get(result["approval_id"])
    assert request is not None
    card = m.cards.for_request(request)
    assert card is not None and len(card.text) <= 1024  # one media caption
    for needed in ("Romansilk", "1,979", "XS", "TEST MODE", "shaadi-romantic", "Instagram",
                   "Facebook caption", "YouTube title", "First comment", "Story picture"):
        assert needed in card.text
    taps = [data for row in card.rows for _label, data in row]
    assert f"post {request.id} reject" in taps and any(t.startswith(f"post {request.id} ") for t in taps)

    m.start().run_once()  # a restart before the tap: no second card, no second request
    assert len(m.phone) == 1

    reply = m.posts.approve(request.id, (), "telegram")  # the owner's tap, in test mode
    assert reply.startswith("Approved"), reply
    m.subject.run_once()
    result = m.result()
    assert result["status"] == "test_approved" and result["mode"] == "test"
    assert result["urls"] == {}
    assert all(isinstance(p, DryRunPublisher) for p in m.studio.publishers.values())
    assert sorted(m.dry[("ghumr", p)].sent[0][0] for p in ("instagram", "facebook", "youtube")) == [
        "reel", "reel", "reel"] or all(m.dry[("ghumr", p)].sent for p in ("instagram", "facebook", "youtube"))
    assert all(m.dry[("ghumr", p)].comments == [] for p in ("instagram", "facebook", "youtube"))
    assert result["platforms"]["youtube"]["comment"]["status"] == "skipped_test_mode"
    assert json.loads((m.folder / "job.json").read_text("utf-8"))["status"] == "test_approved"

    published = {p: len(m.dry[("ghumr", p)].sent) for p in ("instagram", "facebook", "youtube")}
    again = m.start()
    again.run_once()
    again.run_once()
    assert {p: len(m.dry[("ghumr", p)].sent) for p in published} == published
    assert len(m.phone) == 1


def test_reject_in_the_real_path_publishes_nothing(tmp_path: Path) -> None:
    m = Machine(tmp_path)
    m.subject.run_once()
    approval = m.result()["approval_id"]
    assert "Rejected" in m.posts.reject(approval, "telegram")
    m.subject.run_once()
    assert m.result()["status"] == "rejected"
    assert all(not m.dry[("ghumr", p)].sent for p in ("instagram", "facebook", "youtube"))


def test_the_kit_button_format_approves_through_the_same_path(tmp_path: Path) -> None:
    m = Machine(tmp_path)
    m.subject.run_once()
    reply = m.posts.ghumr_button("ghumr:ghumr-romansilk-test-2026-12-23:approve", "telegram")
    assert reply.startswith("Approved")
    m.subject.run_once()
    assert m.result()["status"] == "test_approved"


def test_a_real_reshuffle_makes_a_new_audible_reel_and_one_more_card(tmp_path: Path) -> None:
    m = Machine(tmp_path)
    shutil.copy(m.music / "other-song.mp3", m.music / "festive" / "second-festive.mp3")
    m.subject.run_once()
    first = m.result()
    done = m.subject.reshuffle("ghumr-romansilk-test-2026-12-23")
    assert done.ok and done.chosen != first["music"]["track"]
    loudness = mean_volume(m.folder / "reel-final.mp4")
    assert loudness is not None and loudness > -60.0
    assert len(m.phone) == 2
    old = m.executor.approvals.get(first["approval_id"])
    assert old is not None and old.outcome.value == "refused"
    assert m.result()["version"] == 2 and SimpleNamespace(x=1).x == 1
