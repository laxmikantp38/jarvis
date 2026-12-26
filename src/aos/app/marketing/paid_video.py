"""Paid AI footage, only ever after he approves its cost on Telegram.

Every video is first made free (NVIDIA footage when its probe passes, otherwise the motion edit
of the product's own photos). When Higgsfield is set up and has credit, a card then offers the
AI version: which photo, which prompt and how many seconds per clip, each priced by Higgsfield's
own estimate, with three buttons - Approve, Use free edit, Cancel. Nothing is submitted until
he taps Approve. The approval is the ordinary kind: bound to the plan's digest (a changed plan
needs a new card), single use, and his alone (only his chat reaches the bot).

When the credit runs out (Higgsfield answers 403) the paid render stops, the free edit stands,
he is told in one line, and no card is sent again until he says "Higgsfield topped up" or
stores a different key. Nothing here ever tops up or retries a 403.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import uuid4

from aos.app.execution.executor import Executor
from aos.app.marketing.higgsfield_health import HiggsfieldHealth
from aos.app.marketing.studio import Studio, StudioError
from aos.app.marketing.video_style import captions, chosen_style
from aos.domain.execution.approval import ApprovalError, Channel, Outcome, Request
from aos.domain.execution.permission import Level
from aos.domain.marketing.asset import Asset
from aos.ports.media import MediaError, OutOfCredit, PaidVideoGenerator, Product, Scene, VideoBrief
from aos.ports.web import WebError

log = logging.getLogger(__name__)

TOOL = "marketing.paid_video"
VERB = "video"
FREE_LABEL = "Free edit · ₹0"
Rows = tuple[tuple[tuple[str, str], ...], ...]
Send = Callable[[str, Rows], None]
Later = Callable[[Callable[[], None]], None]
KEPT = 40
"""Plans kept on disk; older ones have long expired."""


def in_background(work: Callable[[], None]) -> None:
    """A one-off thread for one approved render; it ends when the video does."""
    threading.Thread(target=work, name="paid-video", daemon=True).start()


@dataclass(frozen=True, slots=True)
class Clip:
    image: str
    prompt: str
    seconds: int


@dataclass
class PaidVideos:
    studio: Studio
    executor: Executor
    health: HiggsfieldHealth
    send: Send
    plans_file: Path
    later: Later = in_background

    # --- what he sees before anything is spent -------------------------------------------

    @property
    def generator(self) -> PaidVideoGenerator | None:
        return self.studio.makers.paid

    def usable(self) -> bool:
        paid = self.generator
        return paid is not None and paid.available and not self.health.blocked(paid.key_hint)

    def status(self) -> str:
        paid = self.generator
        if paid is None:
            return "not_set_up"
        return self.health.status(paid.available, paid.key_hint)

    def engine(self, brand: str, product_url: str, style: str = "") -> dict[str, Any]:
        """Which engine a new video would use, and what it would cost him."""
        animator = self.studio.makers.animator
        free = {"engine": "free", "label": FREE_LABEL, "usd": 0.0, "style": ""}
        if animator is not None and animator.available:
            free |= {"engine": "nvidia", "label": "NVIDIA AI footage · free"}
        if not self.usable():
            return free
        product = self.studio.product(product_url)
        look = chosen_style(style, product, brand)
        try:
            usd = sum(self._price(self.plan(product, look)))
        except OutOfCredit as empty:
            self._ran_out(str(empty))
            return free | {"style": look}
        except MediaError:
            label = "Higgsfield · price unknown, needs your OK on Telegram"
            return {"engine": "higgsfield", "label": label, "usd": 0.0, "style": look}
        label = f"Higgsfield · ~${usd:.2f}, needs your OK on Telegram"
        return {"engine": "higgsfield", "label": label, "usd": round(usd, 3), "style": look}

    def plan(self, product: Product, style: str) -> tuple[Clip, ...]:
        """Which photo, which prompt and how many seconds, clip by clip."""
        paid = self.generator
        if paid is None or not product.images:
            return ()
        return tuple(
            Clip(product.images[i % len(product.images)], prompt, seconds)
            for i, (prompt, seconds) in enumerate(paid.prompts(style))
        )

    def offer(self, asset: Asset, product: Product, brief: VideoBrief) -> None:
        """Studio.offers: after a free video, the card for the AI version, when one may be."""
        if not self.usable():
            return
        clips = self.plan(product, brief.style)
        if not clips:
            return
        try:
            prices = self._price(clips)
        except OutOfCredit as empty:
            self._ran_out(str(empty))
            return
        except MediaError as failure:
            log.info("no Higgsfield price for %s: %s", asset.id, failure)
            return
        record = {
            "brand": asset.brand,
            "product_url": product.url,
            "title": brief.title or product.title,
            "style": brief.style,
            "end_card": brief.end_card_text,
            "voiceover": brief.voiceover,
            "clips": [[c.image, c.prompt, c.seconds] for c in clips],
            "usd": round(sum(prices), 3),
            "free_asset": asset.id,
        }
        digest = _digest(record)
        request = Request(
            id=uuid4().hex[:8],
            tool=TOOL,
            level=Level.APPROVAL,
            action=f"Spend about ${sum(prices):.2f} on Higgsfield AI footage",
            target=asset.id,
            consequences=f"Higgsfield bills the balance for {len(clips)} clips; plan {digest[:8]}",
            requested_at=self.studio.now(),
            fingerprint=digest,
        )
        self.executor.approvals.save(request)
        self._keep(request.id, record | {"digest": digest})
        self.send(_card_text(record, prices, request.id, digest), _rows(request.id, sum(prices)))

    # --- his answer ----------------------------------------------------------------------

    def handle(self, raw: str, channel: str) -> str:
        words = raw.strip().lower().split()
        if words[:1] == ["higgsfield"]:
            self.health.topped_up()
            return "Higgsfield is back on. The next video shows its cost before anything is spent."
        if len(words) < 3:  # noqa: PLR2004 - video, id, verb
            return "Use the card's buttons: approve, free or cancel."
        reference, verb = words[1], words[2]
        if verb not in {"approve", "free", "cancel"}:
            return "Use the card's buttons: approve, free or cancel."
        request, record = self._open(reference)
        if request is None or record is None:
            return f"There is no Higgsfield card {reference} waiting."
        via = Channel.LOCAL_UI if channel in {"local-ui", "cli"} else Channel.TELEGRAM
        if verb == "approve":
            return self._approve(request, record, via)
        with contextlib.suppress(ApprovalError):
            self.executor.decide(reference, granted=False, via=via)
        if verb == "free":
            return f"Keeping the free edit {record['free_asset']}. Nothing was spent."
        with contextlib.suppress(StudioError):
            self.studio.reject(str(record["free_asset"]))
        return "Cancelled. Nothing was spent, and the free edit is set aside too."

    def _approve(self, request: Request, record: dict[str, Any], via: Channel) -> str:
        if _digest({k: v for k, v in record.items() if k != "digest"}) != request.fingerprint:
            return "That plan is not the one the card showed, so nothing was spent."
        if not self.usable():
            return "Higgsfield is out of credit or not set up, so the free edit stands."
        try:
            granted = self.executor.decide(request.id, granted=True, via=via)
            self.executor.approvals.save(granted.spend(self.studio.now()))
        except ApprovalError as refusal:
            return str(refusal)
        self.later(lambda: _quietly(self.render, record))
        return (
            f"Approved: {len(record['clips'])} Higgsfield clips, about ${record['usd']:.2f}. "
            "I will send the video when it is made."
        )

    # --- the paid render -----------------------------------------------------------------

    def render(self, record: dict[str, Any]) -> Asset | None:
        """The approved plan, made. Out of credit: the free edit stands and he is told."""
        brand, url = str(record["brand"]), str(record["product_url"])
        try:
            product = self.studio.product(url)
            images = [c[0] for c in record["clips"]]
            if list(product.images[: len(images)]) != images[: len(product.images)]:
                self.send("The product's photos changed since the card; nothing was spent.", ())
                return None
            asset = self.studio.make_video(brand, url, self._brief(record, product), paid=True)
        except OutOfCredit as empty:
            self._ran_out(str(empty))
            self._free_stands(record)
            self.send("Higgsfield credit is used up; made the free edit instead.", ())
            return None
        except (MediaError, StudioError, WebError) as failure:
            log.warning("the Higgsfield video failed: %s", failure)
            self.send(f"The Higgsfield video failed ({failure}); the free edit stands.", ())
            return None
        self.send(
            f"AI video ready: {asset.id} ({len(record['clips'])} Higgsfield clips, about "
            f"${record['usd']:.2f}). It waits as a draft in the Content Studio.",
            (),
        )
        return asset

    def _brief(self, record: dict[str, Any], product: Product) -> VideoBrief:
        clips = record["clips"]
        brand = self.studio.brand(str(record["brand"]))
        plain = VideoBrief(str(record["title"]), ())
        words = list(captions(product, plain, brand.voice))[: len(clips)]
        words += [""] * (len(clips) - len(words))
        scenes = tuple(
            Scene(line, float(seconds), prompt=prompt)
            for line, (_, prompt, seconds) in zip(words, clips, strict=True)
        )
        return VideoBrief(
            str(record["title"]),
            scenes,
            voiceover=str(record.get("voiceover", "")),
            end_card_text=str(record.get("end_card", "")),
            style=str(record["style"]),
        )

    def _free_stands(self, record: dict[str, Any]) -> None:
        """The free edit made with the card is the fallback; made again only if it is gone."""
        if self.studio.assets.get(str(record["free_asset"])) is not None:
            return
        brief = VideoBrief(str(record["title"]), (Scene(str(record["title"]), 3.0),))
        brief = VideoBrief(brief.title, brief.scenes, style=str(record["style"]))
        with contextlib.suppress(MediaError, StudioError, WebError):
            self.studio.make_video(str(record["brand"]), str(record["product_url"]), brief, False)

    def _ran_out(self, message: str) -> None:
        paid = self.generator
        self.health.out_of_credit(paid.key_hint if paid else "", message)

    def _price(self, clips: tuple[Clip, ...]) -> list[float]:
        paid = self.generator
        if paid is None:
            msg = "Higgsfield is not set up"
            raise MediaError(msg)
        return [paid.estimate(c.image, c.prompt, c.seconds) for c in clips]

    # --- the plans on disk ---------------------------------------------------------------

    def _open(self, reference: str) -> tuple[Request | None, dict[str, Any] | None]:
        request = self.executor.approvals.get(reference)
        if request is None or request.tool != TOOL:
            return None, None
        if request.status(self.studio.now()) is not Outcome.PENDING:
            return None, None
        return request, self._plans().get(reference)

    def _keep(self, reference: str, record: dict[str, Any]) -> None:
        plans = self._plans()
        plans[reference] = record
        newest = dict(list(plans.items())[-KEPT:])
        self.plans_file.parent.mkdir(parents=True, exist_ok=True)
        self.plans_file.write_text(json.dumps(newest), "utf-8")

    def _plans(self) -> dict[str, dict[str, Any]]:
        try:
            body = json.loads(self.plans_file.read_text("utf-8"))
        except (OSError, ValueError):
            return {}
        return body if isinstance(body, dict) else {}


def _quietly(render: Callable[[dict[str, Any]], object], record: dict[str, Any]) -> None:
    """The render on its own thread: a failure is logged, never lost silently."""
    try:
        render(record)
    except Exception:
        log.exception("the paid video render failed")


def _digest(record: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(record, sort_keys=True).encode()).hexdigest()[:16]


def _card_text(record: dict[str, Any], prices: list[float], reference: str, digest: str) -> str:
    lines = [
        f"Higgsfield: {len(prices)} clips, ~${sum(prices):.2f}",
        f"{record['title']} ({record['style']}, 720p, AI footage from the product's photos)",
    ]
    for number, ((_, prompt, seconds), usd) in enumerate(
        zip(record["clips"], prices, strict=True), 1
    ):
        lines.append(f"Clip {number}: photo {number}, {seconds} s, ~${usd:.2f} - {prompt[:90]}")
    lines += [
        f"The free edit {record['free_asset']} is already made and costs nothing.",
        "Approve spends the money; Use free edit keeps the free one; Cancel drops both.",
        f"Plan {digest[:8]} · approval {reference} · open 24 h",
    ]
    return "\n".join(lines)


def _rows(reference: str, usd: float) -> Rows:
    tap = f"{VERB} {reference}"
    return (
        ((f"Approve ~${usd:.2f}", f"{tap} approve"),),
        (("Use free edit", f"{tap} free"), ("Cancel", f"{tap} cancel")),
    )
