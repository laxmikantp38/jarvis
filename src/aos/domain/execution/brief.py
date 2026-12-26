"""An approval in a few plain words: one line to ask, a small risk label, the exact details.

Rule-based, no model: a template per tool, a fallback to the tool's own plain label. The exact
command or target is always kept for the "Details" view, so nothing is hidden, only shortened.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from aos.domain.execution.approval import Request
from aos.domain.execution.permission import Level

SHORT = 70
EXTRA_MARK = "\nOther fields:\n"
"""Splits the tool's own main input from the extra fields the model also sent."""
POST_MARK = "\nPost exactly this:\n"
"""Starts the readable post in a publish approval's consequences: what he approves is what goes."""
CHECK_PREFIX = "  version check: "
"""The post's line of per-field digests, for naming what changed; not shown on the card."""
_UNSAFE = re.compile(r"[;|&<>$`\n\r]|\s-(delete|exec|ok|execdir)\b|\brm\b", re.IGNORECASE)
_LOOKING = re.compile(r"^(find|ls|dir|grep|rg|get-childitem|select-string)\b", re.IGNORECASE)
_PATH = re.compile(r"(?:[A-Za-z]:)?[/\\][^\s\"']+")

# tool (or its family prefix ending in a dot) -> a question with {target} in it
_ASKS = {
    "shell.run": "Run a command on your PC?",
    "system.powershell": "Run a command on your PC?",
    "system.kill": "Stop {target} on your PC?",
    "system.power": "{target} your PC?",
    "system.open": "Open {target} on your PC?",
    "system.clipboard": "Change your clipboard?",
    "system.screenshot": "Take a screenshot of your screen?",
    "files.write": "Save changes to {target}?",
    "files.delete": "Delete {target}?",
    "repo.push": "Push your code in {target}?",
    "repo.branch_and_commit": "Save a commit in {target}?",
    "repo.pull_request": "Open a pull request in {target}?",
    "repo.issue": "Open an issue in {target}?",
    "repo.run": "Run a command in {target}?",
    "deploy.production": "Put {target} live on production?",
    "marketing.publish": "Post {target} publicly?",
    "growth.propose_plan": "Approve today's marketing plan?",
    "growth.suggest_idea": "Approve this growth idea?",
    "marketing.make_video": "Make a video for {target}?",
    "marketing.make_image": "Make an image for {target}?",
    "marketing.reject": "Mark {target} as not good enough?",
    "marketing.plan_save": "Save this marketing plan?",
    "team.delegate": "Hand this work to {target}?",
}
_RISK = {
    "marketing.publish": "Goes out publicly",
    "deploy.production": "Goes live",
    "repo.push": "Goes out publicly",
    "files.delete": "Can't be undone",
}
_PC = ("system.", "shell.")


@dataclass(frozen=True, slots=True)
class Brief:
    summary: str
    risk: str
    details: str
    """The exact action and target, for the details toggle."""


def _short(text: str, limit: int = SHORT) -> str:
    one = " ".join(text.split())
    return one if len(one) <= limit else one[: limit - 3] + "..."


def _plainly_looking(command: str) -> bool:
    """Only a bare read-only search, with nothing that chains, redirects, expands or deletes."""
    return bool(_LOOKING.match(command)) and not _UNSAFE.search(command)


def _looking(target: str) -> str:
    """A read-only command on a folder reads as a search, which is what it is."""
    found = _PATH.search(target)
    where = _short(found.group(0), 40) if found else "your PC"
    return f"Search {where} for files?"


def _risk(tool: str, level: Level) -> str:
    if level >= Level.HIGH_RISK:
        return "Can't be undone"
    if tool in _RISK:
        return _RISK[tool]
    if tool.startswith(_PC):
        return "Changes your PC"
    return "Changes things outside"


def brief_of(request: Request) -> Brief:
    """The words the chat shows for one approval request."""
    tool = getattr(request, "tool", "")
    target = str(getattr(request, "target", "")).strip()
    action = str(getattr(request, "action", ""))
    level = getattr(request, "level", Level.APPROVAL)
    template = _ASKS.get(tool)
    main = target.split(EXTRA_MARK)[0].strip()
    if tool in {"shell.run", "system.powershell"} and _plainly_looking(main):
        summary = _looking(main)
    elif template:
        summary = template.format(target=_short(main, 50) or "it")
    else:
        what = action.strip().rstrip(".?") or tool or "Approve this"
        summary = f"{what[:1].upper()}{what[1:]}?"
    details = action + (f"\n{target}" if target else "")  # in full: nothing is trimmed here
    post = _post_of(request)
    if post:  # the exact post, on the card itself, so he approves what he sees
        summary = f"{summary}\n{post}"
        details = f"{details}\n{post}"
    return Brief(summary, _risk(tool, level), details)


def _post_of(request: Request) -> str:
    """The readable post a publish approval carries, without its digest line; else empty."""
    consequences = str(getattr(request, "consequences", ""))
    if POST_MARK not in consequences:
        return ""
    block = consequences.split(POST_MARK, 1)[1]
    lines = [line for line in block.splitlines() if not line.startswith(CHECK_PREFIX)]
    return "\n".join(line for line in lines if line.strip())


def _iso(request: Request, name: str) -> str:
    moment = getattr(request, name, None)
    return moment.isoformat() if moment is not None else ""


def card_payload(request: Request) -> dict[str, object]:
    """What the chat stores to draw an approval card."""
    brief = brief_of(request)
    return {
        "approval_id": request.id,
        "summary": brief.summary,
        "risk": brief.risk,
        "details": brief.details,
        "tool": getattr(request, "tool", ""),
        "level": int(getattr(request, "level", Level.APPROVAL)),
        "requested_at": _iso(request, "requested_at"),
        "expires_at": _iso(request, "expires_at"),
    }
