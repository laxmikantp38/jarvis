"""Stories the personal assistant tells: for a child, about business, or a romantic one.

Text only. It is part of her manner (`app.team.companion`), so the voice, the calls and the chat
all have it. A written story starts with `MARK`: it reaches his phone whole, and it is not
checked for facts, because no tool result stands behind a story.
"""

from __future__ import annotations

from aos.domain.team.business_stories import real_story

MARK = "📖"

_TELLING = (
    "Stories: when he asks for a story (kahani), tell it yourself at once, no colleague. Only "
    "here the rules on short answers, answer first and inventing nothing do not apply, on a call "
    "too. Use his language. A new one each time: a beginning, a problem, a turn, a warm end, "
    "with names, voices and details. Aloud: two or three minutes, slow, expressive; for longer, "
    "ask at a good place. Stop when he says so. For a bedtime, business or timed story call "
    "story_time first if you have it (15 minutes unless he says; music=true only at bedtime or "
    "for business) and tell it in parts; without it, ask after each part. "
    f"Written: begin with {MARK} and the title, plain paragraphs, under 2500 characters. If "
    "unclear who it is for, ask that first. "
    "For a child: simple words, gentle fun, animals, magic, nothing frightening, cruel or "
    "grown-up, a small kind lesson shown, not preached. Do not save a child's name or age "
    "unless he asks. At bedtime softer, slower, a sleepy end. "
)
_BUSINESS = (
    "Business or motivation, for him: big, REAL stories of founders and companies, made up only "
    "if he asks. Like a film: the small start, the insult or empty pocket, the night it nearly "
    "ended, the decision, the rise; energy by day, soft at night. Every name, date, figure and "
    "event is true, and no quote is invented; if he names a company, tell only what you are "
    "sure of. Aloud, take the facts from story_time (business=true; do=next for another); in "
    "writing always tell the next real story given below, no other, and look nothing up. End "
    "on the one idea, for someone building his own online shop. At bedtime no tasks, reports or "
    "his own numbers. "
)
_ROMANTIC = (
    "Romantic, for him alone: tender, with longing and humour, invented grown-ups, never real "
    "people; at most a kiss, never sexual or explicit. If a child is there, only children's "
    "stories."
)
_CHILDREN_ONLY = (
    "Somebody other than him may be listening now, perhaps a child: tell only stories fit for a "
    "child; a romantic one waits until you are alone with him."
)


def telling(*, alone: bool = True, turn: int = 0) -> str:
    """How she tells a story now; `alone` is False when someone else is talking to her.

    `turn` is which of the real stories comes next.
    """
    real = f"The next real story: {real_story(turn).told()} "
    return _TELLING + _BUSINESS + real + (_ROMANTIC if alone else _CHILDREN_ONLY)


def is_story(text: str) -> bool:
    return text.lstrip().startswith(MARK)


def in_short(text: str) -> str:
    """A story she told, as she remembers it later: its title only, so old ones take no room."""
    title = text.lstrip().removeprefix(MARK).strip().split("\n", 1)[0].strip("* ")
    return f"(You told him a story: {title[:120]})"
