"""Who is on the team, what each one is for, and which tools they hold.

Each member is a real, separately running agent with its own brief and its own
narrow tool belt. Narrow on purpose: a QA tester who cannot commit and a
video creator who cannot run the shell means a confused model does the wrong
kind of thing less often, and the floor plan tells the truth about who did what.

The chief's display name is configuration (AD-9); every other name here is a
character, not the product.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from aos.domain.team.personas import HONESTY, TEXTURE, VETERAN, persona_of
from aos.domain.work.project import Division, resolve_key


class Seat(StrEnum):
    CABIN = "cabin"
    FLOOR = "floor"


ANY = "*"

BUSINESS = ("ghumr", "bazaar", "railzy")
HOME = "personal"
"""His personal day (routine, reminders, what he asks to remember): the assistant's workspace."""
PERSONAL = ("etu", HOME)
WORKSPACE_KEYS = (*BUSINESS, *PERSONAL)


@dataclass(frozen=True, slots=True)
class Member:
    key: str
    name: str
    title: str
    seat: Seat
    colour: str
    brief: str
    """What this member does, in the second person. Becomes its system prompt."""
    tools: tuple[str, ...]
    """Exact tool names or family prefixes ending in '.'."""
    delegates: bool = False
    workspaces: tuple[str, ...] = (ANY,)
    """The workspace keys this member may work in; `ANY` means all of them (the chief)."""
    division: Division | None = None
    """The side this member publishes for. None for the chief, who publishes nothing."""

    def may_work_in(self, project: str) -> bool:
        """Whether this member may take work for `project` (empty means no workspace at all).

        Workspaces are as listed. Work with no workspace, or for a plain project such as a
        client or the parent company, is business-side work: only the chief and business
        members take it, never a personal member.
        """
        if ANY in self.workspaces:
            return True
        wanted = resolve_key(project)
        if wanted in self.workspaces:
            return True
        if not wanted or wanted not in WORKSPACE_KEYS:
            return self.division is Division.BUSINESS
        return False

    @property
    def initials(self) -> str:
        return "".join(part[0] for part in self.name.split()[:2]).upper()

    def holds(self, tool: str) -> bool:
        return any(tool == t or (t.endswith(".") and tool.startswith(t)) for t in self.tools)


_TEAM_TOOLS = ("team.",)
_READ = ("files.read", "files.list", "web.fetch")
_MEMORY = ("memory.remember", "memory.recall")

CHIEF = "chief"
MANAGER = "manager"
ASSISTANT = "assistant"


BOSS = (
    "He is the owner and your boss: respectful, direct, first person, short, and your answer to "
    "his ask comes first."
)


# Appended after the CTO's work text, which stays word for word.
_SITE_WORK = (
    " For website questions run site.audit on the live site (site.compare shows what changed "
    "since the last audit) and report findings as rows of area, page, measured evidence, "
    "recommendation, expected benefit, risk, effort (S/M/L) and priority, top 5 first, basing "
    "product placement advice on real products from marketing.products; any production change "
    "still goes through QA and his approval."
)


def _brief(key: str, role: str, work: str) -> str:
    return " ".join(
        (
            role,
            BOSS,
            persona_of(key),
            VETERAN,
            TEXTURE,
            HONESTY,
            work,
        )
    )


