"""Fakes for the Chiku bridge tests: a studio, an approval store and a phone, all in memory.

Nothing here reaches a network, Telegram, Meta or YouTube.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from aos.app.marketing.chiku.files import state_path
from aos.app.marketing.chiku.followups import FollowUps
from aos.app.marketing.chiku.inbox import ChikuInbox
from aos.app.marketing.chiku.media import ReelMaker
from aos.app.marketing.post_snapshot import describe, snapshot
from aos.app.marketing.studio import ExternalVideo
from aos.domain.execution.approval import Channel, Outcome, Request
from aos.domain.execution.permission import Level
from aos.domain.marketing.asset import Asset, AssetKind, AssetStatus
from aos.ports.comment import Commented

NOW = datetime(2026, 12, 22, 18, 0, tzinfo=UTC)
PRODUCT = "https://ghumr.in/product/romansilk-anarkali-set-with-dupatta-in-maroon-and-teal"


def job(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "job_id": "ghumr-test-1",
        "brand": "ghumr",
        "status": "ready",
        "targets": ["instagram:@ghumr.in", "facebook:Ghumr", "youtube"],
        "product": {"name": "Romansilk Anarkali Set", "price_inr": 1979,
                    "sizes": ["XS", "S", "M", "L", "XL", "XXL"], "url": PRODUCT},
        "caption_instagram": "Festive Anarkali look\nRomansilk Anarkali Set - Rs 1,979\n#GHUMR",
        "caption_facebook": f"Festive look\nShop: {PRODUCT}?utm_source=facebook\n#GHUMR",
        "music": {"mode": "local_mp3_random", "type": "festive", "mood": "romantic Bollywood",
                  "keywords": ["romantic", "bollywood"], "start_seconds": 0, "volume": 1.0},
        "approval": {"channel": "telegram", "method": "inline_buttons", "required": True},
    }
    return {**base, **over}


class Assets:
    def __init__(self) -> None:
        self.by_id: dict[str, Asset] = {}

    def save(self, asset: Asset) -> None:
        self.by_id[asset.id] = asset

    def get(self, asset_id: str) -> Asset | None:
        return self.by_id.get(asset_id)

    def recent(self, limit: int = 60, brand: str = "") -> list[Asset]:
        return list(self.by_id.values())[:limit]

    def delete(self, asset_id: str) -> None:
        self.by_id.pop(asset_id, None)


@dataclass
class Done:
    ok: bool
    platform: str
    post_id: str = ""
    url: str = ""
    error: str = ""
    state: str = "published"


class FakePublishing:
    def __init__(self) -> None:
        self.calls: list[tuple[str, list[str], str]] = []
        self.fail = False

    def publish(self, asset_id: str, platforms: list[str], approval_id: str = "", **_: Any) -> list[Done]:
        self.calls.append((asset_id, platforms, approval_id))
        if self.fail:
            return [Done(False, platforms[0], error="story refused")]
        return [Done(True, platforms[0], f"story-{platforms[0]}", f"https://x/{platforms[0]}")]


class FakeStudio:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.assets = Assets()
        self.imports = 0
        self.mode = "test"
        self.publishers: dict[tuple[str, str], Any] = {}
        self.publishing = FakePublishing()

    def platforms_for(self, brand: str) -> list[str]:
        return ["facebook", "instagram", "youtube"]

    def publish_mode(self, brand: str) -> str:
        return self.mode

    def file_of(self, asset: Asset) -> Path:
        return self.root / asset.path

    def reject(self, asset_id: str) -> Asset:
        asset = self.assets.by_id[asset_id].rejected()
        self.assets.save(asset)
        return asset

    def import_external_video(self, source: Path, spec: ExternalVideo) -> Asset:
        self.imports += 1
        asset = self.assets.get(spec.asset_id)
        if asset is None:
            target = self.root / "ghumr" / "chiku" / f"{spec.asset_id}.mp4"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(source.read_bytes())
            asset = Asset(
                id=spec.asset_id, brand=spec.brand, kind=AssetKind.VIDEO,
                path=f"ghumr/chiku/{spec.asset_id}.mp4", created_at=NOW,
                product_url=spec.product_url, product_title=spec.product_title,
                caption=spec.caption, title=spec.title, ig_caption=spec.ig_caption,
                fb_caption=spec.fb_caption, link=spec.link, hashtags=spec.hashtags,
                platforms=spec.platforms, format="reel", youtube=dict(spec.youtube),
                generator=spec.generator, notes=spec.notes, made_by=spec.made_by,
                followups=dict(spec.followups),
            )
            self.assets.save(asset)
        return asset


class Approvals:
    def __init__(self) -> None:
        self.by_id: dict[str, Request] = {}

    def get(self, approval_id: str) -> Request | None:
        return self.by_id.get(approval_id)

    def save(self, request: Request) -> None:
        self.by_id[request.id] = request

    def recent(self, limit: int) -> list[Request]:
        return list(self.by_id.values())[:limit]


class FakeExecutor:
    """Asks like the real one: the exact post, comments and all, is pinned on the request."""

    def __init__(self, studio: FakeStudio) -> None:
        self.studio = studio
        self.approvals = Approvals()
        self.requests: list[tuple[str, dict[str, str], str]] = []

    def request(self, tool: str, inputs: dict[str, str], target: str,
                consequences: str = "") -> Request:
        self.requests.append((tool, inputs, target))
        request = Request(
            id=f"appr{len(self.requests):04d}", tool=tool, level=Level.APPROVAL,
            action="publish", target=target, consequences=consequences + self._pinned(inputs),
            requested_at=NOW, fingerprint=f"fp{len(self.requests)}",
        )
        self.approvals.save(request)
        return request

    def _pinned(self, inputs: dict[str, str]) -> str:
        asset = self.studio.assets.by_id[inputs["asset_id"]]
        return describe(snapshot(asset, self.studio.file_of(asset),
                                 inputs["platforms"].split(","), {}))

    def decide(self, request_id: str, *, granted: bool, via: Channel,
               chosen: tuple[tuple[str, str], ...] = ()) -> Request:
        request = self.approvals.by_id[request_id]
        decided = request.grant(NOW, via, chosen) if granted else request.refuse(NOW, via)
        self.approvals.save(decided)
        return decided


@dataclass
class FakeCommenter:
    """A platform that takes comments; `reply` decides what it answers."""

    platform: str
    reply: Commented = field(default_factory=lambda: Commented(True, "c-1"))
    sent: list[tuple[str, str]] = field(default_factory=list)

    def comment(self, post_id: str, text: str) -> Commented:
        self.sent.append((post_id, text))
        return self.reply


@dataclass
class World:
    root: Path
    inbox_dir: Path
    music: Path
    studio: FakeStudio
    executor: FakeExecutor
    notified: list[tuple[str, tuple[str, ...]]]
    mixes: list[tuple[str, str, float, float]]
    stories: list[tuple[str, str]]
    commenters: dict[str, FakeCommenter]
    loudness: list[float | None]
    subject: ChikuInbox

    def inbox(self) -> ChikuInbox:
        return self.subject

    def restart(self, **over: Any) -> ChikuInbox:
        """A new service process over the same folders: nothing is remembered but the files."""
        self.subject = build_inbox(self, **over)
        return self.subject

    def drop(self, data: dict[str, Any], video: bytes = b"fake-mp4") -> Path:
        folder = self.inbox_dir / str(data["job_id"])
        folder.mkdir(parents=True)
        (folder / "job.json").write_text(json.dumps(data), encoding="utf-8")
        (folder / "reel-muted.mp4").write_bytes(video)
        return folder

    def result(self, folder: Path) -> dict[str, Any]:
        return json.loads((folder / "result.json").read_text(encoding="utf-8"))

    def stored(self, folder: Path) -> dict[str, Any]:
        return json.loads((folder / "job.json").read_text(encoding="utf-8"))

    def record(self, folder: Path) -> dict[str, Any]:
        """The service's own state for a job, kept away from the inbox."""
        return json.loads(state_path(folder).read_text(encoding="utf-8"))["state"]

    def edit_record(self, folder: Path, **changes: Any) -> None:
        held = json.loads(state_path(folder).read_text(encoding="utf-8"))
        held["state"].update(changes)
        state_path(folder).write_text(json.dumps(held), encoding="utf-8")

    def tracks(self, *names: str) -> None:
        for name in names:
            target = self.music / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(f"audio:{name}".encode())

    def decide(self, folder: Path, *, granted: bool, live_urls: dict[str, str] | None = None) -> None:
        """The owner's tap. `live_urls` = what the publish left on the asset (live mode)."""
        state = self.record(folder)
        via = Channel.TELEGRAM
        request = self.executor.decide(state["approval_id"], granted=granted, via=via)
        asset = self.studio.assets.by_id[state["asset_id"]]
        if not granted:
            self.studio.assets.save(asset.rejected())
        elif live_urls is not None:
            self.executor.approvals.save(replace(request, outcome=Outcome.USED))
            self.studio.assets.save(replace(
                asset, published=dict(live_urls), status=AssetStatus.PUBLISHED))


