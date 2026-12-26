"""The Higgsfield cost gate: nothing is submitted before his Approve, and an empty balance
falls back to the free edit at once, with no retry, and stops the offers until topped up.

Higgsfield is reached only through a fake exchange; nothing here calls the network.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from PIL import Image

from aos.adapters.media.higgsfield import HiggsfieldVideo
from aos.app.execution.catalogue import build_registry
from aos.app.execution.executor import Executor
from aos.app.marketing.higgsfield_health import OUT_OF_CREDIT, HiggsfieldHealth
from aos.app.marketing.paid_video import PaidVideos
from aos.app.marketing.studio import Brand, Makers, Studio
from aos.domain.marketing.asset import HIGGSFIELD, MOTION_EDIT, Asset
from aos.ports.media import BrandKit, MotionBrief, Product, Rendered, Scene, VideoBrief

NOW = datetime(2026, 12, 9, 10, tzinfo=UTC)
KIT = BrandKit("ghumr", "GHUMR", "https://shop.example", "#851e20", "#0a4446", "#fff", "#111")
PRODUCT = Product(
    "https://shop.example/product/cotton-kurta",
    "Cotton Kurta",
    price="₹999",
    images=tuple(f"https://shop.example/media/{i}.jpg" for i in range(3)),
)
SUBMIT = "https://api.higgsfield.ai/bytedance/seedance-2.5/image-to-video"
STATUS = "https://api.higgsfield.ai/requests/r1/status"
VIDEO = "https://cdn.example/clip.mp4"
BRIEF = VideoBrief("Cotton Kurta", (Scene("Soft cotton", 3.0), Scene("Made to move", 3.0)))


class Higgsfield:
    """A fake exchange: prices clips, accepts or refuses submissions, finishes every clip."""

    def __init__(self, submit_status: int = 200) -> None:
        self.submit_status = submit_status
        self.calls: list[tuple[str, str, dict[str, str]]] = []

    def __call__(
        self, method: str, url: str, headers: dict[str, str], data: bytes | None, timeout: float
    ) -> tuple[int, dict[str, str], bytes]:
        self.calls.append((method, url, headers))
        if "/estimate/" in url:
            return 200, {}, b'{"usd": "0.094"}'
        if url == SUBMIT:
            if self.submit_status == 403:
                return 403, {}, b'{"detail": "Insufficient balance"}'
            body = {"status": "queued", "request_id": "r1", "status_url": STATUS}
            return 200, {}, json.dumps(body).encode()
        if url == STATUS:
            return 200, {}, json.dumps({"status": "completed", "video": {"url": VIDEO}}).encode()
        if url == VIDEO:
            return 200, {}, b"mp4 bytes"
        return 404, {}, b"{}"

    @property
    def submitted(self) -> int:
        return sum(1 for _, url, _ in self.calls if url == SUBMIT)

    @property
    def priced(self) -> int:
        return sum(1 for _, url, _ in self.calls if "/estimate/" in url)


class Motion:
    def edit(
        self, stills: tuple[Path, ...], brief: MotionBrief, kit: BrandKit, out: Path
    ) -> Rendered:
        out.write_bytes(b"free edit")
        return Rendered(out, "motion-edit", "video/mp4", generator=MOTION_EDIT)

    def clip(self, still: Path, style: str, seconds: float, out: Path) -> Path:
        out.write_bytes(b"moving photo")
        return out


class Editor:
    name = "editor"

    def slideshow(self, plan: VideoBrief, kit: BrandKit, out: Path) -> Rendered:
        raise AssertionError("the motion edit is the free video")

    def finish(
        self, clips: tuple[Path, ...], plan: VideoBrief, kit: BrandKit, out: Path
    ) -> Rendered:
        out.write_bytes(b"joined")
        return Rendered(out, "template-ffmpeg", "video/mp4")


class Store:
    def __init__(self) -> None:
        self.rows: dict[str, Any] = {}

    def save(self, item: Any) -> None:
        self.rows[item.id] = item

    def get(self, key: str) -> Any:
        return self.rows.get(key)

    def recent(self, limit: int, brand: str = "") -> list[Asset]:
        return list(self.rows.values())

    def delete(self, key: str) -> None:
        self.rows.pop(key, None)

    def completed_fingerprints(self) -> set[str]:
        return set()


def world(tmp_path: Path, higgsfield: Higgsfield) -> tuple[Studio, PaidVideos, list[str]]:
    class Fetcher:
        def download(self, url: str, target: Path) -> None:
            target.parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (60, 90), (120, 30, 30)).save(target)

    paid = HiggsfieldVideo(lambda: ("key-id", "key-secret"), higgsfield, sleep=lambda _s: None)
    studio = Studio(
        brands={"ghumr": Brand(KIT, "warm", "women", ())},
        catalogue=SimpleNamespace(product=lambda url: PRODUCT),  # type: ignore[arg-type]
        fetcher=Fetcher(),  # type: ignore[arg-type]
        makers=Makers(
            compositor=None,  # type: ignore[arg-type]
            overlay=None,  # type: ignore[arg-type]
            editor=Editor(),
            motion=Motion(),
            paid=paid,
        ),
        assets=Store(),  # type: ignore[arg-type]
        plans=None,  # type: ignore[arg-type]
        root=tmp_path,
        now=lambda: NOW,
    )
    executor = Executor(build_registry(), {}, Store(), Store(), lambda: NOW)  # type: ignore[arg-type]
    told: list[str] = []
    videos = PaidVideos(
        studio,
        executor,
        HiggsfieldHealth(tmp_path / "higgsfield-health.json", lambda: NOW),
        lambda text, rows: told.append(f"{text}\n{json.dumps(rows)}" if rows else text),
        tmp_path / "higgsfield-plans.json",
        later=lambda work: work(),
    )
    studio.offers = videos.offer
    return studio, videos, told


def card_id(told: list[str]) -> str:
    return next(line for line in told if line.startswith("Higgsfield:")).split("approval ")[1][:8]


def test_nothing_is_submitted_until_he_taps_approve(tmp_path: Path) -> None:
    higgsfield = Higgsfield()
    studio, videos, told = world(tmp_path, higgsfield)

    free = studio.make_video("ghumr", PRODUCT.url, BRIEF)
    assert free.generator == MOTION_EDIT  # the free edit is made first, always
    assert higgsfield.priced == 3 and higgsfield.submitted == 0
    first = card_id(told)
    assert "Higgsfield: 3 clips, ~$0.28" in told[0]
    assert f"video {first} approve" in told[0] and f"video {first} free" in told[0]

    assert "Keeping the free edit" in videos.handle(f"video {first} free", "telegram")
    assert videos.handle(f"video {first} approve", "telegram").startswith("There is no")
    assert higgsfield.submitted == 0

    studio.make_video("ghumr", PRODUCT.url, BRIEF)
    second = card_id(told[1:])
    plans = json.loads((tmp_path / "higgsfield-plans.json").read_text("utf-8"))
    plans[second]["usd"] = 0.01  # a plan changed after the card: the approval does not cover it
    (tmp_path / "higgsfield-plans.json").write_text(json.dumps(plans), "utf-8")
    assert "not the one the card showed" in videos.handle(f"video {second} approve", "telegram")
    assert higgsfield.submitted == 0

    studio.make_video("ghumr", PRODUCT.url, BRIEF)
    third = card_id(told[2:])
    assert videos.handle(f"video {third} approve", "telegram").startswith("Approved: 3")
    assert higgsfield.submitted == 3
    made = [a for a in studio.assets.recent(10) if a.generator == HIGGSFIELD]
    assert len(made) == 1 and any(line.startswith("AI video ready") for line in told)
    assert videos.handle(f"video {third} approve", "telegram").startswith("There is no")  # once
    assert all(
        "Authorization" not in headers for _, url, headers in higgsfield.calls if url == VIDEO
    )


def test_an_empty_balance_makes_the_free_edit_with_no_retry_and_stops_the_offers(
    tmp_path: Path,
) -> None:
    higgsfield = Higgsfield(submit_status=403)
    studio, videos, told = world(tmp_path, higgsfield)
    free = studio.make_video("ghumr", PRODUCT.url, BRIEF)

    reply = videos.handle(f"video {card_id(told)} approve", "telegram")

    assert reply.startswith("Approved")
    assert higgsfield.submitted == 1  # the 403 is never retried
    assert "Higgsfield credit is used up; made the free edit instead." in told
    assert videos.status() == OUT_OF_CREDIT
    assert studio.assets.get(free.id) is not None
    assert not any(a.generator == HIGGSFIELD for a in studio.assets.recent(10))

    priced, cards = higgsfield.priced, len(told)
    again = studio.make_video("ghumr", PRODUCT.url, BRIEF)
    assert again.generator == MOTION_EDIT
    assert higgsfield.priced == priced and len(told) == cards  # no cost card while out of credit

    videos.handle("higgsfield topped up", "telegram")
    studio.make_video("ghumr", PRODUCT.url, BRIEF)
    assert len(told) == cards + 1 and told[-1].startswith("Higgsfield:")
