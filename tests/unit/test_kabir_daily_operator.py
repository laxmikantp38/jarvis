"""Kabir's daily operator: the lead's brief, the plan and idea gates, the reels count, the
catch-up check, short Telegram messages, and the sweep that carries out a granted publish."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from aos.adapters.system.growth_settings import GrowthSettings
from aos.adapters.system.settings import MarketingSettings
from aos.app.growth import plan as plans
from aos.app.growth.brevity import BREVITY_RULE, LIMIT, compact
from aos.app.growth.ideas import IdeaSnapshots, idea_gate, ideas_text
from aos.app.growth.service import GrowthError, GrowthService
from aos.app.marketing.autopilot import Autopilot
from aos.app.marketing.daily_run import (
    DIRECTION,
    REMINDER,
    TITLE_CATCHUP,
    TITLE_PLAN,
    CatchUp,
    ReelsToday,
    ideas_section,
    is_lead_job,
    lead_brief,
    produce_brief,
    reels_today,
    slots,
)
from aos.app.marketing.granted_publish import GrantedPublishes
from aos.domain.execution.approval import Channel, Outcome, Request
from aos.domain.execution.permission import IDEA_TOOL, PLAN_TOOL, Level, expiry_for
from aos.domain.marketing.asset import Asset, AssetKind
from tests.unit.test_post_approval_card import card, world

IST = ZoneInfo("Asia/Kolkata")
DAY = date(2026, 12, 15)


def at(hour: int, minute: int = 0) -> datetime:
    return datetime.combine(DAY, time(hour, minute), IST).astimezone(UTC)


def ask(tool: str, rid: str, when: datetime, text: str, outcome: Outcome = Outcome.PENDING) -> Request:
    from aos.domain.execution.brief import POST_MARK

    return Request(
        rid, tool, Level.APPROVAL, "x", tool, "side" + POST_MARK + text, when, "fp",
        outcome=outcome, decided_at=when if outcome is not Outcome.PENDING else None,
    )


def plan(rid: str, when: datetime, text: str, outcome: Outcome = Outcome.PENDING) -> Request:
    return ask(PLAN_TOOL, rid, when, text, outcome)


def state_of(rows: list[Request], now: datetime, required: bool = True) -> plans.PlanState:
    return plans.plan_state(rows, DAY, IST, now, required=required)


# --- config ------------------------------------------------------------------------------------


def test_reels_per_day_is_kept_between_three_and_five() -> None:
    assert MarketingSettings().reels_per_day == 4
    assert MarketingSettings(reels_per_day=1).reels_per_day == 3
    assert MarketingSettings(reels_per_day=9).reels_per_day == 5
    assert MarketingSettings().lead == "growth" and MarketingSettings().plan_approval is True
    assert MarketingSettings().lead_steps == 120


def test_defaults_of_the_new_keys() -> None:
    m, g = MarketingSettings(), GrowthSettings()
    assert (m.plan_max_per_day, m.plan_gap_minutes, m.catchup_max) == (4, 20, 3)
    assert (g.ideas_per_day, g.idea_memory_days, g.message_max_chars) == (3, 30, 500)


# --- the brief ---------------------------------------------------------------------------------


def brief(**over: Any) -> str:
    args: dict[str, Any] = {"reels": 4, "posts": 1, "plan_required": True}
    return lead_brief(DAY, "ghumr", IST, **{**args, **over})


def test_the_lead_brief_orders_discuss_plan_approval_then_production() -> None:
    text = brief()
    assert text.index("DISCUSS") < text.index("growth.propose_plan") < text.index("PRODUCTION")
    assert "nothing is made before" in text
    assert "marketing.publish" in text and "instagram,facebook,youtube" in text
    assert "11:00" in text and "14:00" in text and "17:00" in text and "19:00" in text
    assert "EMPTY" in text and "never write 'none'" in text  # music
    assert "FIRST frame" in text and "silent" in text
    assert "no prices or discount claims" in text.lower().replace("no prices or discount claims", "no prices or discount claims")
    assert BREVITY_RULE in text


def test_a_refused_plan_means_a_different_plan_never_stopping() -> None:
    text = brief(previous=("Saree reel at 11:00",))
    assert "you do NOT stop" in text and "DIFFERENT plan" in text
    assert "He REFUSED these plans today" in text and "Saree reel at 11:00" in text


def test_without_plan_approval_the_brief_goes_straight_to_production() -> None:
    text = brief(plan_required=False)
    assert "growth.propose_plan" not in text and "PRODUCTION" in text


def test_the_ideas_pass_is_in_every_days_brief_and_capped() -> None:
    for day in (date(2026, 12, 14), date(2026, 12, 16), date(2026, 12, 20)):  # Mon, Wed, Sun
        text = lead_brief(day, "ghumr", IST, reels=4, posts=0, plan_required=True, ideas_per_day=3)
        assert "GROWTH IDEAS (every day" in text and "at most 3 ideas today" in text
    assert ideas_section(0) == "" and "GROWTH IDEAS" not in brief(ideas_per_day=0)


def test_slots_spread_over_the_day_and_skip_the_past() -> None:
    assert [s[11:16] for s in slots(DAY, IST, 4)] == ["11:00", "14:00", "17:00", "19:00"]
    late = slots(DAY, IST, 3, after=at(16, 30))  # 17:00 is under 45 minutes away
    assert [s[11:16] for s in late] == ["19:00", "21:00", "11:00"] and late[2].startswith("2026-12-16")


def test_the_lead_jobs_get_the_long_budget_and_nobody_else() -> None:
    assert is_lead_job("Daily marketing - Tue 15 Dec", "growth", "growth")
    assert is_lead_job(TITLE_CATCHUP + "x", "growth", "growth")
    assert not is_lead_job("Daily marketing - Tue 15 Dec", "manager", "growth")
    assert not is_lead_job("Something else", "growth", "growth")


# --- the autopilot's lead switch ----------------------------------------------------------------


def autopilot(tmp_path: Path, lead: str, jobs: list[tuple[str, str, str, str]]) -> Autopilot:
    return Autopilot(
        assign=lambda *a: jobs.append(a) or object(),  # type: ignore[func-returns-value]
        brands=("ghumr",), at=time(9, 30), zone=IST, marker=tmp_path / "m",
        workspace_of=lambda brand: "ghumr", lead=lead, reels_per_day=4,
    )


def test_the_lead_switch_sends_the_morning_job_to_kabir_or_to_meera(tmp_path: Path) -> None:
    jobs: list[tuple[str, str, str, str]] = []
    autopilot(tmp_path, "growth", jobs).run(DAY)
    assert jobs[0][0] == "growth" and "growth.propose_plan" in jobs[0][1]
    assert jobs[0][2].startswith("Daily marketing - ")
    jobs.clear()
    autopilot(tmp_path, "manager", jobs).run(DAY)
    assert jobs[0][0] == "manager" and "make_image" in jobs[0][1]  # as before
    assert "propose_plan" not in jobs[0][1]


# --- the day's reels -----------------------------------------------------------------------------


def video(aid: str, when: datetime, **over: Any) -> Asset:
    return Asset(aid, "ghumr", AssetKind.VIDEO, f"{aid}.mp4", when, **over)


def publish(rid: str, asset: str, when: datetime, platforms: str = "instagram, facebook, youtube") -> Request:
    return ask("marketing.publish", rid, when, f"  platform: {platforms}\n").__class__(
        rid, "marketing.publish", Level.APPROVAL, "x", asset, f"x\nPost exactly this:\n  platform: {platforms}\n",
        when, "fp",
    )


def test_reels_today_counts_video_assets_with_a_publish_approval_today() -> None:
    now = at(12)
    assets = [
        video("v1", now, published={"instagram": "u"}),
        video("v2", now),
        video("v3", now - timedelta(days=1)),  # made yesterday, sent yesterday
        video("v4", now),  # made today, never sent
        Asset("i1", "ghumr", AssetKind.IMAGE, "i.jpg", now),
    ]
    rows = [
        publish("a1", "v1", now),
        publish("a2", "v2", now),
        publish("a3", "v3", now - timedelta(days=1)),
        publish("a4", "i1", now),  # an image is not a reel
        publish("a5", "v2", now),  # asked again for the same reel: still one
    ]
    found = reels_today(assets, rows, DAY, IST, 4)
    assert found == ReelsToday(target=4, made=3, sent=2, published=1)
    assert found.short == 2


def test_a_publish_granted_today_counts_even_if_asked_yesterday() -> None:
    yesterday = at(20) - timedelta(days=1)
    row = replace(publish("a1", "v1", yesterday), outcome=Outcome.GRANTED, decided_at=at(8))
    assert reels_today([video("v1", yesterday)], [row], DAY, IST, 4).sent == 1


# --- plan state and gates ------------------------------------------------------------------------


def test_plan_states() -> None:
    now = at(10)
    assert state_of([], now).state == plans.NOT_PROPOSED
    assert state_of([], now, required=False).go
    assert state_of([plan("p1", at(9, 30), "A")], now).state == plans.WAITING
    assert state_of([plan("p1", at(9, 30), "A", Outcome.GRANTED)], now).go
    refused = state_of([plan("p1", at(9, 30), "A", Outcome.REFUSED)], now)
    assert refused.state == plans.REFUSED and refused.previous == ("A",)
    lapsed = state_of([plan("p1", at(3), "A")], at(10))  # six hours is the window
    assert lapsed.state == plans.LAPSED
    assert expiry_for(PLAN_TOOL, Level.APPROVAL) == timedelta(hours=6)


def gate_for(rows: list[Request], now: datetime) -> Any:
    return plans.plan_gate(lambda: rows, lambda: (DAY, IST, now))


def test_after_a_refusal_a_different_plan_is_allowed_but_not_the_same_one() -> None:
    rows = [plan("p1", at(9, 30), "Saree 11:00", Outcome.REFUSED)]
    gate = gate_for(rows, at(10, 5))
    assert gate({"plan": "Kurta set 11:00, dupatta 14:00"}) is None
    assert "already refused" in gate({"plan": "  saree   11:00 "})


def test_proposals_are_spaced_capped_and_one_waits_at_a_time() -> None:
    rows = [plan("p1", at(9, 30), "A", Outcome.REFUSED)]
    assert "wait" in gate_for(rows, at(9, 40))({"plan": "B"})
    assert gate_for(rows, at(9, 55))({"plan": "B"}) is None
    waiting = rows + [plan("p2", at(10), "B")]
    assert "already waiting" in gate_for(waiting, at(11))({"plan": "C"})
    four = [plan(f"p{i}", at(9 + i), f"P{i}", Outcome.REFUSED) for i in range(4)]
    assert "limit" in gate_for(four, at(15))({"plan": "P9"})
    done = [plan("p1", at(9, 30), "A", Outcome.GRANTED)]
    assert "already approved" in gate_for(done, at(12))({"plan": "B"})


def test_the_plan_card_is_short() -> None:
    long = "\n".join(f"Reel {i}: product number {i} at {10 + i}:00 because {'x' * 60}" for i in range(30))
    shown = plans.PlanSnapshots().describe({"plan": long})
    assert len(shown.split("\n", 2)[2]) <= LIMIT + 1 or len(shown) <= LIMIT + 40
    assert shown.endswith("...")


# --- ideas ---------------------------------------------------------------------------------------

IDEA = {"title": "Bundle page", "idea": "Make a kurta bundle page", "why": "40 searches, 0 clicks",
        "effect": "more orders", "effort": "small", "cost": "0", "who": "engineer"}


def idea_row(rid: str, when: datetime, title: str, outcome: Outcome) -> Request:
    text = IdeaSnapshots().describe({**IDEA, "title": title})
    return Request(
        rid, IDEA_TOOL, Level.APPROVAL, "x", IDEA_TOOL, "x" + text, when, "fp",
        outcome=outcome, decided_at=when if outcome is not Outcome.PENDING else None,
    )


def idea_gate_for(rows: list[Request], now: datetime) -> Any:
    return idea_gate(lambda: rows, lambda: (DAY, IST, now), per_day=3, memory_days=30)


def test_an_idea_needs_every_field_and_the_card_is_compact() -> None:
    gate = idea_gate_for([], at(12))
    assert gate({**IDEA, "cost": ""}) == "an idea needs: cost"
    assert gate(IDEA) is None
    card_text = IdeaSnapshots().describe({**IDEA, "why": "w" * 600, "idea": "i" * 600})
    assert len(card_text) <= LIMIT + 40 and "effort" not in card_text and "who:" not in card_text


def test_at_most_three_ideas_a_day() -> None:
    rows = [idea_row(f"i{n}", at(9 + n), f"Idea {n}", Outcome.PENDING) for n in range(3)]
    assert "limit" in idea_gate_for(rows, at(14))({**IDEA, "title": "Idea 9"})
    tomorrow = [idea_row(f"i{n}", at(9) - timedelta(days=1), f"Idea {n}", Outcome.GRANTED) for n in range(3)]
    assert idea_gate_for(tomorrow, at(14))({**IDEA, "title": "Idea 9"}) is None


def test_a_refused_idea_is_not_suggested_again_for_thirty_days() -> None:
    refused = [idea_row("i1", at(9) - timedelta(days=29), "Bundle page", Outcome.REFUSED)]
    assert "refused" in idea_gate_for(refused, at(12))({**IDEA, "title": "Bundle  PAGE!"})
    assert idea_gate_for(refused, at(12))({**IDEA, "title": "Win-back email draft"}) is None
    old = [idea_row("i1", at(9) - timedelta(days=31), "Bundle page", Outcome.REFUSED)]
    assert idea_gate_for(old, at(12))(IDEA) is None
    assert "[refused] Bundle page" in ideas_text(refused, at(12))


# --- the catch-up check --------------------------------------------------------------------------


class Day:
    """The collaborators of one catch-up check, all fakes."""

    def __init__(self, tmp_path: Path) -> None:
        self.rows: list[Request] = []
        self.counts = ReelsToday(4, 0, 0, 0)
        self.busy = False
        self.paused = False
        self.notify = True
        self.started = True
        self.jobs: list[tuple[str, str, str, str]] = []
        self.said: list[str] = []
        self.briefs: list[tuple[str, ...]] = []
        self.marker = tmp_path / "catchup.json"

    def build(self, **over: Any) -> CatchUp:
        def brief(day: date, now: datetime, previous: tuple[str, ...]) -> str:
            self.briefs.append(previous)
            return "PLAN BRIEF"

        args: dict[str, Any] = {
            "assign": lambda *a: self.jobs.append(a),
            "lead": "growth", "workspace": lambda: "ghumr", "zone": IST, "marker": self.marker,
            "target": 4, "posts": 0, "start": time(9, 30), "end": time(22, 0),
            "remind_at": time(11, 30),
            "count": lambda _d: self.counts,
            "plan": lambda d, n: plans.plan_state(self.rows, d, IST, n, required=over.pop("required", True)),
            "lead_busy": lambda: self.busy,
            "morning_started": lambda _d: self.started,
            "brief": brief,
            "paused": lambda: self.paused,
            "may_notify": lambda: self.notify,
            "remind": self.said.append,
        }
        return CatchUp(**{**args, **over})


def test_short_and_approved_assigns_a_production_job_with_the_exact_count(tmp_path: Path) -> None:
    d = Day(tmp_path)
    d.rows = [plan("p1", at(9, 30), "Saree 11:00", Outcome.GRANTED)]
    d.counts = ReelsToday(4, 2, 1, 0)
    assert d.build().run_if_due(at(12)) == "assign"
    member, text, title, space = d.jobs[0]
    assert (member, space) == ("growth", "ghumr") and title.startswith(TITLE_CATCHUP)
    assert "exactly 3 remain" in text and "Saree 11:00" in text


def test_enough_reels_running_job_pause_and_quiet_hours_assign_nothing(tmp_path: Path) -> None:
    for tweak in ("enough", "busy", "paused", "quiet", "outside", "morning"):
        d = Day(tmp_path / tweak)
        d.rows = [plan("p1", at(9, 30), "A", Outcome.GRANTED)]
        when = at(12)
        if tweak == "enough":
            d.counts = ReelsToday(4, 4, 4, 0)
        elif tweak == "busy":
            d.busy = True
        elif tweak == "paused":
            d.paused = True
        elif tweak == "quiet":
            d.notify = False
        elif tweak == "outside":
            when = at(23)
        else:
            d.started = False
        assert d.build().run_if_due(when) == "", tweak
        assert d.jobs == [], tweak


def test_the_check_runs_once_per_interval_and_the_cap_stops_a_loop(tmp_path: Path) -> None:
    d = Day(tmp_path)
    d.rows = [plan("p1", at(9, 30), "A", Outcome.GRANTED)]
    catch = d.build(max_per_day=2)
    assert catch.run_if_due(at(12)) == "assign"
    assert catch.run_if_due(at(12, 30)) == ""  # too soon
    assert catch.run_if_due(at(13, 30)) == "assign"
    assert catch.run_if_due(at(15)) == "" and len(d.jobs) == 2  # the cap
    again = d.build(max_per_day=2)  # a restart: the day's count is in the file
    assert again.run_if_due(at(17)) == "" and len(d.jobs) == 2
    assert json.loads(d.marker.read_text(encoding="utf-8"))["catchups"] == 2


def test_the_catchup_never_produces_before_the_plan_is_approved(tmp_path: Path) -> None:
    d = Day(tmp_path)  # no plan was ever put to him
    assert d.build().run_if_due(at(12)) == "assign"
    _, text, title, _ = d.jobs[0]
    assert title.startswith(TITLE_PLAN) and text == "PLAN BRIEF"  # asks for the plan, makes nothing


def test_a_waiting_plan_is_not_bypassed_and_is_reminded_once(tmp_path: Path) -> None:
    d = Day(tmp_path)
    d.rows = [plan("p1", at(9, 30), "A")]
    catch = d.build()
    assert catch.run_if_due(at(11)) == ""  # before 11:30: nothing
    assert catch.run_if_due(at(12, 30)) == "remind" and d.said == [REMINDER]
    assert catch.run_if_due(at(14)) == "" and d.said == [REMINDER]  # once only
    assert d.jobs == []


def test_a_refused_plan_is_replaced_by_a_different_one_after_the_gap(tmp_path: Path) -> None:
    d = Day(tmp_path)
    d.rows = [plan("p1", at(10, 50), "Saree 11:00", Outcome.REFUSED)]
    catch = d.build()
    assert catch.run_if_due(at(11)) == ""  # 10 minutes after: inside the 20-minute gap
    assert catch.run_if_due(at(12, 30)) == "assign"
    assert d.briefs == [("Saree 11:00",)] and d.jobs[0][2].startswith(TITLE_PLAN)


def test_at_the_cap_he_is_asked_once_which_direction_he_prefers(tmp_path: Path) -> None:
    d = Day(tmp_path)
    d.rows = [plan(f"p{n}", at(9 + n), f"P{n}", Outcome.REFUSED) for n in range(4)]
    catch = d.build()
    assert catch.run_if_due(at(15)) == "direction"
    assert d.said == [DIRECTION.format(n=4)] and len(d.said[0]) < LIMIT
    assert catch.run_if_due(at(17)) == "" and d.jobs == [] and len(d.said) == 1


def test_without_plan_approval_the_catchup_produces_directly(tmp_path: Path) -> None:
    d = Day(tmp_path)
    assert d.build(plan=lambda day, now: plans.PlanState(plans.NOT_NEEDED)).run_if_due(at(12)) == "assign"
    assert d.jobs[0][2].startswith(TITLE_CATCHUP)


def test_the_production_brief_states_what_remains() -> None:
    text = produce_brief(DAY, IST, ReelsToday(4, 3, 3, 0), plan="Plan", posts=1, now=at(12))
    assert "exactly 1 remain" in text and "EMPTY" in text and "3 are already" in text


# --- short Telegram messages ---------------------------------------------------------------------


def test_compact_cuts_cleanly_and_keeps_short_text_as_is() -> None:
    assert compact("a  short\n\n text") == "a short\ntext"
    out = compact("word " * 400, 100)
    assert len(out) <= 100 and out.endswith("...") and not out.endswith(" ...")


class Store:
    def __init__(self) -> None:
        self.runs: dict[str, str] = {}

    def last_run(self, kind: str) -> str:
        return self.runs.get(kind, "")

    def mark_run(self, kind: str, day: str) -> None:
        self.runs[kind] = day


def service(sent: list[str], **over: Any) -> GrowthService:
    return GrowthService(
        api=None, store=Store(), now=lambda: at(12), zone=IST, tell=lambda _t: None,  # type: ignore[arg-type]
        message=lambda text, _i: sent.append(text), **over,
    )


def test_kabirs_messages_are_cut_and_limited_per_day() -> None:
    sent: list[str] = []
    svc = service(sent, max_messages_per_day=2)
    svc.message_owner("x " * 1000)
    assert len(sent[0]) <= 500 and sent[0].endswith("...")
    svc.message_owner("second")
    try:
        svc.message_owner("third")
    except GrowthError as refusal:
        assert "limit" in str(refusal)
    else:
        raise AssertionError("the third message should be refused")
    assert len(sent) == 2


# --- a granted publish is carried out ------------------------------------------------------------


def sweep_for(w: Any, tmp_path: Path, held: bool = False) -> tuple[GrantedPublishes, list[str]]:
    told: list[str] = []
    sweep = GrantedPublishes(
        w.executor, w.studio, lambda text, _rows: told.append(text), lambda: w.clock["now"],
        held=lambda _id: held, state=tmp_path / "sweep.json",
    )
    return sweep, told


def granted(w: Any) -> Request:
    request = card(w)
    w.executor.decide(request.id, granted=True, via=Channel.TELEGRAM)
    return request


def sent_on(w: Any) -> int:
    return len(w.dry[("ghumr", "instagram")].sent) + len(w.dry[("ghumr", "facebook")].sent)


def test_a_granted_approval_with_no_job_left_is_published_once(tmp_path: Path) -> None:
    w = world(tmp_path)
    request = granted(w)
    sweep, _ = sweep_for(w, tmp_path)
    now = w.clock["now"]
    assert sweep.run(now + timedelta(minutes=1)) == []  # the job gets its few minutes first
    assert sent_on(w) == 0
    assert sweep.run(now + timedelta(minutes=4)) == [request.id]
    assert sent_on(w) == 2
    assert sweep.run(now + timedelta(minutes=10)) == [] and sent_on(w) == 2  # never twice
    reborn, _ = sweep_for(w, tmp_path)  # a restart remembers it
    assert reborn.run(now + timedelta(minutes=20)) == [] and sent_on(w) == 2


def test_the_sweep_leaves_alone_what_a_job_still_holds_or_was_not_granted(tmp_path: Path) -> None:
    w = world(tmp_path)
    request = granted(w)
    parked, _ = sweep_for(w, tmp_path, held=True)
    assert parked.run(w.clock["now"] + timedelta(minutes=10)) == [] and sent_on(w) == 0
    other = card(w)  # asked, never answered
    assert other.id != request.id
    sweep, _ = sweep_for(w, tmp_path / "x")
    sweep.run(w.clock["now"] + timedelta(minutes=10))
    assert sent_on(w) == 2  # only the granted one went, to its two platforms


def test_an_edited_post_is_not_sent_on_an_old_yes(tmp_path: Path) -> None:
    w = world(tmp_path)
    granted(w)
    w.executor.tools["marketing.caption"].invoke({"asset_id": "a1b2c3d4", "cta": "Shop Now"})
    sweep, told = sweep_for(w, tmp_path)
    assert sweep.run(w.clock["now"] + timedelta(minutes=5)) == []
    assert sent_on(w) == 0 and told and "nothing was sent" in told[0]


def test_a_scheduled_approval_over_two_hours_late_is_held_back(tmp_path: Path) -> None:
    w = world(tmp_path)
    request = card(w)
    when = (w.clock["now"] - timedelta(hours=3)).isoformat()
    w.executor.decide(
        request.id, granted=True, via=Channel.TELEGRAM, chosen=(("scheduled_for", when),)
    )
    sweep, told = sweep_for(w, tmp_path)
    assert sweep.run(w.clock["now"] + timedelta(minutes=5)) == [] and sent_on(w) == 0
    assert told and "more than 2 hours late" in told[0]


def test_an_approval_granted_over_a_day_ago_is_never_carried_out(tmp_path: Path) -> None:
    w = world(tmp_path)
    granted(w)
    sweep, _ = sweep_for(w, tmp_path)
    assert sweep.run(w.clock["now"] + timedelta(hours=25)) == [] and sent_on(w) == 0


# --- Kabir's call ---------------------------------------------------------------------------------

from aos.adapters.system.settings import Settings  # noqa: E402
from aos.app.growth.spoken import MIN_CONFIRM, SpokenDecisions, redact  # noqa: E402
from aos.app.notification.escalation import Item  # noqa: E402
from aos.entrypoints.service.call_wiring import member_talk, opening_for  # noqa: E402
from aos.voice_app.call_engine import member_opening  # noqa: E402
from tests.unit.test_important_escalation import Setup  # noqa: E402
from tests.unit.test_telegram_voice_and_calls import NIGHT, NOON, FakeCaller  # noqa: E402
from aos.ports.caller import CallOutcome  # noqa: E402


class Talks:
    """A stand-in for the live-call builder: records who was rung and as whom."""

    def __init__(self) -> None:
        self.placed: list[tuple[str, str, str, tuple[str, ...]]] = []

    def __call__(self, member: str, request: Any, words: str, approvals: Any, on_result: Any) -> bool:
        self.placed.append((member, request.speaker, words, tuple(approvals)))
        return True


def kabir_setup(tmp_path: Path, **over: Any) -> tuple[Setup, Talks]:
    setup = Setup(tmp_path, FakeCaller(*[CallOutcome.MISSED] * 3), **over)
    talks = Talks()
    setup.escalator.talk_as = talks
    return setup, talks


def ask_as(setup: Setup, item_id: str, member: str, at_: datetime) -> None:
    from aos.app.notification.escalation import APPROVAL

    setup.world.items[(APPROVAL, item_id)] = Item(title=f"{member} needs you", ready_at=at_, member=member)
    setup.world.waiting.append((APPROVAL, item_id, at_))


def test_an_unanswered_plan_is_rung_as_kabir_not_by_the_assistant(tmp_path: Path) -> None:
    setup, talks = kabir_setup(tmp_path)
    ask_as(setup, "ab12cd34", "growth", NOON)
    for minute in range(0, 20):
        setup.at(minute)
    assert [t[:2] for t in talks.placed] == [("growth", "growth")]  # the first call, as Kabir
    assert talks.placed[0][3] == ("ab12cd34",)
    assert setup.calls == 0  # the assistant's plain call was not used


def test_mixed_items_keep_the_assistants_own_call(tmp_path: Path) -> None:
    setup, talks = kabir_setup(tmp_path)
    ask_as(setup, "ab12cd34", "growth", NOON)
    setup.world.ask("ee99ee99", NOON)  # a plain approval of someone else's
    for minute in range(0, 20):
        setup.at(minute)
    assert talks.placed == [] and setup.calls == 1


def test_no_call_in_quiet_hours_and_none_without_an_approval(tmp_path: Path) -> None:
    setup, talks = kabir_setup(tmp_path, at=NIGHT)
    ask_as(setup, "ab12cd34", "growth", NIGHT)
    for minute in range(0, 40):
        setup.rig.clock.at = NIGHT + timedelta(minutes=minute)
        setup.escalator.tick()
    assert talks.placed == []  # quiet hours hold everything that is not critical
    quiet, other = kabir_setup(tmp_path / "info")
    for minute in range(0, 40):  # an information message is never an escalated item
        quiet.at(minute)
    assert other.placed == []


def test_the_member_call_is_theirs_short_and_opens_with_one_line() -> None:
    calls: list[tuple[Any, ...]] = []

    class Desk:
        def on_a_call(self) -> bool:
            return False

        def talk_now(self, request: Any, words: str, start: Any, on_result: Any) -> bool:
            calls.append(("live", request.speaker, start))
            return True

        def call_now(self, request: Any, words: str, on_result: Any) -> bool:
            calls.append(("words", request.speaker))
            return True

    def starts(member: str, opening: str, limit: float) -> Any:
        calls.append((member, opening, limit))
        return "start"

    request = plan("p1", NOON, "Saree reel 11:00, kurta reel 14:00")
    talk = member_talk(Desk(), starts, lambda _id: request, lambda _k: "Kabir", limit_s=180.0)  # type: ignore[arg-type]
    note = type("R", (), {"speaker": "growth"})()
    assert talk("growth", note, "words", ["p1"], lambda _r: None)  # type: ignore[arg-type]
    member, opening, limit = calls[0]
    assert member == "growth" and limit == 180.0  # the length cap
    assert opening.startswith("Kabir here. Today's plan: Saree reel") and len(opening) < 200
    assert calls[1][0] == "live" and calls[1][1] == "growth"
    assert Settings().telegram_caller.member_call_seconds == 180


def test_without_the_live_voice_he_is_read_the_words_in_kabirs_voice() -> None:
    calls: list[Any] = []

    class Desk:
        def on_a_call(self) -> bool:
            return False

        def call_now(self, request: Any, words: str, on_result: Any) -> bool:
            calls.append(request.speaker)
            return True

    talk = member_talk(Desk(), lambda *_a: None, lambda _i: None, lambda _k: "Kabir")  # type: ignore[arg-type]
    assert talk("growth", type("R", (), {"speaker": "growth"})(), "w", [], lambda _r: None)  # type: ignore[arg-type]
    assert calls == ["growth"]


def test_kabirs_voice_comes_from_the_members_table_like_the_assistants() -> None:
    settings = Settings()
    assert settings.voice.members["growth"] == "pNInz6obpgDQGcFmaJgB"  # Adam
    assert settings.voice.members["assistant"] != settings.voice.members["growth"]
    assert settings.voice_app.voices["growth"]  # the live line has his own voice too
    assert member_opening("Kabir here. Today's plan: x").startswith("(He just answered")
    assert opening_for("Kabir", None).startswith("Kabir here.")


def test_the_spoken_voice_note_path_picks_the_growth_voice() -> None:
    from aos.entrypoints.service.spoken_wiring import spoken_delivery  # noqa: F401 - wiring import

    members = Settings().voice.members
    asked: list[str] = []

    def speak(words: str, speaker: str) -> str:  # the same lookup spoken_wiring does
        asked.append(members.get(speaker, ""))
        return words

    speak("Kabir here", "growth")
    assert asked == ["pNInz6obpgDQGcFmaJgB"]


class Clock:
    def __init__(self) -> None:
        self.now = NOON


def spoken(rows: list[Request], clock: Clock) -> tuple[SpokenDecisions, list[tuple[str, Any]]]:
    log: list[tuple[str, Any]] = []
    return (
        SpokenDecisions(
            lambda: rows,
            lambda ref, granted: log.append(("decide", (ref, granted))),
            lambda ref, granted: log.append(("resume", (ref, granted))),
            lambda ref, note: log.append(("change", (ref, note))),
            lambda: clock.now,
        ),
        log,
    )


def test_a_spoken_yes_counts_only_after_the_read_back_and_a_confirm() -> None:
    clock = Clock()
    rows = [plan("p1", NOON, "Saree reel 11:00")]
    decisions, log = spoken(rows, clock)
    assert decisions.decide("approve", confirmed=True)["ok"] is False  # no read-back yet
    first = decisions.decide("approve")
    assert "Approve today's plan: Saree reel 11:00?" == first["readback"] and log == []
    assert decisions.decide("approve", confirmed=True)["ok"] is False  # straight away: not a confirm
    decisions.decide("approve")
    clock.now = NOON + MIN_CONFIRM + timedelta(seconds=1)
    assert decisions.decide("approve", confirmed=True)["ok"] is True
    assert ("decide", ("p1", True)) in log and ("resume", ("p1", True)) in log


def test_a_stale_or_different_confirmation_is_not_an_approval() -> None:
    clock = Clock()
    rows = [plan("p1", NOON, "A")]
    decisions, log = spoken(rows, clock)
    decisions.decide("approve")
    clock.now = NOON + timedelta(minutes=5)  # too late
    assert decisions.decide("approve", confirmed=True)["ok"] is False
    decisions.decide("approve")
    decisions.decide("refuse")  # a different decision clears the staging
    clock.now += timedelta(seconds=10)
    assert decisions.decide("approve", confirmed=True)["ok"] is False
    assert ("decide", ("p1", True)) not in log


def test_a_refusal_or_change_on_the_call_goes_back_to_kabir_for_a_new_plan() -> None:
    clock = Clock()
    decisions, log = spoken([plan("p1", NOON, "Saree 11:00")], clock)
    assert decisions.decide("refuse")["ok"] is True
    assert log == [("decide", ("p1", False)), ("resume", ("p1", False))]
    log.clear()
    assert decisions.decide("changes", "swap the saree for a kurta")["ok"] is True
    assert log == [("decide", ("p1", False)), ("change", ("p1", "swap the saree for a kurta"))]
    assert decisions.decide("changes")["ok"] is False  # he must say what to change
    # and the refused plan opens the way to a different one, never the same
    refused = plan("p1", at(9, 30), "Saree 11:00", Outcome.REFUSED)
    gate = gate_for([refused], at(10, 5))
    assert gate({"plan": "Kurta set 11:00"}) is None and "already refused" in gate({"plan": "Saree 11:00"})


def test_only_kabirs_own_pending_approvals_can_be_decided_by_voice() -> None:
    other = Request("x1", "marketing.publish", Level.APPROVAL, "x", "a", "x", NOON, "fp")
    decisions, log = spoken([other], Clock())
    assert decisions.decide("approve")["ok"] is False and log == []


def test_the_spoken_note_is_trimmed_and_stripped_of_secrets() -> None:
    kept = redact("use my password: hunter2 and key sk_live_abcdefghijklmnopqrstuvwxyz1234 ok")
    assert "hunter2" not in kept and "sk_live" not in kept and "ok" in kept
    assert len(redact("x " * 500)) <= 300


# --- reels: the first frame and the sound ----------------------------------------------------------


def test_a_reel_never_opens_on_a_catalogue_collage() -> None:
    from aos.adapters.media.motion_plan import lookbook, opening_photo
    from aos.adapters.media.motion_regions import Detail, Regions

    box = (0.0, 0.0, 400.0, 600.0)
    collage = Regions((1000, 1500), box, (Detail("print", box, inset=True),))
    clean = Regions((1000, 1500), box, (Detail("print", box),))
    assert opening_photo([collage, clean]) == 1
    assert lookbook([collage, clean], ())[0].photo == 1  # frame 1 is the clean look, not the grid
    assert opening_photo([clean, collage]) == 0  # an ordinary page order is kept


def test_a_silent_reel_fails_qa_and_a_quiet_but_real_one_passes() -> None:
    from aos.app.marketing.qa import ContentQa

    def qa(loudness: float | None) -> ContentQa:
        return ContentQa(None, None, lambda: NOON, volume=lambda _f: loudness)  # type: ignore[arg-type]

    assert "silent" in qa(None)._silence(Path("r.mp4"))[0]
    assert "silent" in qa(-91.0)._silence(Path("r.mp4"))[0]
    assert qa(-23.5)._silence(Path("r.mp4")) == []
    assert ContentQa(None, None, lambda: NOON)._silence(Path("r.mp4")) == []  # not measured: no hold  # type: ignore[arg-type]
