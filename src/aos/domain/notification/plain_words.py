"""What the team writes, made readable on a phone: the point first, in plain words, and short.

An employee's report is written for the record: headings, tables, job numbers, tool names. On the
owner's phone only the point belongs; the whole text stays in the app. Nothing is added or
reworded here, so a message never says something its writer did not.
"""

from __future__ import annotations

import re

from aos.domain.team.stories import is_story

LIMIT = 420
"""Characters of one message: about what a phone shows without scrolling."""
MORE = "(Details are in the app.)"

_ID = r"`?\b(?=[0-9a-f]*\d)[0-9a-f]{8,32}\b`?"
_IN_BRACKETS = re.compile(rf"\s*\((?:(?:job|asset|task|brief|id)s?[\s:#]+)?{_ID}[^()]*\)", re.I)
_BARE = re.compile(rf"\b(job|asset|task|brief)s?[\s:#]+{_ID}", re.I)
_CODE = re.compile(r"\s*(?:-\s*)?\bgb-\d{6,}[\d-]*")
"""The number of a video brief: it says nothing to him."""
_MODEL_NOTE = re.compile(r"^\s*\(answered by .*\)\s*$", re.I)
_RULE = re.compile(r"^\s*(?:[-*_=]{3,}|\|?[\s:|-]+\|[\s:|-]*)\s*$")
_HEADING = re.compile(r"^\s*#{1,6}\s*")
_BULLET = re.compile(r"^\s*[-*+]\s+")
_MARKS = re.compile(r"\*\*|__|`")
_SENTENCE = re.compile(r"(?<=\D[.!?।])\s+")


def tidy(text: str) -> str:
    """The same words without markup, job numbers, tables' lines and the note on the model."""
    lines: list[str] = []
    for raw in text.strip().splitlines():
        if _MODEL_NOTE.match(raw) or (_RULE.match(raw) and raw.strip()):
            continue
        line = _CODE.sub("", _BARE.sub(r"\1", _IN_BRACKETS.sub("", raw)))
        line = _MARKS.sub("", _BULLET.sub("• ", _HEADING.sub("", line)))
        if line.strip().startswith("|"):
            line = ", ".join(cell.strip() for cell in line.strip(" |").split("|") if cell.strip())
        line = " ".join(line.split())
        if line or (lines and lines[-1]):
            lines.append(line)
    return "\n".join(lines).strip()


def for_phone(text: str, limit: int = LIMIT) -> str:
    """Tidied, and cut after a whole line or sentence, so it never stops in mid-thought.

    A story he asked for is sent whole.
    """
    plain = tidy(text)
    if len(plain) <= limit or is_story(plain):
        return plain
    kept = ""
    for line in plain.splitlines():
        joined = f"{kept}\n{line}" if kept else line
        if len(joined) <= limit:
            kept = joined
            continue
        gap = "\n" if kept else ""
        for sentence in _SENTENCE.split(line):
            longer = f"{kept}{gap}{sentence}"
            if len(longer) > limit:
                break
            kept, gap = longer, " "
        break
    lines = kept.rstrip().splitlines()
    while len(lines) > 1 and (not lines[-1] or lines[-1].endswith(":")):  # a heading of nothing
        lines.pop()
    said = "\n".join(lines) or plain[:limit].rsplit(" ", 1)[0].rstrip(" ,;:-") + "..."
    return f"{said}\n{MORE}"


_ABOUT_WHAT = re.compile(r"^(?:I stopped after|I could not finish|closed by|interrupted by)", re.I)


def report(name: str, title: str, result: str) -> str:
    """One finished job as a message; one that broke off says which work it was."""
    if _ABOUT_WHAT.match(result.strip()):
        return f'{name}: "{title}" is not finished. {result.strip()}'
    return result if is_story(result) else f"{name}: {result}"
