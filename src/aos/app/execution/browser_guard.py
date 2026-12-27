"""What the browser may reach and what it may type into. Pure rules, so they are tested directly.

Only http and https, only public addresses. A page on the open web must never reach this
computer (the app's own API listens on 127.0.0.1), the home network or the Tailscale network.
Every doubt is a refusal: a name that does not resolve, or resolves to even one private
address, is refused.
"""

from __future__ import annotations

import ipaddress
import re
import socket
import time
import unicodedata
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from urllib.parse import parse_qs, unquote_plus, urlsplit, urlunsplit

Address = ipaddress.IPv4Address | ipaddress.IPv6Address
Network = ipaddress.IPv4Network | ipaddress.IPv6Network
Resolver = Callable[[str, int], list[str]]

_SCHEMES = {"http": 80, "https": 443}
_PRIVATE_NAMES = ("localhost", "local", "internal", "lan", "home.arpa", "ts.net")
_EXTRA_BLOCKED = (
    ipaddress.ip_network("100.64.0.0/10"),  # carrier NAT, which Tailscale uses
    ipaddress.ip_network("fd7a:115c:a1e0::/48"),  # Tailscale over IPv6
    ipaddress.ip_network("64:ff9b:1::/48"),
    ipaddress.ip_network("fec0::/10"),  # the old site-local range, which Python calls global
)
_NAT64 = ipaddress.ip_network("64:ff9b::/96")
# A page asks for the same names over and over, and a missing one can take seconds to fail.
_KEEP_FOUND_S = 60.0
_KEEP_MISSING_S = 15.0
_KEPT_NAMES = 1000


class Refused(Exception):
    """This address is not for the browser; the message says why."""


class Unresolved(Refused):
    """The name does not exist or cannot be looked up: refused too, but nothing private was
    reached for, so it is not worth telling him about (YouTube probes such names)."""


def system_resolver(host: str, port: int) -> list[str]:
    found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return list(dict.fromkeys(str(item[4][0]) for item in found))


def _carried(address: Address) -> Address:
    """The IPv4 address inside the IPv6 forms that carry one, else the address itself."""
    if isinstance(address, ipaddress.IPv4Address):
        return address
    inner = address.ipv4_mapped or address.sixtofour
    if address.teredo is not None:
        inner = address.teredo[1]
    if address in _NAT64:
        inner = ipaddress.IPv4Address(int(address) & 0xFFFFFFFF)
    return address if inner is None else inner


def is_public(address: Address) -> bool:
    """True only for an ordinary internet address, looking inside IPv6 forms that carry IPv4."""
    address = _carried(address)
    if any(address.version == net.version and address in net for net in _EXTRA_BLOCKED):
        return False
    return address.is_global and not address.is_multicast and not address.is_reserved


@dataclass(frozen=True)
class AddressGuard:
    resolve: Resolver = system_resolver
    exceptions: frozenset[tuple[str, int]] = frozenset()
    """(host, port) pairs let through. For tests only: no setting and no input can fill it."""
    own: Callable[[], tuple[Network, ...]] = tuple
    """This computer's own internet addresses and its IPv6 home network: public, but his."""
    _known: dict[tuple[str, int], tuple[float, list[str]]] = field(
        default_factory=dict, compare=False, repr=False
    )
    """Recent lookups (empty list: it failed). What is kept is still checked every time."""

    def _lookup(self, name: str, port: int) -> list[str]:
        kept = self._known.get((name, port))
        if kept is None or kept[0] < time.monotonic():
            try:
                found = self.resolve(name, port)
            except (OSError, UnicodeError):
                found = []
            if len(self._known) >= _KEPT_NAMES:
                self._known.clear()
            keep = _KEEP_FOUND_S if found else _KEEP_MISSING_S
            kept = self._known[(name, port)] = (time.monotonic() + keep, found)
        return kept[1]

    def check_host(self, host: str, port: int) -> list[str]:
        """The addresses to connect to, every one of them public; else `Refused`."""
        name = host.strip().strip("[]").rstrip(".").lower()
        if not name:
            raise Refused("there is no host name in the address")
        if (name, port) in self.exceptions:
            return [name]
        if any(name == end or name.endswith(f".{end}") for end in _PRIVATE_NAMES):
            raise Refused(f"{name} is this computer or a private network, which is off limits")
        try:
            addresses = [str(ipaddress.ip_address(name))]
        except ValueError:
            addresses = self._lookup(name, port)
        if not addresses:
            raise Unresolved(f"{name} could not be looked up, so it is refused")
        for text in addresses:
            try:
                address = ipaddress.ip_address(text.split("%")[0])
            except ValueError as failure:
                raise Refused(f"{name} resolved to something unreadable") from failure
            if not is_public(address):
                raise Refused(
                    f"{name} is a private or local address ({address}), which is off limits"
                )
            inside = _carried(address)
            if any(inside.version == net.version and inside in net for net in self.own()):
                raise Refused(f"{name} is this computer or its own network, which is off limits")
        return addresses

    def check_url(self, url: str) -> None:
        try:
            parts = urlsplit(url.strip())
            port = parts.port
        except ValueError as failure:
            raise Refused("that is not a readable address") from failure
        scheme = parts.scheme.lower()
        if scheme not in _SCHEMES:
            raise Refused(f"only http and https addresses, not {scheme or 'this'}")
        self.check_host(parts.hostname or "", port or _SCHEMES[scheme])


