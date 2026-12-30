"""The lead's day: the brief he works from, the count of today's reels, and the catch-up check.

Zara leads the daily marketing run (`[marketing] lead`). He reads yesterday's results, talks the
day through with Meera and Zoya, puts ONE plan to the owner and, only once it is approved, has the
reels made and sends each through `marketing.publish` for its own approval. One job cannot always
carry all of that (a restart, a step budget, a crash), so a cheap check on the existing tick looks at
the day's progress and, when it is short, starts a short job for what is left. It never produces
anything before the plan is approved, never loops (a few jobs a day at most) and holds back during a
pause, quiet hours or when the day's notification budget is spent. No model is called unless work
is outstanding.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from aos.app.growth import plan as plans
from aos.app.growth.brevity import BREVITY_RULE
from aos.app.marketing import reel_copy
from aos.app.marketing.post_card import approved_platforms, asset_of
from aos.app.marketing.style_guide import condensed
from aos.domain.execution.approval import Outcome, Request
from aos.domain.marketing.asset import FACEBOOK, INSTAGRAM, Asset, AssetKind, AssetStatus

log = logging.getLogger(__name__)

TITLE_DAILY = "Daily marketing - "
TITLE_CATCHUP = "Finish today's reels - "
TITLE_PLAN = "Plan today's reels - "
LEAD_TITLES = (TITLE_DAILY, TITLE_CATCHUP, TITLE_PLAN)
PUBLISH = "marketing.publish"
YOUTUBE = "youtube"
REEL_PLATFORMS = (INSTAGRAM, FACEBOOK, YOUTUBE)
SLOT_HOURS = (11, 14, 17, 19, 21)
"""IST-ish posting times spread over the day; the zone is the configured one."""
MIN_SLOT_GAP = timedelta(minutes=45)
REMINDER = "Today's marketing plan is waiting for you. Approve, refuse or reply with changes."
DIRECTION = (
    "I have sent {n} plans today and none is approved. Which direction do you prefer for "
    "today's reels: products, look or timing? Reply and I will plan around it."
)


def is_lead_job(title: str, member: str, lead: str) -> bool:
    """A job of the lead's daily run (morning, plan or catch-up): it gets the larger step budget."""
    return member == lead and title.startswith(LEAD_TITLES)


# --- the day's reels -----------------------------------------------------------------------


@dataclass(frozen=True)
class ReelsToday:
    target: int
    made: int
    sent: int
    published: int

    @property
    def short(self) -> int:
        return max(0, self.target - self.sent)


def reels_today(
    assets: Iterable[Asset],
    approvals: Iterable[Request],
    day: date,
    zone: ZoneInfo,
    target: int,
) -> ReelsToday:
    """A reel for today is a video asset with a publish approval requested or granted today for
    Instagram, Facebook or YouTube. `made` also counts videos made today and not yet sent."""
    videos = {a.id: a for a in assets if a.kind is AssetKind.VIDEO}
    sent: set[str] = set()
    for request in approvals:
        if request.tool != PUBLISH or not _on_day(request, day, zone):
            continue
        platforms = approved_platforms(request)
        if platforms and not set(platforms) & set(REEL_PLATFORMS):
            continue
        if (asset := asset_of(request)) in videos:
            sent.add(asset)
    made = sent | {i for i, a in videos.items() if a.created_at.astimezone(zone).date() == day}
    live = {
        i
        for i in sent
        if videos[i].published or videos[i].status in {AssetStatus.PUBLISHED, AssetStatus.PARTIAL}
    }
    return ReelsToday(target, len(made), len(sent), len(live))


def _on_day(request: Request, day: date, zone: ZoneInfo) -> bool:
    if request.requested_at.astimezone(zone).date() == day:
        return True
    granted = request.outcome in {Outcome.GRANTED, Outcome.USED}
    return bool(granted and request.decided_at and request.decided_at.astimezone(zone).date() == day)


# --- the briefs ----------------------------------------------------------------------------


def slots(day: date, zone: ZoneInfo, count: int, after: datetime | None = None) -> list[str]:
    """`count` posting times (ISO, with the zone) spread over the day, none sooner than 45
    minutes after `after`; when the day has too few left the rest go to tomorrow morning."""
    out: list[str] = []
    cursor = day
    while len(out) < count:
        for hour in SLOT_HOURS:
            at = datetime.combine(cursor, time(hour), zone)
            if after is None or at >= after + MIN_SLOT_GAP:
                out.append(at.isoformat())
                if len(out) == count:
                    break
        cursor += timedelta(days=1)
    return out


