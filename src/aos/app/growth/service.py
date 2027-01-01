"""Zara's working parts: run a report, keep recommendations, guard the budget.

`run_if_due` is called from the existing one-second tick; it does nothing (no network, no disk
read beyond a small marker) until the configured time of a day it has not yet run. There is no
thread of its own. A report with no Business API behind it is stored and shown as "data
unavailable", and is sent to Telegram only when that is news (the first time, or a new reason).
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from dataclasses import replace
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any
from zoneinfo import ZoneInfo

from aos.app.growth import report as reports
from aos.app.growth.advisor import Assessment, assess
from aos.app.growth.brevity import compact
from aos.app.growth.collect import NO_TRAFFIC_GAP, collect
from aos.app.growth.learning import StudyTime
from aos.app.growth.merchant import NOT_CONNECTED as MERCHANT_NOT_CONNECTED
from aos.app.growth.merchant import collect_merchant
from aos.app.growth.shop_watch import ShopWatch
from aos.app.growth.web import collect_web
from aos.app.growth.web_report import NOT_CONNECTED
from aos.domain.growth import budget as ledger
from aos.domain.growth.recommendation import (
    Evidence,
    InvalidRecommendation,
    Kind,
    Recommendation,
    Status,
    recommendation_id,
)
from aos.domain.growth.snapshot import Snapshot
from aos.ports.business import BusinessApi
from aos.ports.growth import GrowthStore
from aos.ports.reporting import GoogleReporting

log = logging.getLogger(__name__)

DELEGATES = ("manager", "producer")
"""The employees a recommendation may be proposed to: the content side only."""
WORKSPACE = "ghumr"
KEEP_RECOMMENDATIONS = 200
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")

MESSAGE_MAX = 500
"""The longest message Zara starts to the owner; a phone reads it, so it stays short."""
Assign = Callable[..., object]
"""team.assign: (member, brief, title=, origin=, project=) -> a job with an `id`."""


class GrowthError(ValueError):
    """A request Zara's service refuses, with the reason in words."""


