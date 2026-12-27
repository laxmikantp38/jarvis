"""The computers paired with this one, in a small file: public keys and names, never a secret.

A file that cannot be read stops everything until he deals with it; it is never replaced by an
empty one, which would look like nothing was ever paired.
"""

from __future__ import annotations

import json
import logging
import os
import re
import secrets
import threading
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any

from aos.app.devices.keys import PUBLIC, id_of

log = logging.getLogger(__name__)

FILE = "devices.json"
HERE = "here"
MAX_PEERS = 10
MAX_ALIASES = 6
MAX_CAPABILITIES = 12
NAME_CHARS = 40
SEEN_EVERY_S = 60.0
_NAME = re.compile(r"[\w][\w .'\-]{0,39}")
_LEADING = re.compile(r"^(?:(?:my|the|our|mera|mere|meri|apna|apne)\s+)+")
RESERVED = frozenset({"here", "this", "it", "this computer", "this pc", "this laptop", "this mac"})
DAMAGED = "The list of paired computers cannot be read, so no other computer is reached."


class BookError(ValueError):
    """Said to the owner as it is."""


def plain(name: str) -> str:
    """How names are compared: lower case, without "my", dashes as spaces."""
    said = " ".join(re.sub(r"[\-_]+", " ", name.lower().replace("\u2019", "'")).split())
    return _LEADING.sub("", said).strip(" .,!")


def short(value: object, limit: int = NAME_CHARS) -> str:
    """Text from another computer, made safe to show: one line, printable, cut."""
    kept = "".join(c if c.isprintable() else " " for c in str(value))
    return " ".join(kept.split())[:limit]


@dataclass(frozen=True, slots=True)
class Peer:
    id: str
    public: str
    name: str
    host: str = ""
    os: str = ""
    capabilities: tuple[str, ...] = ()
    aliases: tuple[str, ...] = ()
    address: str = ""
    port: int = 0
    paired_at: str = ""
    last_seen: float = 0.0

    def called(self) -> set[str]:
        return {plain(n) for n in (self.name, self.host, *self.aliases) if n}


@dataclass(frozen=True, slots=True)
class About:
    """What a computer says of itself."""

    host: str
    os: str
    capabilities: tuple[str, ...]
    port: int

    def as_json(self) -> dict[str, Any]:
        return {**asdict(self), "capabilities": list(self.capabilities)}

    @classmethod
    def read(cls, raw: object) -> About:
        given: Mapping[str, Any] = raw if isinstance(raw, dict) else {}
        listed = given.get("capabilities")
        rows = listed[:MAX_CAPABILITIES] if isinstance(listed, list) else []
        port = given.get("port")
        system = short(given.get("os", ""), 10)
        return cls(
            host=short(given.get("host", "")) or "computer",
            os=system if system in ("windows", "mac", "linux") else "",
            capabilities=tuple(short(r, 60) for r in rows),
            port=port if type(port) is int and 1024 <= port <= 65535 else 0,  # noqa: PLR2004
        )


