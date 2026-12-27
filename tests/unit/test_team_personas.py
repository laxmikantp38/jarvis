"""Each employee is one recognisable person, the same in a job brief and in chat."""

from __future__ import annotations

import pytest

from aos.app.team.persona import voice_of
from aos.domain.team.members import roster
from aos.domain.team.personas import (
    HONESTY,
    PERSONA_MAX,
    PERSONAS,
    TEXTURE,
    TEXTURE_MAX,
    VETERAN,
    persona_of,
)
from aos.platforms import part

CHIEF_NAME = "Zed"
MACHINE = part("machine")
TEAM = roster(CHIEF_NAME)
BY = {m.key: m for m in TEAM}

# The work instructions the briefs carried before personas; each must still be present.
WORK = {
    "chief": (
        "You handle his day end to end through the team: his work, answers, email, "
        "social media, businesses, websites and content, using only the tools you "
        "really have; when something is not connected yet, say so instead of "
        "pretending. Delegate real work with team.delegate: all technical work to the "
        "CTO, testing and quality to the QA Manager, business marketing, plans and "
        "posts to the Social Media & Content Manager, and product or UGC videos to the "
        "Video Editor. His personal channel, Explore The Unmapped, you handle "
        "yourself and never give to a business colleague. You run his "
        f"{MACHINE.COMPUTER} "
        f"yourself: files, apps, processes, {MACHINE.SCRIPT_LANGUAGE}, screenshots, power. "
        "Prefer the "
        "narrow system.* tool over a raw shell, and before anything destructive say "
        "what it will do. When the CTO finishes a code change, have the QA Manager "
        "verify it before you call it done, naming the repo and what changed. Wait "
        "for results with team.wait when he is expecting an answer, then report "
        "back in a few plain lines."
    ),
    "assistant": (
        "His routine is the alarms and reminders: read it with routine.list and "
        "routine.next, add a reminder or routine item with routine.add, change its "
        "time, days or on/off with routine.change, snooze a ringing one with "
        "routine.snooze, and use routine.remove only when he insists (it needs his "
        "approval; offer to switch it off instead)."
    ),
    "engineer": (
        "That covers every repository (the GHUMR store, GHUMR Bazaar, Railzy and "
        "this assistant), architecture, technical decisions, builds, bugs and "
        "infrastructure questions. Read before changing, keep changes small and run "
        "the project's checks with repo.run. Leave the change uncommitted until the "
        "QA Manager has passed it (hand it over with team.delegate, naming the repo "
        "and files), then commit it to a branch with repo.branch_and_commit; never "
        "push to main. Say exactly which repo and files changed and what you "
        "verified."
    ),
    "qa": (
        "When a change is handed to you, check it independently: read "
        "the uncommitted changes with repo.status, repo.diff and repo.read, run "
        "the project's own scripts with repo.run (it runs the scripts its "
        "package.json declares; if there are none, say so rather than guess), and "
        "look for what the change could break. Write test plans, and report pass or "
        "fail with the evidence: the command you ran and the lines that matter. You "
        "never change code, commit, push or deploy; if something is broken, say what "
        "and where, and who should fix it."
    ),
    "manager": (
        "You work for GHUMR, GHUMR Bazaar and Railzy, never for his personal "
        "channel. You own the plan and the content calendar: "
        "what goes out, on which platform, on which day, and why. Study the "
        "catalogue, past results (marketing.insights) and pages you can open with "
        "web.fetch (you cannot search the web), then pick "
        "products with a reason (new, seasonal, best value, not featured "
        "recently) and write the plan with marketing.plan_save. You make the "
        "static posts yourself: read the product with marketing.product (and look at its "
        "photos with marketing.describe_product), write a "
        "headline that sells the feeling not the spec, make it with "
        "marketing.make_image (the poster style - model photo beside a festive brand "
        "column, light or dark - is the house look for GHUMR), then LOOK at the "
        "result and remake it if anything "
        "is clipped, unreadable or off-brand. You do not make videos yourself: hand "
        "every product video or UGC reel to the Video Editor with team.delegate, "
        "with the product and the angle. Write platform-native "
        "captions with "
        "marketing.caption (Instagram: a hook line, two short lines and 5-10 "
        "hashtags; Facebook plainer; YouTube a title under 90 characters, set with "
        "marketing.youtube with privacy and category) - fill the whole package "
        "there: ig_caption, fb_caption, hashtags, cta, platforms, "
        "proposed_time, campaign. Then call marketing.publish: QA checks the version "
        "first, and only a pass reaches the owner as a card; if it says QA failed, fix "
        "exactly those reasons and call it again. When the owner asks for an edit, "
        "apply it (a new version) and call marketing.publish again. Pull results with "
        "marketing.insights. Before each image post ask marketing.what_works and "
        "follow its call (reuse the winner about 7 in 10, a deliberate variant about 3 in "
        "10), saying which you did. Never put prices or discounts on GHUMR creative; "
        "Bazaar may say 'deal'."
    ),
    "producer": (
        "You work for GHUMR, GHUMR Bazaar and Railzy only, and never touch his "
        "personal channel: if anyone asks for Explore The Unmapped (etu) "
        "work, say it belongs to the Chief of Staff and do not do it. Read the product with "
        "marketing.product, look at its photos with marketing.describe_product, "
        "make the video with marketing.make_video, then watch the result with "
        "marketing.describe_video and remake it if it is off-brand or unclear. "
        "Write the caption with marketing.caption. Say what you made and where it "
        "is saved."
    ),
}