MUSIC_RULE = (
    "leave the `music` argument EMPTY - never write 'none' or any other word - so the studio mixes "
    "a random track from assets/music; an old note that says to pass music none is wrong"
)


def _production(remaining: int, times: list[str], posts: int, day: date) -> str:
    shown = ", ".join(t[11:16] for t in times)
    lines = [
        "PRODUCTION (only because the plan is approved):",
        f"- Zoya makes {remaining} reel(s), one delegate per reel with the product URL, the look "
        "(lookbook or flat-lay) and the angle. Free motion-edit route only (marketing.make_video "
        "without any paid generator), the GHUMR logo end card, and "
        f"{MUSIC_RULE}. Tell her: watch the result with marketing.describe_video, asking "
        "specifically about the very FIRST frame (a clean product shot, not a grid, a blank or "
        "a different frame) and remake once if it is wrong. The final file must not be silent: "
        "QA fails a silent reel, so if it does, remake with music left empty.",
        reel_copy.brief_rule(day),
        condensed("growth"),
        "- Meera writes the captions with marketing.caption: ig_caption, fb_caption, hashtags, "
        "cta, link (the ghumr.in product page) and a YouTube Shorts title with marketing.youtube. "
        "No prices or discount claims and no false urgency. The caption MUST exist before the "
        "publish request: QA refuses a post with no caption, so marketing.caption comes first.",
        "- When a reel and its captions are ready call marketing.publish yourself, once per reel, "
        "platforms 'instagram,facebook,youtube', with scheduled_for set to that reel's slot "
        f"({shown}) so the posts are spread over the day. Each call reaches the owner on "
        "Telegram as its own approval; if QA refuses, fix exactly those reasons and call again. "
        "Never post anything any other way.",
    ]
    if posts:
        lines.append(
            f"- Also have Meera make {posts} image post(s) with marketing.make_image and send "
            "them through marketing.publish for Instagram and Facebook."
        )
    lines += [
        "- Anything that fails is retried once, then reported honestly. Never fake a result.",
        "- Finish with ONE short message to the owner (growth.message_owner), 2-4 lines: reels "
        "made, waiting on him, published, and one thing needing attention. You may also message "
        "him on your own, at most a few times a day, when your numbers show something worth "
        "acting on: one line of what and why, and what you suggest.",
        BREVITY_RULE,
    ]
    return "\n".join(lines)


def ideas_section(per_day: int) -> str:
    """The daily growth-ideas pass: sales and audience, from every data source he has."""
    if per_day <= 0:
        return ""
    return (
        "5. GROWTH IDEAS (every day, besides the reels, and even on a day with no approved "
        "plan): study your data - growth.report, GA4 traffic and sources, Search Console queries "
        "and pages, Merchant Center status and disapprovals, the Business API orders, margin, "
        "stock and products, social insights if you have them, marketing.insights and "
        "marketing.what_works - and look for NEW ways to grow SALES and AUDIENCE (followers, "
        "reach, traffic). Read growth.ideas first. Send at most "
        f"{per_day} ideas today, best first, each with growth.suggest_idea (idea, why with the "
        "key number, effect, effort, cost, who). Free or low-cost only; anything paid is "
        "flagged, and paid ads stay off. Examples: products with traffic but no sales, a "
        "bundle or collection page for a search query that already gets impressions, a Merchant "
        "Center fix, an SEO page for queries with impressions but few clicks, a win-back "
        "message to past customers (a draft only, never sent without his approval), a Reels or "
        "Shorts series, UGC with customer consent, a restock or price test, festive timing. "
        "Approved: hand it to the member named with team.delegate; whatever goes out still needs "
        "its own approval at that moment. Refused ideas are not repeated for 30 days: suggest "
        "another."
    )