class GrowthService:
    def __init__(  # noqa: PLR0913 - the collaborators, all keyword-only
        self,
        *,
        api: BusinessApi,
        store: GrowthStore,
        now: Callable[[], datetime],
        zone: ZoneInfo,
        tell: Callable[[str], None],
        paused: Callable[[], bool] = lambda: False,
        enabled: bool = True,
        daily_at: time = time(8, 30),
        weekly_day: str = "mon",
        ceiling: Decimal = ledger.CEILING_RUPEES,
        assign: Assign | None = None,
        reporting: GoogleReporting | None = None,
        shop_host: str = "",
        message: Callable[[str, bool], None] | None = None,
        max_messages_per_day: int = 5,
        message_max: int = MESSAGE_MAX,
    ) -> None:
        self._api = api
        self._reporting = reporting
        self._shop_host = shop_host.strip().lower()
        self._store = store
        self._now = now
        self._zone = zone
        self._tell = tell
        self._paused = paused
        self._enabled = enabled
        self._daily_at = daily_at
        self._weekly_day = weekly_day.strip().lower()[:3]
        self._ceiling = min(ceiling, ledger.CEILING_RUPEES)
        self._assign = assign
        self._message = message
        self._max_messages = max_messages_per_day
        self._message_max = message_max
        self.learning: StudyTime | None = None
        self.shops: list[ShopWatch] = []
        """Free time spent on other brands' marketing; set by the wiring."""

    # --- talking to the owner ----------------------------------------------------------------

    def message_owner(self, text: str, *, important: bool = False) -> None:
        """Start a message to the owner, under Zara's name, through the normal notifier.

        The notifier decides when it goes (quiet hours, the daily budget); this only refuses an
        empty message, a paused system and a build with no way to reach him.
        """
        said = text.strip()
        if not said:
            raise GrowthError("say what the message is")
        if self._message is None:
            raise GrowthError("there is no way to reach him from here")
        if self._paused():
            raise GrowthError("everything is paused; nothing is sent until it is resumed")
        today = self._now().astimezone(self._zone).date().isoformat()
        day, _, count = self._store.last_run("messages").partition(":")
        sent = int(count) if day == today and count.isdigit() else 0
        if sent >= self._max_messages:
            raise GrowthError(
                f"you have already sent him {sent} messages today, which is the limit; "
                "keep it for tomorrow or put it in your run summary"
            )
        self._store.mark_run("messages", f"{today}:{sent + 1}")
        self._message(compact(said, self._message_max), important)

    # --- reports -----------------------------------------------------------------------------

    def run_if_due(self, now: datetime) -> list[str]:
        """Run today's daily (and on the weekly day, weekly) report once the time has come."""
        local = now.astimezone(self._zone)
        if self._paused() or not self._enabled or local.time() < self._daily_at:
            return []
        today = local.date().isoformat()
        due = ["daily"] if self._store.last_run("daily") != today else []
        if (
            WEEKDAYS[local.weekday()] == self._weekly_day
            and self._store.last_run("weekly") != today
        ):
            due.append("weekly")
        for kind in due:
            self._store.mark_run(kind, today)  # first: a failure must not repeat all day
            try:
                self.run(kind)
            except Exception:
                log.exception("growth %s report failed", kind)
        return due

    def run(self, kind: str, *, send: bool = True) -> dict[str, Any]:
        """Collect, assess, store and (by default) tell the owner. Reads only."""
        if kind not in reports.KINDS:
            raise GrowthError("kind must be daily or weekly")
        now = self._now()
        today = now.astimezone(self._zone).date()
        end = today - timedelta(days=1)
        start = end if kind == "daily" else end - timedelta(days=6)
        snapshot = self._with_web(collect(self._api, start, end, now), today)
        if kind == "weekly":  # the feed read is about thirteen big calls: once a week is enough
            snapshot = self._with_merchant(snapshot, end)
        merchant = snapshot.merchant
        assessment = self._synced(
            assess(snapshot, now),
            available=snapshot.available,
            now=now,
            keep_feed=not (merchant is not None and merchant.ok and merchant.complete),
        )
        report = reports.build(kind, snapshot, assessment, self.budget_status(now), now)
        previous = self._store.latest_report(kind)
        self._store.save_report(kind, report)
        if send and self._worth_telling(report, previous):
            self._tell(str(report["text"]))
        return report

    def _with_web(self, snapshot: Snapshot, today: date) -> Snapshot:
        """Add GA4 and Search Console (28 days to yesterday) when they are wired in."""
        if self._reporting is None or not snapshot.available:
            return snapshot
        web = collect_web(self._reporting, self._api, today - timedelta(days=1))
        gaps = [g for g in snapshot.gaps if g != NO_TRAFFIC_GAP] + web.gaps
        if not web.ga4_ok:
            gaps.append(
                "visit-to-order conversion is not available: Google Analytics is not connected "
                "or could not be read"
            )
        if not web.connected:
            gaps.append(NOT_CONNECTED)
        return replace(snapshot, web=web, gaps=gaps)

    def _with_merchant(self, snapshot: Snapshot, end: date) -> Snapshot:
        """Add the Google Merchant Center feed read when Google reporting is wired in."""
        if self._reporting is None or not snapshot.available:
            return snapshot
        published = snapshot.stock.published if snapshot.stock else snapshot.products_total
        merchant = collect_merchant(self._reporting, published, end, self._shop_host)
        gaps = [*snapshot.gaps, *merchant.gaps]
        if not merchant.ok:
            gaps.append(MERCHANT_NOT_CONNECTED)
        return replace(snapshot, merchant=merchant, gaps=gaps)

    @staticmethod
    def _worth_telling(report: dict[str, Any], before: dict[str, Any] | None) -> bool:
        if report["available"] or before is None:
            return True
        return bool(before.get("available")) or before.get("reason") != report["reason"]

    def latest(self, kind: str) -> dict[str, Any] | None:
        return self._store.latest_report(kind)

    def days(self, count: int = 14) -> list[dict[str, str]]:
        return self._store.daily_revenue(count)

    def newest(self) -> dict[str, Any] | None:
        found = [r for r in (self.latest("daily"), self.latest("weekly")) if r]
        return max(found, key=lambda r: str(r["generated_at"]), default=None)

    # --- recommendations ---------------------------------------------------------------------

    def recommendations(self) -> list[Recommendation]:
        return self._store.recommendations()

    def _synced(
        self, found: Assessment, *, available: bool, now: datetime, keep_feed: bool = False
    ) -> Assessment:
        """Merge today's findings with what is stored: decisions stay, stale proposals lapse.

        `keep_feed`: the Shopping feed was not (fully) read this run, so its proposals are left as
        they are instead of lapsing.
        """
        stored = {r.id: r for r in self._store.recommendations()}
        current: list[Recommendation] = []
        for rec in found.recommendations:
            old = stored.get(rec.id)
            if old is not None and old.status is not Status.PROPOSED:
                current.append(old)  # he already decided on this one: it stays decided
                continue
            fresh = replace(rec, extra={**rec.extra, "source": "advisor"})
            current.append(fresh)
            stored[rec.id] = fresh
        seen = {r.id for r in found.recommendations}
        if available:
            for old in list(stored.values()):
                is_advice = old.extra.get("source") == "advisor"
                feed = keep_feed and old.kind is Kind.MERCHANT
                if is_advice and old.status.open and old.id not in seen and not feed:
                    stored[old.id] = old.with_status(Status.SUPERSEDED, now, "no longer supported")
        self._store.save_recommendations(self._trimmed(list(stored.values())))
        return Assessment(tuple(current), found.cautions)

    @staticmethod
    def _trimmed(items: list[Recommendation]) -> list[Recommendation]:
        items.sort(key=lambda r: r.created_at, reverse=True)
        return items[:KEEP_RECOMMENDATIONS]

    def recommend(  # noqa: PLR0913 - the fields of one record
        self,
        *,
        title: str,
        action: str,
        metrics: list[str],
        expected_effect: str,
        risk: str,
        data_gaps: tuple[str, ...] = (),
        delegate_to: str = "",
    ) -> Recommendation:
        """A recommendation of his own: its evidence is copied from the latest report, not typed."""
        latest = self.newest()
        if latest is None or not latest.get("available"):
            raise GrowthError("there is no readable report yet, so there is nothing to cite")
        known: dict[str, str] = dict(latest.get("metrics", {}))
        unknown = [m for m in metrics if m not in known]
        if unknown:
            raise GrowthError(
                f"not in the latest report: {', '.join(unknown)}. Cite only these: "
                + ", ".join(sorted(known))
            )
        if delegate_to and delegate_to not in DELEGATES:
            raise GrowthError(f"a proposal may go to {' or '.join(DELEGATES)} only")
        basis = latest.get("margin", {}) or {}
        evidence = tuple(
            Evidence(
                m,
                m.replace(".", " ").replace("_", " "),
                known[m],
                str(basis.get("contribution_basis", "actual"))
                if m.startswith("margin")
                else "actual",
            )
            for m in metrics
        )
        try:
            rec = Recommendation(
                id=recommendation_id(Kind.CONTENT if delegate_to else Kind.DATA, title.lower()),
                kind=Kind.CONTENT if delegate_to else Kind.DATA,
                title=title.strip(),
                action=action.strip(),
                evidence=evidence,
                expected_effect=expected_effect.strip(),
                risk=risk.strip(),
                created_at=self._now(),
                delegate_to=delegate_to,
                data_gaps=data_gaps,
                extra={"source": "kabir"},
            )
        except InvalidRecommendation as refusal:
            raise GrowthError(str(refusal)) from None
        kept = [r for r in self._store.recommendations() if r.id != rec.id]
        self._store.save_recommendations(self._trimmed([rec, *kept]))
        return rec

    def propose_delegation(self, rec_id: str, member: str) -> Recommendation:
        """Attach a hand-over to a proposed recommendation. Nothing is assigned until he approves."""
        if member not in DELEGATES:
            raise GrowthError(f"a proposal may go to {' or '.join(DELEGATES)} only")
        found = self._one(rec_id)
        if not found.status.open:
            raise GrowthError(f"{rec_id} is already {found.status.value}")
        updated = replace(found, delegate_to=member)
        self._replace(updated)
        return updated

    def decide(self, rec_id: str, status: Status, note: str = "") -> Recommendation:
        """His decision. Approving one that names an employee hands the work over, as a job."""
        found = self._one(rec_id)
        if status is Status.PROPOSED or status is Status.SUPERSEDED:
            raise GrowthError("a decision is approved, declined or done")
        decided = found.with_status(status, self._now(), note)
        if status is Status.APPROVED and found.delegate_to and not found.job_id:
            decided = replace(decided, job_id=self._hand_over(found))
        self._replace(decided)
        return decided

    def _hand_over(self, rec: Recommendation) -> str:
        if self._assign is None:
            raise GrowthError("the team is not available to take this work")
        evidence = "; ".join(f"{e.label}: {e.value}" for e in rec.evidence)
        brief = (
            f"Proposal from the Chief Growth Officer, approved by the owner.\n{rec.title}\n"
            f"What to do: {rec.action}\nEvidence: {evidence}\nExpected: {rec.expected_effect}\n"
            f"Risk: {rec.risk}\nThis is a plan request: nothing is posted or spent without your "
            "usual approvals."
        )
        job = self._assign(
            rec.delegate_to, brief, title=rec.title[:80], origin="growth", project=WORKSPACE
        )
        return str(getattr(job, "id", ""))

    def _one(self, rec_id: str) -> Recommendation:
        found = next((r for r in self._store.recommendations() if r.id == rec_id), None)
        if found is None:
            raise GrowthError(f"no recommendation {rec_id}")
        return found

    def _replace(self, updated: Recommendation) -> None:
        rest = [r for r in self._store.recommendations() if r.id != updated.id]
        self._store.save_recommendations(self._trimmed([updated, *rest]))

    # --- budget ------------------------------------------------------------------------------

    def budget(self) -> ledger.Budget:
        return ledger.Budget(tuple(self._store.entries()), self._zone, self._ceiling)

    def budget_status(self, now: datetime) -> dict[str, str]:
        b = self.budget()
        return {
            "ceiling": f"{b.cap:,.0f}",
            "spent": f"{b.spent(now):,.2f}",
            "remaining": f"{b.remaining(now):,.2f}",
            "paid_ads": "enabled" if ledger.PAID_ADVERTISING_ENABLED else "disabled",
        }

    def spend_gate(self, inputs: dict[str, str] | Any) -> str | None:
        """Before he is even asked: why this spend cannot be put to him."""
        amount, category, _ = self._spend_inputs(inputs)
        if isinstance(amount, str):
            return amount
        return self.budget().refusal(amount, category, self._now())

    def record_spend(self, inputs: dict[str, str] | Any, approval_id: str) -> ledger.Entry:
        """After his approval: check again (the switch and the ceiling), then write the ledger."""
        if not approval_id:
            raise GrowthError("a spend is recorded only under his approval")
        amount, category, purpose = self._spend_inputs(inputs)
        if isinstance(amount, str):
            raise GrowthError(amount)
        now = self._now()
        if (why := self.budget().refusal(amount, category, now)) is not None:
            raise GrowthError(why)
        entry = ledger.Entry(
            id=uuid.uuid4().hex[:8],
            at=now,
            amount=amount,
            purpose=purpose,
            category=category,
            outcome=ledger.Outcome.RECORDED,
            approval_id=approval_id,
            recommendation_id=str(inputs.get("recommendation_id", "")).strip(),
        )
        self._store.append_entry(entry)
        return entry

    @staticmethod
    def _spend_inputs(inputs: Any) -> tuple[Decimal | str, ledger.Category, str]:
        """(amount, category, purpose); the amount is a refusal sentence when it cannot be read."""
        purpose = str(inputs.get("purpose", "")).strip()
        category = ledger.category_of(str(inputs.get("category", "")), purpose)
        try:
            amount = Decimal(str(inputs.get("amount", "")).replace(",", "").strip())
            if not amount.is_finite():
                raise InvalidOperation
        except InvalidOperation:
            return "give the amount in rupees as a number, e.g. 250", category, purpose
        if not purpose:
            return "say what the money is for", category, purpose
        return amount.quantize(Decimal("0.01")), category, purpose


def today_in(zone: ZoneInfo, now: datetime) -> date:
    return now.astimezone(zone).date()
