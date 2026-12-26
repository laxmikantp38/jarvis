"""No price on screen: the owner's rule for every Chiku reel (2026-12-23).

The vision model looks at sampled frames of the muted reel before any music, asset or card.
A price, rupee sign, discount or offer drawn into the video blocks the job; nothing is
offered for approval. If the check cannot run it is retried every RETRY_SECONDS, and after
MAX_TRIES failures (about two hours) the job is blocked rather than shown unchecked.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from aos.app.marketing.chiku.files import save_state, state_of
from aos.app.marketing.chiku.jobspec import BlockedError
from aos.ports.media import Vision

MAX_TRIES = 24
RETRY_SECONDS = 300
QUESTION = (
    "Look only at text drawn on the frames. Is there a price or money amount anywhere: a rupee "
    "sign (₹), 'Rs', 'INR', a number that is a price, or words like discount, % off, sale, "
    "offer, deal or COD? Sizes like XS-XXL are fine and are not a price. Answer with exactly "
    "'YES: <the text you saw>' or 'NO'."
)


class CheckUnavailable(Exception):
    """The vision model could not look at the reel this time; try again later."""


def check_no_price(vision: Vision | None, folder: Path, job: dict[str, Any]) -> None:
    """Pass silently, raise BlockedError (price seen) or CheckUnavailable (retry later)."""
    state = state_of(job)
    if state.get("screen") == "clean":
        return
    if vision is None:
        raise BlockedError("the no-price-on-screen check has no vision model; not offered")
    if time.time() - float(state.get("screen_tried_at") or 0) < RETRY_SECONDS:
        raise CheckUnavailable("waiting before the next try")
    try:
        answer = vision.describe_video(folder / "reel-muted.mp4", QUESTION).strip()
    except Exception as failure:
        tries = int(state.get("screen_tries") or 0) + 1
        save_state(folder, job, {**state, "screen_tries": tries, "screen_tried_at": time.time()})
        if tries >= MAX_TRIES:
            raise BlockedError(
                f"the no-price-on-screen check failed {tries} times ({failure}); "
                "not offered for approval, send the reel again") from failure
        raise CheckUnavailable(str(failure)) from failure
    if answer.upper().startswith("YES"):
        seen = answer.split(":", 1)[1].strip() if ":" in answer else "a price"
        raise BlockedError(
            f"the reel shows a price on screen ({seen[:80]}); the owner's rule is no price in "
            "the reel. Remove it and send the reel again with a new job_id.")
    save_state(folder, job, {**state, "screen": "clean"})