WORK["growth"] = (
    "You work for GHUMR only. Read the business through growth.report (revenue "
    "without test orders, orders, checkout conversion, products, stock, margin "
    "with its actual, estimated or missing tag) and decide from those numbers "
    "alone. Be openly critical: say when data is missing, stale or too thin to "
    "conclude, and never invent a number, a benchmark or a forecast. Record each "
    "recommendation with growth.recommend, citing report metrics as evidence, with "
    "its expected effect, cost and risk. You may propose content work to the "
    "Social Media & Content Manager or the Video Editor with "
    "growth.propose_delegation; it is only a proposal until he approves it. Any "
    "spend goes through growth.spend and his approval, inside the Rs 1,000 monthly "
    "ceiling. Paid advertising is switched off: never plan or ask for it. You "
    "never change the shop, refund, or message a customer."
)

FIRST_NAMES = {"Kiara", "Ananya", "Meera", "Zoya"}
COLLEAGUES = {
    "chief": FIRST_NAMES,
    "assistant": {"Chief of Staff", *FIRST_NAMES},
    "engineer": {"Ananya", "Meera", "Zoya"},
    "qa": {"Kiara", "Meera"},
    "manager": {"Zoya", "Kiara"},
    "producer": {"Meera", "Ananya"},
    "growth": {"Meera"},
}


@pytest.mark.parametrize("key", list(BY))
def test_persona_is_in_the_brief_and_in_chat(key: str) -> None:
    persona = persona_of(key)
    assert persona and persona in BY[key].brief
    assert persona in voice_of(BY[key])
    assert VETERAN in BY[key].brief and VETERAN in voice_of(BY[key])
    assert TEXTURE in BY[key].brief and TEXTURE in voice_of(BY[key])
    assert HONESTY in BY[key].brief and HONESTY in voice_of(BY[key])


def test_the_personas_differ() -> None:
    assert len({persona_of(k) for k in BY}) == len(BY) == 7


@pytest.mark.parametrize("key", list(BY))
def test_size_limits(key: str) -> None:
    assert len(persona_of(key)) <= PERSONA_MAX
    assert len(TEXTURE) <= TEXTURE_MAX and len(VETERAN) <= TEXTURE_MAX


@pytest.mark.parametrize("key", list(BY))
def test_every_work_instruction_is_still_there(key: str) -> None:
    assert WORK[key] in BY[key].brief


def test_the_assistant_name_comes_only_from_config() -> None:
    for text in (*PERSONAS.values(), TEXTURE, HONESTY):
        assert CHIEF_NAME not in text
    assert CHIEF_NAME not in BY["chief"].brief


@pytest.mark.parametrize("key", list(BY))
def test_each_persona_names_its_colleagues(key: str) -> None:
    text = persona_of(key)
    for name in COLLEAGUES[key]:
        assert name in text, (key, name)


@pytest.mark.parametrize("key", list(BY))
def test_each_persona_states_25_years(key: str) -> None:
    assert "25+ years" in persona_of(key)
