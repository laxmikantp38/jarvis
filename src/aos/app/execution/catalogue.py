"""Everything the team can be asked to do, and the level each one ships at.

Written out rather than discovered, because "what can this thing do" should be
answerable by reading one file. Anything not here cannot be invoked at all.

Two switches in configuration move levels, and both only ever move a specific
family: `trusted_shell` lets the machine-control tools run without a tap, and
`auto_publish` lets marketing posts go out without one. Nothing else is
relaxed by configuration; the destructive tier stays local-UI only.
"""

from __future__ import annotations

from aos.app.execution.approval_context import may_carry_data
from aos.app.execution.automation_specs import SPECS as AUTOMATION
from aos.app.execution.routine_specs import ROUTINE
from aos.app.execution.screen_specs import OPEN_THING, SCREEN
from aos.app.growth.chiku_tools import SPECS as GROWTH_CHIKU
from aos.app.growth.learning_tools import SPECS as LEARNING
from aos.app.growth.tools import SPECS as GROWTH
from aos.app.marketing.package_specs import SPECS as PACKAGE
from aos.app.marketing.qa import SPECS as CONTENT_QA
from aos.app.marketing.what_works import SPECS as WHAT_WORKS
from aos.app.marketing.youtube_post import SPECS as YOUTUBE
from aos.app.notification.call_owner_tool import SPECS as CALL_OWNER
from aos.app.notification.important_tool import SPECS as ESCALATION
from aos.app.notification.send_file_tool import SPECS as SEND_FILE
from aos.domain.execution.permission import Level
from aos.domain.execution.registry import Registry, ToolSpec
from aos.platforms import part

L0, L1, L2, L3 = Level.OBSERVE, Level.SAFE, Level.APPROVAL, Level.HIGH_RISK
_MACHINE = part("machine")
_MINE = {"reads_untrusted_content": False}


def _spec(
    name: str, capability: str, effects: str, level: Level, *inputs: str, **extra: object
) -> ToolSpec:
    return ToolSpec(name, capability, effects, level, inputs=inputs, **extra)  # type: ignore[arg-type]


_FILES = (
    _spec(
        "files.read", "read a file inside an allowed folder", "none", L0, "path", idempotent=True
    ),
    _spec(
        "files.list",
        "list what is inside an allowed folder",
        "none",
        L0,
        "path",
        idempotent=True,
        **_MINE,
    ),
    _spec(
        "files.write",
        "write a text file inside an allowed folder",
        "creates or overwrites a local file",
        L1,
        "path",
        "content",
    ),
    _spec("files.delete", "delete a file", "the file is gone unless a backup holds it", L3, "path"),
    _spec(
        "web.fetch",
        "read a public web page as text",
        "none; the text is untrusted",
        L0,
        "url",
        raises=may_carry_data,
        idempotent=True,
    ),
)

_SITES = (
    _spec(
        "site.audit",
        "audit a live store site: SEO tags, speed, mobile, images, links (read-only crawl)",
        "none on the site (GET/HEAD, 1 req/s, robots.txt honoured); saves the audit locally",
        L0,
        "url",
        optional=("pages",),
        idempotent=True,
        guidance=(
            "url is the site, e.g. https://ghumr.in. pages: how many pages to measure "
            "(default 10, max 20). Takes about a minute. Returns a summary, a per-page table "
            "and findings with measured evidence; '?' means not measured."
        ),
    ),
    _spec(
        "site.compare",
        "compare the latest two site audits of a workspace: what got better or worse",
        "none",
        L0,
        "workspace",
        idempotent=True,
        **_MINE,
    ),
)

_REPOS = (
    _spec(
        "repo.status",
        "branch, changes and recent commits of a repository",
        "none",
        L0,
        "repo",
        idempotent=True,
    ),
    _spec(
        "repo.read",
        "read a file or folder in a repository",
        "none",
        L0,
        "repo",
        "path",
        idempotent=True,
    ),
    _spec(
        "repo.search", "search a repository's code", "none", L0, "repo", "pattern", idempotent=True
    ),
    _spec(
        "repo.diff", "show uncommitted changes in a repository", "none", L0, "repo", idempotent=True
    ),
    _spec(
        "repo.run",
        "run an npm script from the repository's package.json",
        "runs project code locally; may write build output",
        L1,
        "repo",
        "script",
    ),
    _spec(
        "repo.branch_and_commit",
        "commit work to a branch (never main)",
        "writes history to a local branch; does not push",
        L1,
        "repo",
        "branch",
        "message",
    ),
    _spec(
        "repo.push",
        "push a branch to GitHub",
        "publishes commits; CI will run",
        L2,
        "repo",
        "branch",
    ),
    _spec(
        "repo.pull_request",
        "open a pull request",
        "notifies reviewers and starts CI",
        L2,
        "repo",
        "branch",
        "title",
        optional=("body",),
    ),
    _spec(
        "repo.issue",
        "open an issue",
        "visible to anyone who can see the repository",
        L2,
        "repo",
        "title",
        "body",
    ),
    _spec(
        "deploy.production",
        "deploy to production",
        "changes what live users run",
        L3,
        "service",
        "ref",
    ),
)