def lead_brief(  # noqa: PLR0913 - the day's facts
    day: date,
    brand: str,
    zone: ZoneInfo,
    *,
    reels: int,
    posts: int,
    plan_required: bool,
    learned: str = "",
    now: datetime | None = None,
    ideas_per_day: int = 3,
    previous: tuple[str, ...] = (),
    plan_max: int = 4,
    plan_gap: int = 20,
) -> str:
    """The morning brief for the lead (Zara): discuss, plan, get the plan approved, then produce."""
    times = slots(day, zone, reels, now)
    head = (
        f"Daily marketing run for {day:%A %d %B %Y}, brand: {brand}. You lead it, and you start "
        f"it yourself. Today's target is {reels} reels"
        + (f" and {posts} image post(s)" if posts else "")
        + " for Instagram, Facebook and YouTube Shorts.\n"
    )
    discuss = (
        "1. READ: your latest growth report (growth.latest daily and weekly), "
        "marketing.insights, marketing.what_works and marketing.assets, so you know what worked "
        "yesterday and which products were featured in the last 7 days. Also memory.recall "
        "'Marketing plan' and 'Lesson' (project ghumr): today's plan follows the weekly plan the "
        "owner agreed to, and uses what we learned from other brands.\n"
        "2. DISCUSS with the team before you decide: ask Meera (team.delegate member manager) "
        "what to feature, which looks and what timing, and Zoya (member producer) which products "
        "have enough photos for a good reel; wait for both (team.wait). Pick "
        f"{reels} DISTINCT products that are buyable and in stock with a healthy margin, each at "
        "least a week since it was last featured (the studio allows 3 reels per product per 24 "
        "hours), with variety of looks (lookbook, flat-lay).\n"
    )
    if plan_required:
        approve = (
            "3. PLAN: write ONE concise plan for the owner: the products with the reason for each "
            "(margin, buyable, what worked), the look and angle, the planned post times "
            f"({', '.join(t[11:16] for t in times)}), any marketing suggestion, and who in the "
            "team said what where it mattered (keep what you SEND short: see the Telegram rule). "
            "Send it with growth.propose_plan. You wait there until he answers; nothing is made "
            "before.\n"
            "   - Approved: carry on to production exactly as planned.\n"
            "   - Refused: you do NOT stop. Note why (if you know) with memory.remember, discuss "
            "again with Meera and Zoya taking the refusal into account, and send a DIFFERENT plan "
            "(new products, angles, times), never the same one. Do this on every refusal.\n"
            "   - Changes asked: revise the plan with the team and send it again.\n"
            f"   The system allows at most {plan_max} plans a day, {plan_gap} minutes apart, and "
            "tells you when you are over; then end your run quietly, it asks him which direction "
            "he prefers. Nothing is ever approved on his behalf.\n"
        )
    else:
        approve = (
            "3. PLAN: write the day's plan (products with reasons, looks, times) and go straight "
            "to production; every post still needs its own approval on Telegram.\n"
        )
    refused = ""
    if previous:
        refused = (
            "He REFUSED these plans today; send something clearly different:\n"
            + "\n".join(f"- {p}" for p in previous)
            + "\n"
        )
    brief = head + refused + discuss + approve + "4. " + _production(reels, times, posts, day)
    brief += "\n" + ideas_section(ideas_per_day)
    return f"{brief}\n\n{learned}" if learned.strip() else brief


def produce_brief(  # noqa: PLR0913 - the day's facts
    day: date,
    zone: ZoneInfo,
    counts: ReelsToday,
    *,
    plan: str,
    posts: int,
    now: datetime,
) -> str:
    """A short job for what is left of an approved (or unneeded) plan."""
    remaining = counts.short
    times = slots(day, zone, remaining, now)
    approved = f"The approved plan:\n{plan}\n\n" if plan else ""
    return (
        f"Finish today's reels ({day:%A %d %B %Y}). The target is {counts.target}; "
        f"{counts.sent} are already with the owner for approval, so exactly {remaining} remain. "
        f"{approved}"
        "Check marketing.assets first: a reel already made today and not yet sent goes through "
        "marketing.publish before anything new is made. Make only what is missing, never repeat a "
        "product from today or this week, and do not start another round of planning.\n"
        + _production(remaining, times, 0 if counts.sent else posts, day)
    )


# --- the catch-up check --------------------------------------------------------------------


