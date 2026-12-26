"""The morning marketing run, without being asked.

Once a day at the configured time the manager gets the day's brief. Remembered
by date in a small state file, so a restart at 09:31 does not run it twice and
a machine that was off at 09:30 still runs it when it comes back that day.

The run is also when past posts are measured: `learnings` reads the numbers
that are due and returns the brand's "what's working" section for the brief,
so nothing else polls the network.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

from aos.app.marketing.daily_run import TITLE_DAILY, lead_brief

log = logging.getLogger(__name__)

WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


@dataclass(frozen=True)
class Autopilot:
    assign: Callable[[str, str, str, str], object]
    """(member, brief, title, project) -> a job. One job per brand, each in its own workspace."""
    brands: tuple[str, ...]
    at: time
    zone: ZoneInfo
    marker: Path
    posts_per_day: int = 1
    video_days: tuple[str, ...] = ("mon", "wed", "fri")
    enabled: bool = True
    workspace_of: Callable[[str], str] = lambda brand: brand
    """A brand key -> the key of the workspace that owns it (empty when none does)."""
    paused: Callable[[], bool] = lambda: False
    """True during a global pause. The day is not marked, so the run still happens once resumed."""
    learnings: Callable[[str], str] = lambda brand: ""
    """A brand key -> its "what's working" section, after reading the results that are due."""
    lead: str = "manager"
    """Who gets the job: "manager" (one image post, the old way) or "growth" (Kabir leads: plan
    with the team, the owner approves the plan, then the day's reels)."""
    reels_per_day: int = 4
    plan_required: bool = True
    ideas_per_day: int = 3
    plan_max: int = 4
    plan_gap: int = 20
    now: Callable[[], datetime] = lambda: datetime.now(UTC)
    daily_checks: Callable[[], object] = lambda: None
    """Once per run, before the briefs: the social account health check and settling posts
    whose outcome was lost. A failure is logged and never stops the run."""

    def run_if_due(self, now: datetime) -> bool:
        local = now.astimezone(self.zone)
        if self.paused() or not self.enabled or not self.brands or local.time() < self.at:
            return False
        if self._last_run() == local.date():
            return False
        self._mark(local.date())
        self.run(local.date())
        return True

    def run(self, day: date) -> list[object]:
        """One manager job per brand, in the workspace that owns it.

        A brand that fails (no workspace, or the team refuses) is logged and skipped, so one
        bad brand never stops the others.
        """
        log.info("marketing autopilot for %s", day)
        try:
            self.daily_checks()
        except Exception:
            log.exception("autopilot: the daily social checks failed")
        title = f"{TITLE_DAILY}{day:%a %d %b}"
        jobs: list[object] = []
        for brand in self.brands:
            workspace = self.workspace_of(brand)
            if not workspace:
                log.warning("autopilot: brand %s belongs to no workspace; skipped", brand)
                continue
            try:
                learned = self._learned(brand)
                if self.lead == "growth":
                    brief = lead_brief(
                        day,
                        brand,
                        self.zone,
                        reels=self.reels_per_day,
                        posts=self.posts_per_day,
                        plan_required=self.plan_required,
                        learned=learned,
                        now=self.now(),
                        ideas_per_day=self.ideas_per_day,
                        plan_max=self.plan_max,
                        plan_gap=self.plan_gap,
                    )
                else:
                    brief = self.brief(day, brand)
                    if learned:
                        brief = f"{brief}\n\n{learned}"
                jobs.append(self.assign(self.lead_member, brief, title, workspace))
            except Exception:
                log.exception("autopilot: could not start the %s run", brand)
        return jobs

    @property
    def lead_member(self) -> str:
        return "growth" if self.lead == "growth" else "manager"

    def started(self, day: date) -> bool:
        """The morning run has begun today (marked before it runs)."""
        return self._last_run() == day

    def brief(self, day: date, brand: str = "") -> str:
        weekday = WEEKDAYS[day.weekday()]
        video = weekday in self.video_days
        brands = brand or " and ".join(self.brands)
        return (
            f"Daily marketing run for {day:%A %d %B %Y}, brand: {brands}. "
            "Work on this brand only.\n"
            "1. Read the latest plan for each brand (marketing.plans). If none covers the "
            "next 7 days, write one with marketing.plan_save: a reason for every product, a mix "
            "of formats, platform-native, no two posts on the same product in a week.\n"
            "2. For today, per brand: "
            + (
                "first make one UGC video yourself with marketing.make_video, using the product "
                "URL, the angle and the brand voice; then "
                if video
                else ""
            )
            + f"make {self.posts_per_day} image post(s) yourself with marketing.make_image"
            + ", following the 'What's working' call below when there is one: reuse the "
            "winning look about 7 in 10, a deliberate variant about 3 in 10, and say which.\n"
            "3. Check each result: on-brand, legible, the real product. Remake or send back "
            "bad ones once.\n"
            "4. Caption and publish the finished assets yourself (publishing may wait for "
            "the owner's approval - that is expected).\n"
            "5. Reply with a short summary: what was made, for which product, and what is "
            "waiting on him."
        )

    def _learned(self, brand: str) -> str:
        """Never stops the run: results that cannot be read just leave the section out."""
        try:
            return self.learnings(brand).strip()
        except Exception:
            log.exception("autopilot: could not read what is working for %s", brand)
            return ""

    def _last_run(self) -> date | None:
        try:
            return date.fromisoformat(self.marker.read_text(encoding="utf-8").strip())
        except (OSError, ValueError):
            return None

    def _mark(self, day: date) -> None:
        self.marker.parent.mkdir(parents=True, exist_ok=True)
        self.marker.write_text(day.isoformat(), encoding="utf-8")