def _machine(trusted: bool) -> tuple[ToolSpec, ...]:
    risky = L1 if trusted else L2
    return (
        _spec(
            "system.info",
            "CPU, memory, disks, battery, uptime and top processes",
            "none",
            L0,
            idempotent=True,
            **_MINE,
        ),
        _spec(
            "system.processes",
            "list running processes",
            "none",
            L0,
            optional=("filter",),
            idempotent=True,
            **_MINE,
        ),
        _spec(
            "system.screenshot",
            "take a screenshot of the PC's screens",
            "saves an image locally; he will be sent it",
            L1,
            idempotent=True,
            **_MINE,
        ),
        _spec(
            "system.clipboard",
            "read the clipboard, or set it when text is given",
            "may replace what is on the clipboard",
            L1,
            optional=("text",),
            idempotent=True,
        ),
        _spec(
            "system.notify",
            "pop a notification on the PC's screen",
            "a balloon appears",
            L1,
            "text",
            optional=("title",),
            idempotent=True,
            **_MINE,
        ),
        OPEN_THING,
        _spec(
            "system.powershell",
            f"run a {_MACHINE.SCRIPT_LANGUAGE} script on the {_MACHINE.COMPUTER}",
            "anything a script can do, including deleting data",
            risky,
            "script",
        ),
        _spec(
            "shell.run",
            "run a command-line command on the PC",
            "anything a command can do, including deleting data",
            risky,
            "command",
        ),
        _spec(
            "system.kill",
            "end a running process by pid or name",
            "unsaved work in it is lost",
            risky,
            "target",
            **_MINE,
        ),
        _spec(
            "system.power",
            "lock, sleep, restart or shut down the PC (cancel stops it)",
            "the PC stops what it is doing",
            risky,
            "action",
            **_MINE,
            guidance="action is one of lock, sleep, restart, shutdown, cancel.",
        ),
    )


def _marketing(auto_publish: bool) -> tuple[ToolSpec, ...]:
    return (
        _spec(
            "marketing.products",
            "list product URLs from a store, fresh ones first",
            "none",
            L0,
            "brand",
            optional=("words", "limit"),
            idempotent=True,
            guidance="brand is 'ghumr' or 'bazaar'. words filters by slug, e.g. 'anarkali red'.",
        ),
        _spec(
            "marketing.product",
            "read one product: title, price, description, photos",
            "none",
            L0,
            "url",
            idempotent=True,
        ),
        _spec(
            "marketing.make_video",
            "make a short vertical UGC-style video from a real product",
            "creates a local draft video",
            L1,
            "brand",
            "product_url",
            "scenes",
            optional=(
                "title",
                "voiceover",
                "end_card",
                "animate",
                "style",
                "voice",
                "music",
                "headlines",
            ),
            **_MINE,
            guidance=(
                'scenes is JSON: [{"caption": "...", "seconds": 3, "prompt": "camera and '
                'motion"}], 3-6 scenes, 10-25 s in total. ALWAYS pass headlines, the poster '
                'words on the reel: one "headline | tagline" line per text beat (3 beats), e.g. '
                '"Party Pink | Playful, Festive & Chic"; headline 1-3 words, tagline max 6 '
                "words, catchy and colour-, occasion- or mood-led, different on every reel; "
                "never a price, discount, urgency, 'AI' or 'UGC', or a material claim the "
                "product page does not state (a scene may carry headline and tagline instead). "
                "style is lookbook (a model in the "
                "garment) or flatlay (the item on a surface); leave it out to choose from the "
                "product. Unless free AI footage is available the result is a motion edit of "
                "the product's own photos, labelled as such; never call it AI-generated. Paid "
                "AI footage is never made here: he is offered it on Telegram with its cost. A "
                "voiceover is spoken in Hindi if it is written in Devanagari, otherwise in "
                "English. voice is the voice id to speak it in (leave it out for the saved one); "
                "music is a track name from the music library, 'none' for no music, or left "
                "out for a random track."
            ),
        ),
        _spec(
            "marketing.describe_product",
            "have the vision model look at a product's photos and suggest scenes and captions",
            "none",
            L0,
            "product_url",
            optional=("question",),
            idempotent=True,
        ),
        _spec(
            "marketing.describe_video",
            "have the vision model look at frames of a made video",
            "none",
            L0,
            "asset_id",
            optional=("question",),
            idempotent=True,
            **_MINE,
        ),
        _spec(
            "marketing.publish",
            "publish an asset to the brand's social accounts",
            "public on Instagram/Facebook/YouTube; deleting later is not unpublishing",
            L1 if auto_publish else L2,
            "asset_id",
            optional=("platforms", "workspace", "scheduled_for"),
            **_MINE,
            guidance=(
                "platforms: comma list of instagram, facebook, youtube; empty = all. "
                "scheduled_for: the day and time to go out, like 2027-01-03T10:00:00+05:30; "
                "left out, it is posted the moment he approves, so pass it for any later time. "
                "A post only ever goes to the workspace this job belongs to."
            ),
        ),
        _spec(
            "marketing.assets",
            "list recent creative and its status",
            "none",
            L0,
            optional=("brand", "status", "limit"),
            idempotent=True,
            **_MINE,
        ),
        _spec(
            "marketing.insights",
            "reach and engagement of a published asset",
            "none",
            L0,
            "asset_id",
            idempotent=True,
        ),
        _spec(
            "marketing.reject",
            "mark an asset as not good enough to use",
            "edits a draft",
            L1,
            "asset_id",
            idempotent=True,
            **_MINE,
        ),
        _spec(
            "marketing.plan_save",
            "save a marketing plan for a brand",
            "adds a plan",
            L1,
            "brand",
            "title",
            "items",
            optional=("strategy",),
            **_MINE,
            guidance=(
                'items is JSON: [{"day": "YYYY-MM-DD", "format": "image|video", "platforms": '
                '["instagram","facebook"], "product_url": "...", "angle": "...", '
                '"owner": "manager|producer"}].'
            ),
        ),
        _spec(
            "marketing.plans",
            "read the latest marketing plans",
            "none",
            L0,
            optional=("brand",),
            idempotent=True,
            **_MINE,
        ),
    )


