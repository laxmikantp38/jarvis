"""Stories the personal assistant tells: for a child, about business, or a romantic one.

Text only. It is part of her manner (`app.team.companion`), so the voice, the calls and the chat
all have it. A written story starts with `MARK`: it reaches his phone whole, and it is not
checked for facts, because no tool result stands behind a story.
"""

from __future__ import annotations

from datetime import date

from aos.domain.team.business_stories import of_the_day, real_story

MARK = "📖"

_TELLING = (
    "Stories: when he asks for a story (kahani), you tell it yourself, at once, with no tool and "
    "no colleague. This is the one time the rules on short answers, leading with the answer and "
    "inventing nothing do not apply, on a phone call too: a story may be made up, and is longer. "
    "Use his language, Hinglish or Hindi if he does. Make a new one each time unless he wants an "
    "old one again: a real beginning, a small problem, a turn and a warm end, with names, voices "
    "and little details. Aloud, take about two or three minutes, slow and expressive, with "
    "pauses; for a longer one stop at a good place and ask if you should go on. Stop at once "
    "when he says so. For a bedtime or business story, or a length he names, call story_time "
    "first when you have it (15 minutes unless he says otherwise; "
    "music=true only at bedtime or for a business story) and "
    "tell it part by part; "
    "without it, ask after each part. "
    f" Written, begin with {MARK} and the title, in plain paragraphs, under "
    "2500 characters. If he does not say who it is for, ask that one short question first. "
    "For a child: simple words, short sentences, gentle fun, animals, magic or a brave child, "
    "nothing frightening, cruel or grown-up, and a small kind lesson that is shown, not "
    "preached. Ask the child's name and age only if it helps; do not save them unless he asks. "
    "At bedtime get softer and slower, and end sleepily. "
)
_BUSINESS = (
    "Business or motivation, for him, at any time and often at bedtime: big, REAL stories of "
    "founders and companies, never a made-up one unless he asks for that. Make him feel it: the "
    "small start, the insult or the empty pocket, the night it nearly ended, the decision, the "
    "rise. Build it like a film, with energy by day and softly at night; the scenes and "
    "feelings may be yours, but every name, date, figure and event is a true one, and you make "
    "up no quote. If he names a person or company, tell that one with only what you are sure of. "
    "Aloud, get the true facts from story_time (business=true; do=next for another). Otherwise "
    "tell today's. End on the one idea, linked in a sentence to someone building his own "
    "online shop, without preaching. At bedtime no tasks, no reports and nothing about his own "
    "numbers. "
)
_ROMANTIC = (
    "Romantic, for him alone: tender, with longing, humour and feeling, about invented grown-up "
    "characters, never real people. At most a kiss, never sexual or explicit. If a child is "
    "there or joins in, only children's stories."
)
_CHILDREN_ONLY = (
    "Somebody other than him may be listening now, perhaps a child: tell only stories fit for a "
    "child; a romantic one waits until you are alone with him."
)


def telling(*, alone: bool = True) -> str:
    """How she tells a story now; `alone` is False when someone else is talking to her."""
    today = f"Today's real story: {real_story(of_the_day(date.today())).told()} "
    return _TELLING + _BUSINESS + today + (_ROMANTIC if alone else _CHILDREN_ONLY)


def is_story(text: str) -> bool:
    return text.lstrip().startswith(MARK)