@dataclass
class CatchUp:
    """Called from the existing scheduler tick; does nothing but read a small file and, when the
    day is short, hand the lead a short job."""

    assign: Callable[[str, str, str, str], object]
    """(member, brief, title, workspace) -> a job."""
    lead: str
    workspace: Callable[[], str]
    zone: ZoneInfo
    marker: Path
    target: int
    posts: int
    start: time
    end: time
    remind_at: time
    count: Callable[[date], ReelsToday]
    plan: Callable[[date, datetime], plans.PlanState]
    lead_busy: Callable[[], bool]
    """True while a job of the lead's run is open (running, queued or parked on the owner)."""
    morning_started: Callable[[date], bool]
    brief: Callable[[date, datetime, tuple[str, ...]], str]
    """The full lead brief (with the plans he refused), for a day with no approved plan yet."""
    paused: Callable[[], bool] = lambda: False
    may_notify: Callable[[], bool] = lambda: True
    """False in quiet hours or once the day's notification budget is spent."""
    remind: Callable[[str], None] = lambda _text: None
    enabled: bool = True
    every: timedelta = timedelta(minutes=75)
    max_per_day: int = 3
    plan_max: int = 4
    plan_gap: timedelta = timedelta(minutes=20)

    def run_if_due(self, now: datetime) -> str:
        """'', 'assign' or 'remind'. At most one check per interval, none outside the day's window."""
        local = now.astimezone(self.zone)
        if not self.enabled or self.max_per_day <= 0 or self.paused():
            return ""
        if not self.start <= local.time() < self.end:
            return ""
        day = local.date()
        state = self._load(day)
        last = state.get("last_check", "")
        if last and now - datetime.fromisoformat(last) < self.every:
            return ""
        state["last_check"] = now.isoformat()
        self._save(state)
        if not self.morning_started(day):
            return ""  # the morning run has not begun; it plans the day itself
        try:
            return self._check(now, local, state)
        except Exception:
            log.exception("the reels catch-up check failed")
            return ""

    def _check(self, now: datetime, local: datetime, state: dict[str, object]) -> str:
        day = local.date()
        plan = self.plan(day, now)
        if plan.state == plans.WAITING:
            return self._remind(local, state)  # it stays pending; the escalation keeps running
        counts = self.count(day)
        if counts.short <= 0 or self.lead_busy() or not self.may_notify():
            return ""
        if not plan.go:
            return self._replan(now, day, plan, state)
        if int(str(state.get("catchups", 0))) >= self.max_per_day:
            return ""
        brief = produce_brief(day, self.zone, counts, plan=plan.text, posts=self.posts, now=now)
        return self._start(day, f"{TITLE_CATCHUP}{day:%a %d %b}", brief, "catchups", state)

    def _replan(
        self, now: datetime, day: date, plan: plans.PlanState, state: dict[str, object]
    ) -> str:
        """No approved plan (never asked, refused, or unanswered): ask again, differently.

        He is never skipped for the day: a refusal means a new plan, spaced and capped; at the
        cap he is asked, once, which direction he prefers. Nothing is produced meanwhile."""
        if plan.proposals >= self.plan_max:
            if state.get("direction_asked"):
                return ""
            state["direction_asked"] = True
            self._save(state)
            self.remind(DIRECTION.format(n=plan.proposals))
            return "direction"
        if plan.last_asked is not None and now - plan.last_asked < self.plan_gap:
            return ""
        if int(str(state.get("plan_jobs", 0))) >= self.plan_max:
            return ""
        brief = self.brief(day, now, plan.previous)
        return self._start(day, f"{TITLE_PLAN}{day:%a %d %b}", brief, "plan_jobs", state)

    def _start(self, day: date, title: str, brief: str, counter: str, state: dict[str, object]) -> str:
        space = self.workspace()
        if not space:
            return ""
        state[counter] = int(str(state.get(counter, 0))) + 1
        self._save(state)
        self.assign(self.lead, brief, title, space)
        log.info("reels catch-up: started %r", title)
        return "assign"

    def _remind(self, local: datetime, state: dict[str, object]) -> str:
        if local.time() < self.remind_at or state.get("reminded") or not self.may_notify():
            return ""
        state["reminded"] = True
        self._save(state)
        self.remind(REMINDER)
        return "remind"

    def _load(self, day: date) -> dict[str, object]:
        try:
            found = json.loads(self.marker.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            found = {}
        if not isinstance(found, dict) or found.get("day") != day.isoformat():
            return {"day": day.isoformat(), "catchups": 0, "last_check": "", "reminded": False}
        return found

    def _save(self, state: dict[str, object]) -> None:
        self.marker.parent.mkdir(parents=True, exist_ok=True)
        self.marker.write_text(json.dumps(state), encoding="utf-8")
