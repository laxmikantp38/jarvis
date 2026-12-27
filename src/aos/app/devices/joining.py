"""The other half of pairing: this computer joins the main one with the code on its screen."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, replace

from aos.app.devices.agent import Client, TurnedAway, Unreachable
from aos.app.devices.book import About, BookError, DeviceBook, Peer
from aos.app.devices.envelope import PAIR, Refused, check, parse, reply_to, seal
from aos.app.devices.keys import Identity
from aos.app.devices.pairing import ALPHABET, CODE_CHARS, cleaned, main_computer, request_body

PAIR_S = 15.0
BAD_ADDRESS = (
    "Type the address shown on the main computer, like 100.101.102.103:8431. Only Tailscale "
    "addresses are used."
)
BAD_CODE = f"The code has {CODE_CHARS} letters and digits."
NOT_ACCEPTED = (
    "The main computer did not accept that. The code may be wrong, used or over (it lasts five "
    "minutes), or the two clocks differ by more than a minute. Ask it for a new code."
)
NOT_THERE = (
    "Nothing answered at that address. Check that Tailscale is connected on both computers and "
    "that the main one still shows a code."
)
FALSE_ANSWER = "What answered did not prove that it knows the code, so nothing was paired."


def read_address(typed: str, port: int, allowed: Callable[[str], bool]) -> tuple[str, int]:
    said = typed.strip().removeprefix("http://").rstrip("/")
    host, given = said, ""
    if said.startswith("["):
        host, _, given = said[1:].partition("]")
        given = given.removeprefix(":")
    elif said.count(":") == 1:
        host, _, given = said.partition(":")
    if given and not (given.isascii() and given.isdigit() and 1024 <= int(given) <= 65535):  # noqa: PLR2004
        raise BookError(BAD_ADDRESS)
    if not allowed(host):
        raise BookError(BAD_ADDRESS)
    return host, int(given) if given else port


@dataclass(frozen=True)
class Joining:
    identity: Identity
    book: DeviceBook
    client: Client
    about: About
    today: Callable[[], str] = str
    now: Callable[[], float] = time.time

    def join(self, address: str, port: int, code: str) -> Peer:
        typed = cleaned(code)
        if len(typed) != CODE_CHARS or set(typed) - set(ALPHABET):
            raise BookError(BAD_CODE)
        body, key = request_body(typed, self.identity.public, self.about)
        raw, nonce = seal(self.identity, "", PAIR, body, now=self.now)
        there = Peer(id="", public="", name="", address=address, port=port)
        try:
            answer = parse(self.client.post(there, PAIR, raw, PAIR_S))
            peer = main_computer(answer, key, self.identity.public)
            check(
                answer,
                peer.public,
                to=self.identity.id,
                purpose=reply_to(PAIR),
                re=nonce,
                now=self.now(),
            )
        except TurnedAway:
            raise BookError(NOT_ACCEPTED) from None
        except Unreachable:
            raise BookError(NOT_THERE) from None
        except Refused:
            raise BookError(FALSE_ANSWER) from None
        now = self.now()
        kept = replace(peer, address=address, port=port, paired_at=self.today(), last_seen=now)
        return self.book.add(kept)
