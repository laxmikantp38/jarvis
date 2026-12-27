"""The `telegram-account` channel: approvals and important messages from his assistant's account.

- Out: texts, voice notes and files to the owner through the account client. A user account
  cannot show buttons, so a message that asks for approvals ends with how to answer by reply
  ("yes <id>", "no <id>", "changes <id>: ..."). Anything the account fails to send goes through
  the fallback channel (the bot) instead, and the failure is logged.
- In: his messages in that one private chat, read every 15 s, but only while an approval is
  waiting or a reply is expected (for 10 minutes after the account or he last wrote). Otherwise
  nothing polls. Each message goes to the one intake path like any channel's, with its id for the
  inbound dedupe and, when it answers one of ours, the text it answers.

The last message read is kept in a small marker file, so a restart neither re-reads old messages
nor loses a reply written while the service was down.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from aos.adapters.channel.telegram_account import AccountReply, NotSetUp
from aos.common.timeutil import utc_now
from aos.ports.channel import (
    ACCOUNT_CHANNEL,
    Channel,
    DeliveryResult,
    InboundMessage,
    MessageHandler,
    OutboundMessage,
)

log = logging.getLogger(__name__)

NAME = ACCOUNT_CHANNEL
POLL_SECONDS = 15.0
EXPECT_SECONDS = 600.0
APPROVAL_EXPECT_SECONDS = 2 * 3600.0
"""After the account sends an approval, keep reading replies this long (if it is still waiting)."""
"""After the account or he writes, a reply is expected for this long, so it keeps reading."""
TEXT_LIMIT = 4000
CAPTION_LIMIT = 1000
REMEMBERED = 50
"""How many of our own sent messages are kept, so a reply can say which one it answers."""
SHOWN_IDS = 4


class Account(Protocol):
    def send_text(self, text: str) -> int: ...

    def send_voice(self, note: Path, caption: str = "") -> int: ...

    def send_file(self, path: Path, caption: str = "") -> int: ...

    def read_new_replies(self, since: int) -> list[AccountReply]: ...

    def latest_id(self) -> int: ...

    def close(self) -> None: ...


Run = Callable[[Callable[[], None]], None]


def in_background(work: Callable[[], None]) -> None:
    threading.Thread(target=work, name="tg-account-replies", daemon=True).start()


def answer_by_reply(ids: tuple[str, ...]) -> str:
    """How to answer each approval without buttons: by its id."""
    return "\n".join(
        f"Reply yes {i} to approve, no {i} to decline, or changes {i}: what to change."
        for i in list(dict.fromkeys(ids))[:SHOWN_IDS]
    )


def account_text(message: OutboundMessage) -> str:
    """The message as the account sends it: the reply instructions after an approval's text."""
    text = message.rendered()
    how = answer_by_reply(message.approvals)
    if not how:
        return text[:TEXT_LIMIT]
    return f"{text[: TEXT_LIMIT - len(how) - 2]}\n\n{how}"


