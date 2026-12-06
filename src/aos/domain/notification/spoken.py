"""The words a reminder is spoken in, said the way its speaker would say them.

Fixed wording, no model: the scheduler and the notifier never call one (AD-1), and a 06:00
alarm must not wait on a provider. His personal assistant addresses him as "sir"; anyone
else (the chief) just says it.
"""

from __future__ import annotations

import re

ASSISTANT = "assistant"
"""The member key of his personal assistant, who speaks his routine."""
MAX_SPOKEN = 600
_IDS = re.compile(r"\s*\((?:id|job) [0-9a-z]+\)", re.IGNORECASE)
"""An "(id 1a2b3c4d)" in the text is for replying to, never worth saying out loud."""


def spoken_words(title: str, body: str, speaker: str, *, late: bool = False) -> str:
    """One short spoken message from a title and a body; the body is left out if it repeats."""
    title, body = _IDS.sub("", title).strip().rstrip("."), _IDS.sub("", body).strip()
    said = title if not body or body.rstrip(".").lower() == title.lower() else f"{title}. {body}"
    said = said.strip()
    if said and said[-1] not in ".!?":
        said += "."
    if speaker == ASSISTANT:
        opening = "Sir, this was due earlier: " if late else "Sir, a reminder: "
    else:
        opening = "This was due earlier: " if late else ""
    return f"{opening}{said}"[:MAX_SPOKEN]
