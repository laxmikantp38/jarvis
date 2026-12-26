"""Which workspace a message is about, read from its words.

Pure text in, a decision out. The message is the only evidence: a workspace named in it is
the workspace; two named, or a workspace-specific action with none named, is a question to
ask him, never a guess; "overall" means every workspace, read-only.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from aos.domain.team.members import HOME
from aos.domain.work.project import Project

_WORDS: dict[str, tuple[str, ...]] = {
    "ghumr": ("ghumr", "ghumr.in"),
    "bazaar": ("bazaar", "ghumr bazaar", "bazaar.ghumr.in"),
    "railzy": ("railzy", "railzy.in"),
    "etu": (
        "explore the unmapped",
        "exploretheunmapped",
        "explore_the_unmapped",
        "unmapped",
        "my vlog",
        "my vlogs",
        "my vlogging",
        "vlogging channel",
        "my channel",
        "my youtube channel",
        "my latest vlog",
        "latest vlog",
        "personal channel",
    ),
}
_EVERYTHING = re.compile(
    r"\b(overall|all (my )?(workspaces|businesses|channels|brands)|across (all|everything)|"
    r"consolidated|every workspace)\b"
)
_MARKETING = re.compile(
    r"\b(campaign|instagram|facebook|youtube|reel|reels|shorts?|caption|marketing|ugc|publish|"
    r"hashtags?|thumbnail)\b"
)
_PERSONAL_FIT = re.compile(r"\b(youtube|shorts?|reels?|vlogs?|thumbnails?|channel)\b")
_TESTING = re.compile(r"\b(test|tests|verify|qa|errors?|broken|audit)\b")
_CODING = re.compile(r"\b(fix|build|implement|deploy|bug|refactor|code|feature|commit)\b")
_MARKETING_JOB = re.compile(
    r"\b(campaign|instagram|facebook|caption|marketing|ugc|publish|hashtags?)\b"
)


@dataclass(frozen=True, slots=True)
class Reading:
    workspace: str = ""
    """The workspace key, or empty."""
    member: str = "chief"
    """Who should take it: the chief unless the words name a plainly technical or marketing job."""
    ask: str = ""
    """A one-line question; when set nothing runs."""
    everything: bool = False
    """Read-only across every workspace."""


def read(text: str, projects: list[Project]) -> Reading:
    order = list(_WORDS)
    # His personal day is reached by talking to his assistant, never read from the words.
    spaces = sorted(
        (p for p in projects if p.is_workspace and p.key != HOME),
        key=lambda p: order.index(p.key) if p.key in order else len(order),
    )
    if not spaces:
        return Reading()
    lowered = _normalise(text.lower())
    found = [p for p in spaces if _mentions(lowered, p)]
    if _EVERYTHING.search(lowered) and len(found) != 1:
        return Reading(everything=True)
    if len(found) > 1:
        return Reading(ask=f"Which workspace - {_names(found)}?")
    if len(found) == 1:
        only = found[0]
        return Reading(workspace=only.key, member=_member(lowered, only))
    if _MARKETING.search(lowered):
        fits_personal = _PERSONAL_FIT.search(lowered) is not None
        options = [
            p for p in spaces if p.division and (p.division.value == "business" or fits_personal)
        ]
        if options:
            return Reading(ask=f"Which workspace - {_names(options)}?")
    return Reading()


_SAID_GHUMR = re.compile(r"\bg(?:h)?(?:oo|ou|u)m(?:a|e)?r\b")
_DEVANAGARI_GHUMR = ("घूमर", "घुमर", "घुमार", "घूमार", "गूमर")


def _normalise(text: str) -> str:
    """Make `GHUMR Bazaar` and `bazaar.ghumr.in` mean Bazaar alone, not GHUMR as well."""
    text = re.sub(r"https?://", "", text)
    text = re.sub(r"\bwww\.", "", text)
    # Spoken and typed spellings of GHUMR (voice transcripts write it as it sounds).
    text = _SAID_GHUMR.sub("ghumr", text)
    for spelt in _DEVANAGARI_GHUMR:
        text = text.replace(spelt, "ghumr")
    text = text.replace("bazaar.ghumr.in", "bazaar").replace("ghumr bazaar", "bazaar")
    return text.replace("ghumr.in", "ghumr")


def _mentions(text: str, project: Project) -> bool:
    words = _WORDS.get(project.key, (project.name.lower(),))
    words = tuple(w for w in words if "." not in w or project.key == "etu")
    return any(re.search(rf"(?<![\w.]){re.escape(w)}(?![\w])", text) for w in words)


def _member(text: str, project: Project) -> str:
    if project.division and project.division.value == "personal":
        return "chief"
    if _MARKETING_JOB.search(text):
        return "manager"
    if _TESTING.search(text):
        return "qa"
    if _CODING.search(text):
        return "engineer"
    return "chief"


def _names(projects: list[Project]) -> str:
    names = [p.name for p in projects]
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " or " + names[-1]