def build_inbox(world: World, **over: Any) -> ChikuInbox:
    def fake_mixer(video: Path, track: Path, out: Path, start: float, volume: float) -> None:
        world.mixes.append((video.name, track.name, start, volume))
        out.write_bytes(video.read_bytes() + b"+" + track.read_bytes())

    def fake_story(video: Path, out: Path, name: str, price: str, sizes: str) -> Path:
        world.stories.append((name, price))
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"story-jpeg")
        return out

    world.studio.publishers = {("ghumr", p): c for p, c in world.commenters.items()}
    settings: dict[str, Any] = {
        "reels": ReelMaker(world.music, fake_mixer, lambda _path: world.loudness[0]),
        "followups": FollowUps(world.studio, lambda: NOW, fake_story),  # type: ignore[arg-type]
    }
    settings.update(over)
    notify = settings.pop("notify", lambda text, ids, files: world.notified.append((text, ids)))
    return ChikuInbox(
        world.inbox_dir, world.studio, world.executor,  # type: ignore[arg-type]
        notify, lambda: NOW, **settings,
    )


def make_world(root: Path) -> World:
    music = root / "music"
    music.mkdir()
    studio = FakeStudio(root / "media")
    world = World(
        root=root, inbox_dir=root / "inbox", music=music, studio=studio,
        executor=FakeExecutor(studio), notified=[], mixes=[], stories=[],
        commenters={p: FakeCommenter(p) for p in ("instagram", "facebook", "youtube")},
        loudness=[-20.0], subject=None,  # type: ignore[arg-type]
    )
    world.subject = build_inbox(world)
    return world