class TelegramAccountChannel:
    def __init__(  # noqa: PLR0913 - the client and fallback, the rest tuning and tests
        self,
        account: Account,
        *,
        fallback: Channel | None = None,
        waiting: Callable[[], bool] = lambda: False,
        marker: Path | None = None,
        clock: Callable[[], float] = time.monotonic,
        run: Run = in_background,
    ) -> None:
        self._account = account
        self._fallback = fallback
        self._waiting = waiting
        """Whether any approval is waiting on him: the reason to keep reading his replies."""
        self._marker = marker
        self._clock = clock
        self._run = run
        self._handler: MessageHandler | None = None
        self._lock = threading.Lock()
        self._polling = False
        self._stop = threading.Event()
        self._expect_until = 0.0
        self._chat_until = 0.0
        self._last = _read_marker(marker)
        self._sent: OrderedDict[int, str] = OrderedDict()
        self._told_not_set_up = False

    @property
    def name(self) -> str:
        return NAME

    @property
    def reaches_a_real_person(self) -> bool:
        return True

    # --- lifecycle -------------------------------------------------------------------------

    def start(self, on_message: MessageHandler) -> None:
        """Nothing connects here: reading starts only when an approval waits or he is expected."""
        self._handler = on_message
        self._stop.clear()  # it may be started again after standby
        self.wake()

    def stop(self) -> None:
        self._stop.set()
        try:
            self._account.close()
        except Exception as failure:  # stopping must never fail the shutdown
            log.debug("account close: %s", type(failure).__name__)

    # --- outbound --------------------------------------------------------------------------

    def send(self, message: OutboundMessage) -> DeliveryResult:
        text = account_text(message)
        try:
            sent = self._account.send_text(text)
        except Exception as failure:  # the bot takes it instead
            self._warn(f"could not send {message.dedupe_key} from the account", failure)
            if self._fallback is None:
                return DeliveryResult(NAME, delivered=False, detail=str(failure))
            return self._fallback.send(message)
        self._remember(sent, text)
        if message.approvals:  # an approval asked from here: keep reading his answer for a while
            self._expect_until = max(self._expect_until, self._clock() + APPROVAL_EXPECT_SECONDS)
        return DeliveryResult(NAME, delivered=True)

    def send_voice_note(self, note: Path, caption: str = "") -> DeliveryResult:
        """A voice note with its text as the caption; the bot's when the account fails."""
        try:
            sent = self._account.send_voice(note, caption[:CAPTION_LIMIT])
        except Exception as failure:
            self._warn("could not send a voice note from the account", failure)
            other = getattr(self._fallback, "send_voice_note", None)
            if other is None:
                return DeliveryResult(NAME, delivered=False, detail=str(failure))
            result: DeliveryResult = other(note, caption)
            return result
        self._remember(sent, caption)
        return DeliveryResult(NAME, delivered=True)

    def send_file(self, path: Path, caption: str = "") -> DeliveryResult:
        """Sent, `detail` is the Telegram message id when known."""
        try:
            sent = self._account.send_file(path, caption[:CAPTION_LIMIT])
        except Exception as failure:
            self._warn(f"could not send {path.name} from the account", failure)
            other = getattr(self._fallback, "send_file", None)
            if other is None:
                return DeliveryResult(NAME, delivered=False, detail=str(failure))
            result: DeliveryResult = other(path, caption)
            return result
        self._remember(sent, caption)
        return DeliveryResult(NAME, delivered=True, detail=str(sent) if sent > 0 else None)

    # --- inbound ---------------------------------------------------------------------------

    def wanted(self) -> bool:
        """Read his replies now? Only while an approval waits or a reply is expected."""
        # Only for a while after the account (or he) last wrote: a backlog of old approvals must
        # not keep a user account reading Telegram every 15 s around the clock.
        if self._clock() >= self._expect_until:
            return False
        try:
            return True if self._clock() < self._chat_until else bool(self._waiting())
        except Exception:  # cannot tell: do not keep a connection open on a guess
            log.warning("could not tell whether an approval is waiting", exc_info=True)
            return False

    def wake(self) -> None:
        """Start reading his replies, unless it already is, it is stopped or nothing needs it."""
        with self._lock:
            if self._polling or self._stop.is_set() or self._handler is None:
                return
            if not self.wanted():
                return
            self._polling = True
        self._run(self._poll_while_wanted)

    def _poll_while_wanted(self) -> None:
        while not self._stop.wait(POLL_SECONDS):
            with self._lock:  # deciding to stop and saying so is one step, so no wake is lost
                if not self.wanted():
                    self._polling = False
                    return
            try:
                self.poll_once()
            except Exception:  # poll_once does not raise; a slip must not end the reading
                log.exception("reading the account's replies failed")
        with self._lock:
            self._polling = False

    def poll_once(self) -> int:
        """Read and hand in his new messages; returns how many. Never raises."""
        try:
            if self._last <= 0:  # the first read ever: start from now, not from old history
                self._mark(self._account.latest_id())
                return 0
            replies = self._account.read_new_replies(self._last)
        except Exception as failure:
            self._warn("could not read his replies on the account", failure)
            return 0
        for reply in replies:
            self._mark(reply.id)
            self._expect()
            self._hand_in(reply)
        return len(replies)

    def _hand_in(self, reply: AccountReply) -> None:
        handler = self._handler
        if handler is None:
            return
        inbound = InboundMessage(
            channel=NAME,
            external_id=str(reply.id),
            sender="owner",
            text=reply.text,
            received_at=utc_now(),
            reply_to_text=self._sent.get(reply.reply_to, "") if reply.reply_to else "",
            secondhand=reply.forwarded,
        )
        try:
            handler(inbound)
        except Exception:  # one bad message must not stop the reading
            log.exception("handling an account message failed")

    # --- helpers ---------------------------------------------------------------------------

    def _remember(self, sent: int, text: str) -> None:
        """Our message, so a reply to it can be matched; a reply is now expected."""
        if sent > 0:
            self._sent[sent] = text
            while len(self._sent) > REMEMBERED:
                self._sent.popitem(last=False)
            if self._last <= 0:
                self._mark(sent)  # his replies come after it
        self._expect()
        self.wake()

    def _expect(self) -> None:
        self._expect_until = max(self._expect_until, self._clock() + EXPECT_SECONDS)
        self._chat_until = self._clock() + EXPECT_SECONDS

    def _mark(self, message_id: int) -> None:
        if message_id <= self._last:
            return
        self._last = message_id
        if self._marker is None:
            return
        try:
            self._marker.parent.mkdir(parents=True, exist_ok=True)
            self._marker.write_text(str(message_id), encoding="utf-8")
        except OSError:
            log.warning("could not keep the last read account message", exc_info=True)

    def _warn(self, what: str, failure: BaseException) -> None:
        """Logged; 'not set up' only once, since it repeats until the login is done."""
        if isinstance(failure, NotSetUp):
            if self._told_not_set_up:
                log.debug("%s: %s", what, failure)
                return
            self._told_not_set_up = True
        log.warning("%s: %s", what, f"{type(failure).__name__}: {failure}"[:200])


def _read_marker(marker: Path | None) -> int:
    if marker is None or not marker.is_file():
        return 0
    text = marker.read_text(encoding="utf-8").strip()
    return int(text) if text.isdigit() else 0