class DeviceBook:
    def __init__(self, path: Path, host: str) -> None:
        self.path = path
        self.host = host
        self.problem = ""
        self.me = ""
        """This computer's id once it has a key: a lost key is noticed, not silently replaced."""
        self.name = host
        self.aliases: tuple[str, ...] = ()
        self._peers: dict[str, Peer] = {}
        self._saved_seen: dict[str, float] = {}
        self._lock = threading.RLock()
        self._load()

    def peers(self) -> list[Peer]:
        with self._lock:
            return [] if self.problem else list(self._peers.values())

    def get(self, ident: str) -> Peer | None:
        with self._lock:
            return None if self.problem else self._peers.get(ident)

    def called(self) -> set[str]:
        return {plain(n) for n in (self.name, self.host, *self.aliases) if n}

    # --- changes ------------------------------------------------------------------------------

    def set_me(self, ident: str) -> None:
        with self._lock:
            self._usable()
            self.me = ident
            self._save()

    def add(self, peer: Peer) -> Peer:
        """A new pairing. The same computer again replaces its entry and keeps his names for it."""
        with self._lock:
            self._usable()
            known = self._peers.get(peer.id)
            if known is None and len(self._peers) >= MAX_PEERS:
                msg = f"At most {MAX_PEERS} computers can be paired."
                raise BookError(msg)
            if known is not None:
                peer = replace(peer, name=known.name, aliases=known.aliases)
            else:
                name = self._free_name(peer.name or peer.host)
                spare = tuple(a for a in peer.aliases if a not in self._used())
                peer = replace(peer, name=name, aliases=spare)
            self._peers[peer.id] = peer
            try:
                self._save()
            except BookError:  # not kept, so not trusted either
                self._peers.pop(peer.id)
                if known is not None:
                    self._peers[known.id] = known
                raise
            return peer

    def remove(self, ident: str) -> Peer:
        with self._lock:
            self._usable()
            gone = self._peers.pop(ident, None)
            if gone is None:
                raise BookError("That computer is not paired.")
            try:
                self._save()
            except BookError:  # its key stops now all the same; say that a restart undoes it
                msg = f"{gone.name} is cut off, but the list could not be saved. Remove it again."
                self._peers[gone.id] = replace(gone, public="")
                raise BookError(msg) from None
            return gone

    def call_it(self, ident: str, name: str, aliases: list[str]) -> None:
        """His name and other names for a computer (`here` for this one); each is used once."""
        name = " ".join(name.split())
        others = list(dict.fromkeys(a for raw in aliases if (a := plain(raw))))
        if len(others) > MAX_ALIASES:
            msg = f"At most {MAX_ALIASES} other names."
            raise BookError(msg)
        with self._lock:
            self._usable()
            if ident != HERE and ident not in self._peers:
                raise BookError("That computer is not paired.")
            for word in (name, *others):
                self._check_name(ident, word)
            if ident == HERE:
                self.name, self.aliases = name, tuple(others)
            else:
                kept = self._peers[ident]
                self._peers[ident] = replace(kept, name=name, aliases=tuple(others))
            self._save()

    def seen(self, ident: str, at: float, address: str, about: About | None = None) -> None:
        """Heard from it. Written down at most once a minute, or when something changed."""
        with self._lock:
            peer = self._peers.get(ident)
            if peer is None:
                return
            fresh = replace(peer, last_seen=at, address=address or peer.address)
            if about is not None:
                fresh = replace(
                    fresh,
                    host=about.host,
                    os=about.os,
                    capabilities=about.capabilities,
                    port=about.port or peer.port,
                )
            self._peers[ident] = fresh
            changed = replace(fresh, last_seen=0) != replace(peer, last_seen=0)
            if changed or at - self._saved_seen.get(ident, 0.0) >= SEEN_EVERY_S:
                self._saved_seen[ident] = at
                try:
                    self._save()
                except BookError:
                    log.warning("could not note when a computer was last seen")

    # --- inside -------------------------------------------------------------------------------

    def _usable(self) -> None:
        if self.problem:
            raise BookError(self.problem)

    def _check_name(self, ident: str, word: str) -> None:
        if not _NAME.fullmatch(word):
            msg = f"A name is 1 to {NAME_CHARS} letters, digits, spaces or dashes: {word[:40]!r}"
            raise BookError(msg)
        said = plain(word)
        if not said or said in RESERVED:
            msg = f'"{word}" cannot be a computer\'s name.'
            raise BookError(msg)
        taken = [p.name for p in self._peers.values() if p.id != ident and said in p.called()]
        if ident != HERE and said in self.called():
            taken.append(self.name)
        if taken:
            msg = f'"{word}" is already the name of {taken[0]}.'
            raise BookError(msg)

    def _used(self) -> set[str]:
        return self.called().union(*(p.called() for p in self._peers.values()))

    def _free_name(self, wanted: str) -> str:
        cleaned = " ".join(re.sub(r"[^\w .'\-]", " ", wanted).split())[: NAME_CHARS - 4]
        base = cleaned if _NAME.fullmatch(cleaned) else "computer"
        name, number = base, 2
        while plain(name) in self._used() | RESERVED:
            name, number = f"{base} {number}", number + 1
        return name

    def _load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            self.me = str(raw["me"])
            self.name = str(raw["name"]) or self.host
            self.aliases = tuple(str(a) for a in raw["aliases"])
            for row in raw["peers"]:
                peer = _peer(row)
                self._peers[peer.id] = peer
        except FileNotFoundError:
            return
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            log.warning("could not read %s", self.path, exc_info=True)
            self._peers = {}
            self.problem = f"{DAMAGED} The file is {self.path}."

    def _save(self) -> None:
        body = {
            "me": self.me,
            "name": self.name,
            "aliases": list(self.aliases),
            "peers": [asdict(p) for p in self._peers.values()],
        }
        try:
            write_whole(self.path, json.dumps(body, ensure_ascii=False, indent=1))
        except OSError:
            log.warning("could not save %s", self.path, exc_info=True)
            raise BookError("The list of computers could not be saved.") from None


def write_whole(path: Path, text: str, *, replace_file: Callable[..., None] = os.replace) -> None:
    """Beside the file, onto the disk, then swapped in: never half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(f"{path.name}.{secrets.token_hex(4)}.part")
    try:
        with part.open("w", encoding="utf-8") as out:
            out.write(text)
            out.flush()
            os.fsync(out.fileno())
        replace_file(part, path)
    finally:
        part.unlink(missing_ok=True)


def _peer(row: Mapping[str, Any]) -> Peer:
    public = str(row["public"])
    if not PUBLIC.fullmatch(public) or id_of(public) != row["id"]:
        raise ValueError("an entry's key does not match its id")
    return Peer(
        id=str(row["id"]),
        public=public,
        name=str(row["name"]),
        host=str(row["host"]),
        os=str(row["os"]),
        capabilities=tuple(str(c) for c in row["capabilities"]),
        aliases=tuple(str(a) for a in row["aliases"]),
        address=str(row["address"]),
        port=int(row["port"]),
        paired_at=str(row["paired_at"]),
        last_seen=float(row["last_seen"]),
    )