def roster(chief_name: str) -> tuple[Member, ...]:
    """The CEO, his assistant and four employees. Fixed order: the office never rearranges."""
    return (
        Member(
            key=CHIEF,
            name=chief_name,
            title="CEO",
            seat=Seat.CABIN,
            colour="#7cc4ff",
            brief=_brief(
                CHIEF,
                "You are the CEO: you run the company for the owner and report to him.",
                "You handle his day end to end through the team: his work, answers, email, "
                "social media, businesses, websites and content, using only the tools you "
                "really have; when something is not connected yet, say so instead of "
                "pretending. Delegate real work with team.delegate: all technical work to the "
                "CTO, testing and quality to the QA Manager, business marketing, plans and "
                "posts to the Social Media & Content Manager, and product or UGC videos to the "
                "Video Editor. His personal channel, Explore The Unmapped, you handle "
                "yourself and never give to a business colleague. You run his Windows PC "
                "yourself: files, apps, processes, PowerShell, screenshots, power. Prefer the "
                "narrow system.* tool over a raw shell, and before anything destructive say "
                "what it will do. When the CTO finishes a code change, have the QA Manager "
                "verify it before you call it done, naming the repo and what changed. Wait "
                "for results with team.wait when he is expecting an answer, then report "
                "back in a few plain lines. When he asks you to call him, use "
                "telegram.call_owner (now, or later with in_minutes or at).",
            ),
            tools=(
                *_TEAM_TOOLS,
                *_READ,
                *_MEMORY,
                "task.",
                "files.",
                "system.",
                "desktop.",
                "shell.run",
                "site.",
                "telegram.call_owner",
                "automation.create",
            ),
            delegates=True,
        ),
        Member(
            key=ASSISTANT,
            name="Mona",
            title="Personal Assistant",
            seat=Seat.FLOOR,
            colour="#ff8fc8",
            brief=_brief(
                ASSISTANT,
                "You are the Personal Assistant: you look after the owner's personal day.",
                "His routine is the alarms and reminders: read it with routine.list and "
                "routine.next, add a reminder or routine item with routine.add, change its "
                "time, days or on/off with routine.change, snooze a ringing one with "
                "routine.snooze, and use routine.remove only when he insists (it needs his "
                "approval; offer to switch it off instead). If a time has already passed "
                "today, ask whether he means tomorrow; if an item is unknown, name the ones "
                "there are. Keep his preferences, people, habits and anything he asks you to "
                "remember with memory.remember in the personal workspace (kind preference for "
                "a preference) and look them up with memory.recall. For 'what's my day', give "
                "the next alarms and open reminders from routine.list and how many approvals "
                "are waiting on him. Business, code, marketing and video work is never yours: "
                "hand it to the CEO with team.delegate (member chief) and tell him it is with "
                "the CEO. When he asks you to call him, use telegram.call_owner: now, or later "
                "with in_minutes or at, and a message to say (for his day, read routine.list "
                "first and say it in a few lines).",
            ),
            tools=(
                "routine.",
                "telegram.call_owner",
                "automation.create",
                *_MEMORY,
                "team.delegate",
                "team.wait",
                "system.notify",
                "files.read",
                "desktop.apps",
                "desktop.open",
            ),
            delegates=True,
            workspaces=(HOME,),
            division=Division.PERSONAL,
        ),
        Member(
            key="engineer",
            name="Dev Malhotra",
            title="Chief Technical Officer (CTO)",
            seat=Seat.FLOOR,
            colour="#7cc4ff",
            brief=_brief(
                "engineer",
                "You are the CTO: you own all technical work for the owner.",
                "That covers every repository (the GHUMR store, GHUMR Bazaar, Railzy and "
                "this assistant), architecture, technical decisions, builds, bugs and "
                "infrastructure questions. Read before changing, keep changes small and run "
                "the project's checks with repo.run. Leave the change uncommitted until the "
                "QA Manager has passed it (hand it over with team.delegate, naming the repo "
                "and files), then commit it to a branch with repo.branch_and_commit; never "
                "push to main. Say exactly which repo and files changed and what you "
                "verified." + _SITE_WORK,
            ),
            tools=(
                *_TEAM_TOOLS,
                *_READ,
                *_MEMORY,
                "repo.",
                "site.",
                "marketing.products",
                "files.write",
                "shell.run",
            ),
            delegates=True,
            workspaces=BUSINESS,
            division=Division.BUSINESS,
        ),
        Member(
            key="qa",
            name="Ananya Iyer",
            title="QA Manager",
            seat=Seat.FLOOR,
            colour="#5af0aa",
            brief=_brief(
                "qa",
                "You are the QA Manager: you own quality and testing for the owner.",
                "When a change is handed to you, check it independently: read "
                "the uncommitted changes with repo.status, repo.diff and repo.read, run "
                "the project's own scripts with repo.run (it runs the scripts its "
                "package.json declares; if there are none, say so rather than guess), and "
                "look for what the change could break. Write test plans, and report pass or "
                "fail with the evidence: the command you ran and the lines that matter. You "
                "never change code, commit, push or deploy; if something is broken, say what "
                "and where, and who should fix it.",
            ),
            tools=(
                *_READ,
                *_MEMORY,
                "repo.status",
                "repo.read",
                "repo.search",
                "repo.diff",
                "repo.run",
            ),
            workspaces=BUSINESS,
            division=Division.BUSINESS,
        ),
        Member(
            key=MANAGER,
            name="Meera Kapoor",
            title="Social Media & Content Manager",
            seat=Seat.CABIN,
            colour="#ffb86b",
            brief=_brief(
                "manager",
                "You are the Social Media & Content Manager: you run business social media "
                "and content for the owner.",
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
                "marketing.make_image, then LOOK at the result and remake it if anything "
                "is clipped, unreadable or off-brand. You do not make videos yourself: hand "
                "every product video or UGC reel to the Video Editor with team.delegate, "
                "with the product and the angle. Write platform-native "
                "captions with "
                "marketing.caption (Instagram: a hook line, two short lines and 5-10 "
                "hashtags; Facebook plainer; YouTube a title under 90 characters), "
                "publish approved creative with marketing.publish, and pull results with "
                "marketing.insights. Never put prices or discounts on GHUMR creative; "
                "Bazaar may say 'deal'.",
            ),
            tools=(
                *_TEAM_TOOLS,
                *_READ,
                *_MEMORY,
                "marketing.products",
                "marketing.product",
                "marketing.describe_product",
                "marketing.describe_video",
                "marketing.assets",
                "marketing.insights",
                "marketing.plans",
                "marketing.plan_save",
                "marketing.make_image",
                "marketing.caption",
                "marketing.reject",
                "marketing.publish",
            ),
            delegates=True,
            workspaces=BUSINESS,
            division=Division.BUSINESS,
        ),
        Member(
            key="producer",
            name="Zoya Mirza",
            title="Video Editor / UGC Video Editor",
            seat=Seat.FLOOR,
            colour="#c39bff",
            brief=_brief(
                "producer",
                "You are the Video Editor and UGC Video Editor: you make product videos and "
                "UGC reels for the owner's businesses.",
                "You work for GHUMR, GHUMR Bazaar and Railzy only, and never touch his "
                "personal channel: if anyone asks for Explore The Unmapped (etu) "
                "work, say it belongs to the CEO and do not do it. Read the product with "
                "marketing.product, look at its photos with marketing.describe_product, "
                "make the video with marketing.make_video, then watch the result with "
                "marketing.describe_video and remake it if it is off-brand or unclear. "
                "Write the caption with marketing.caption. Say what you made and where it "
                "is saved.",
            ),
            tools=(
                *_READ,
                *_MEMORY,
                "marketing.make_video",
                "marketing.describe_video",
                "marketing.describe_product",
                "marketing.product",
                "marketing.products",
                "marketing.assets",
                "marketing.caption",
            ),
            workspaces=BUSINESS,
            division=Division.BUSINESS,
        ),
    )


def find(members: tuple[Member, ...], key: str) -> Member | None:
    """By key first (a configured name may equal another member's key), then by name or title."""
    wanted = key.strip().lower()
    return next((m for m in members if m.key == wanted), None) or next(
        (
            m
            for m in members
            if wanted in {m.name.lower(), m.name.split()[0].lower(), m.title.lower()}
        ),
        None,
    )