_TEAM = (
    _spec(
        "team.delegate",
        "hand a job to a team member; returns a job id at once",
        "a team member starts working",
        L1,
        "member",
        "brief",
        optional=("title", "project", "priority", "deadline", "depends_on", "expected_output"),
        **_MINE,
        guidance=(
            "Write the brief so it stands alone: goal, inputs, what to return. Optional: "
            "project (ghumr or bazaar), priority (low, normal, high, urgent), deadline (ISO "
            "date or date-time), depends_on (comma-separated job ids that must finish first), "
            "expected_output (what done looks like)."
        ),
    ),
    _spec(
        "team.wait",
        "wait for delegated jobs to finish and get their results",
        "none",
        L0,
        "job_ids",
        optional=("timeout_seconds",),
        idempotent=True,
        **_MINE,
        guidance="job_ids is a comma list. Default timeout 600 s.",
    ),
    _spec(
        "team.status",
        "what every team member is doing right now",
        "none",
        L0,
        idempotent=True,
        **_MINE,
    ),
    _spec(
        "memory.remember",
        "write down a fact, decision or note about one project for later jobs",
        "adds a memory entry to that project; the owner can delete it",
        L1,
        "project",
        "text",
        optional=("kind",),
        idempotent=True,
        **_MINE,
        guidance=(
            "project is a project key. kind is fact, decision, note, preference, brand, "
            "product, technical, task, worked or failed. Up to 1,000 characters. A job that "
            "belongs to a project can only write to that project. Never store secrets or the "
            "other business's details."
        ),
    ),
    _spec(
        "memory.recall",
        "look up what the team remembers about one project",
        "none",
        L0,
        optional=("project", "query"),
        idempotent=True,
        **_MINE,
        guidance=(
            "Returns up to 20 entries with their ids and workspaces. query matches any of its "
            "words (word starts too) and puts the most relevant first; without one, pinned "
            "then newest. A job that belongs to a project can only read that project; a job "
            "without one may leave project empty to search every workspace it works in."
        ),
    ),
    _spec(
        "task.create",
        "capture a task against one of his projects",
        "adds a row and an event, both reversible",
        L1,
        "project",
        "title",
        **_MINE,
    ),
)


def build_registry(*, trusted_shell: bool = False, auto_publish: bool = False) -> Registry:
    registry = Registry()
    marketing = (*_marketing(auto_publish), *PACKAGE, *YOUTUBE, *CONTENT_QA, *WHAT_WORKS)
    families = (*_FILES, *_SITES, *_REPOS, *_machine(trusted_shell), *marketing)
    owner = (*ESCALATION, *CALL_OWNER, *SEND_FILE, *LEARNING)
    for spec in (*families, *_TEAM, *owner, *ROUTINE, *AUTOMATION, *SCREEN, *GROWTH, *GROWTH_CHIKU):
        registry.register(spec)
    return registry