MAX_WORDS = 200
"""Decoded characters of a search, or of an address's query: normal ones are far shorter."""
MAX_PATH = 300
MAX_HOST = 100


def long_address(inputs: Mapping[str, str]) -> bool:
    """Whether the address or search words are long enough to carry a piece of a file out."""
    if len(inputs.get("query", "")) > MAX_WORDS:
        return True
    url = (inputs.get("url") or inputs.get("target") or "").strip()
    try:
        parts = urlsplit(url if "://" in url else f"https://{url}")
    except ValueError:
        return True
    return (
        len(unquote_plus(parts.query + parts.fragment)) > MAX_WORDS
        or len(unquote_plus(parts.path)) > MAX_PATH
        or len(parts.netloc) > MAX_HOST
    )


def url_for_log(url: str) -> str:
    """The address without its query, fragment or user name; a YouTube video keeps its id."""
    try:
        parts = urlsplit(url.strip())
        host = parts.netloc.rsplit("@", 1)[-1]
    except ValueError:
        return "(unreadable address)"
    kept = ""
    if (parts.hostname or "").endswith("youtube.com") and parts.path == "/watch":
        values = parse_qs(parts.query)
        kept = "&".join(f"{k}={values[k][0]}" for k in ("v", "list") if k in values)
    if not parts.scheme or not host:  # "site.com/path?x=1" or "mailto:..."
        return url.partition("?")[0].partition("#")[0]
    return urlunsplit((parts.scheme, host, parts.path, kept, ""))


_URL = re.compile(r"(?:https?|wss?)://[^\s\"'<>)]+")


def clean_error(text: str, secrets: tuple[str, ...] = ()) -> str:
    """A browser library's error fit to record: one line, no query strings, nothing typed."""
    for secret in secrets:
        if secret:
            text = text.replace(secret, "(not logged)")
    lines = text.strip().splitlines()
    first = lines[0] if lines else ""
    return _URL.sub(lambda m: url_for_log(m.group(0)), first)[:300]


_SENSITIVE = re.compile(
    r"pass ?word|passwd|passcode|\bpass\b|\botp\b|one.?time|verification code|security code|"
    r"auth(?:entication|orisation|orization)? code|\b2fa\b|\bmfa\b|\bpin\b(?! ?code)|"
    r"card|\bcvv2?\b|\bcvc2?\b|\bcsc\b|\bcc (?:number|num|csc|exp|name)\b|expir|\biban\b|"
    r"account ?(?:number|no\b)|\bifsc\b|routing|sort ?code|\bswift\b|\bbank|\bupi\b|"
    r"\baadhaar\b|\baadhar\b|\bssn\b|\bpan (?:number|no)\b|secret|api ?key|\btoken\b"
)
_SENSITIVE_AUTOCOMPLETE = ("password", "one-time-code", "cc-", "transaction-")


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)
    return " ".join(re.sub(r"[_\-./\[\]:*]+", " ", text.lower()).split())


def sensitive_field(asked: str, facts: Mapping[str, str]) -> bool:
    """Whether this field takes a password, one-time code, card or bank detail."""
    if facts.get("type", "").lower() == "password":
        return True
    auto = facts.get("autocomplete", "").lower()
    if any(mark in auto for mark in _SENSITIVE_AUTOCOMPLETE):
        return True
    keys = ("name", "id", "aria", "placeholder", "label", "title")
    texts = (asked, *(facts.get(k, "") for k in keys))
    return any(_SENSITIVE.search(_plain(text)) for text in texts)
