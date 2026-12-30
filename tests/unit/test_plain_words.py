"""What reaches the owner's phone makes sense on its own: short, plain, no internals."""

from __future__ import annotations

from aos.domain.notification.plain_words import LIMIT, MORE, for_phone, report, tidy
from aos.domain.scheduling.trigger import NotificationClass
from aos.entrypoints.service.notify_wiring import TeamNotify
from aos.ports.channel import OutboundMessage

REAL = """I've done everything I can without your approval. Here's where things stand:

**What's blocked** — Two read-only jobs waiting on you since Sunday 27 Dec:
1. **Kiara's catalogue search (job 612f47ea)** — Meera needs it to check the product photos.
2. **Checkout conversion check on ghumr.in** — Yesterday's report shows Rs 0 revenue, 0 orders.

**Meera's reel pick** (Rangoli Silk Anarkali Gown, ₹1,668) is held until you approve #1 — she can't
confirm a red colour or that it is buyable without it. Zoya made the reel (asset `5901674d`).

(answered by Laguna XS 2.1; GPT-OSS 120B (Groq) failed; GPT-OSS 120B (Cloudflare) failed)"""


class Phone:
    name = "telegram"
    reaches_a_real_person = True

    def __init__(self) -> None:
        self.texts: list[str] = []

    def send(self, message: OutboundMessage) -> None:
        self.texts.append(message.rendered())


def test_a_long_report_becomes_a_short_message_without_internals() -> None:
    said = for_phone(REAL)
    assert len(said) <= LIMIT + len(MORE) + 1
    assert said.endswith(MORE)
    for inside in ("**", "`", "612f47ea", "5901674d", "answered by"):
        assert inside not in said
    assert "Rangoli Silk Anarkali Gown, ₹1,668" in tidy(REAL), "prices and names stay"


def test_a_cut_ends_after_a_sentence_and_never_on_a_heading() -> None:
    said = for_phone("Done. The reel is ready.\nNext steps:\n" + "word " * 200, 60)
    assert said == f"Done. The reel is ready.\n{MORE}"
    assert for_phone("One thing. " * 20, 40) == f"One thing. One thing. One thing.\n{MORE}"


def test_no_loose_number_and_no_brief_code_is_left() -> None:
    said = for_phone("Two things wait.\n1. The search. 2. " + "word " * 60, 60)
    assert said == f"Two things wait.\n1. The search.\n{MORE}"
    assert tidy("Video brief expired - gb-20261228-095157-2") == "Video brief expired"


def test_a_short_message_is_left_alone() -> None:
    assert for_phone("Your order 1234567890 is packed.") == "Your order 1234567890 is packed."
    assert for_phone("Reel is ready, sir.") == "Reel is ready, sir."


def test_work_that_broke_off_says_which_work() -> None:
    said = report("Zara", "Daily marketing", "I stopped after 30 steps without finishing.")
    assert said.startswith('Zara: "Daily marketing" is not finished.')
    assert report("Zara", "Daily marketing", "Reel posted.") == "Zara: Reel posted."


def test_an_approval_keeps_every_word_and_its_id() -> None:
    phone = Phone()
    notify = TeamNotify([phone])  # type: ignore[list-item]
    long = "Run this? " + "x " * 600 + "(id ab12cd34)"
    notify.approval(long, ("ab12cd34",), ())
    assert phone.texts == [long]
    notify("telegram", REAL, ())
    assert len(phone.texts[1]) <= LIMIT + len(MORE) + 1


def test_a_reminder_never_says_the_same_line_twice() -> None:
    made = OutboundMessage("k", "Wake up call", "Wake up call", NotificationClass.NORMAL)
    assert made.rendered() == "Wake up call"
