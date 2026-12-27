"""A short, clear computer command in English or Hinglish, read without a model.

Only a whole message that is one plain order matches. Anything negated, asked as a question,
joined to something else, quoted or long returns None and goes the usual way.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

MAX_WORDS = 10
MAX_NAME_WORDS = 3
MAX_PLAY_WORDS = 8


@dataclass(frozen=True, slots=True)
class Command:
    tool: str
    inputs: dict[str, str]
    or_team: bool = False
    """When the app is not found or not running, the words go the usual way instead."""


SITES = {
    "youtube": "youtube.com",
    "gmail": "mail.google.com",
    "google": "google.com",
    "github": "github.com",
}
_LEADING = re.compile(r"^(?:(?:hey|ok|okay|please|pls|plz|zara|jara|now|abhi)\s+)+")
_TRAILING = re.compile(r"(?:\s+(?:please|pls|plz|na|yaar|ji|sir|now|abhi))+$")
_NEGATED = re.compile(r"\b(?:don'?t|do not|never|not|no|mat|nahi|nahin|without)\b")
_JOINED = re.compile(r"\b(?:and|aur|then|phir|with|after|before|when|if|because|to|for|about)\b")
_UNSAFE_CHARS = re.compile("[?\"\u201c\u201d\u2018`:;\n]|(?<!\\w)'|'(?!\\w)")
_NOT_A_NAME = frozenset(
    """a an my our his her their new the deal ticket issue pr pull request task file files report
    branch job bug discussion meeting account case loop gap door window tab all everything this
    that these those it them some any one of in on up is was be""".split()  # noqa: SIM905
)
_NOT_A_SONG = re.compile(
    r"^(?:it safe|along|a role|the role|a part|the part|with|down|dumb|fair|hard|games?\b)"
)
_DO = r"(?:\s+(?:karo|kar do|kardo|do|de|dijiye|kijiye))"
_THING = r"(?:music|song|video|gaana|gana|gaane|gane|playback|it)"
_DET = r"(?:(?:the|this|ye|yeh|isko|isse|usko)\s+)?"

_AFTER = r"(?: (?:chalao|bajao|lagao))?"
_SONG = r"(?: (?:gaana|gana|song))?"
_EXACT: tuple[tuple[str, str], ...] = tuple(
    ("|".join(patterns), action)
    for action, patterns in (
        (
            "pause",
            (
                rf"(?:pause|roko|rok{_DO})",
                rf"pause{_DO}",
                rf"pause {_DET}{_THING}",
                rf"stop {_DET}(?:music|song|video)",
                rf"{_DET}{_THING} (?:pause|roko|rok{_DO}|band{_DO}|pause{_DO}|roko do|rok do)",
            ),
        ),
        (
            "resume",
            (
                rf"resume(?: {_DET}{_THING})?|continue playing|play|play it",
                rf"{_DET}{_THING} (?:chalu{_DO}|resume{_DO}?)",
                rf"resume{_DO}|chalu{_DO}",
            ),
        ),
        (
            "next",
            (
                r"next (?:one|song|video|track|gaana|gana)|another(?: one| song)?",
                rf"skip(?: {_DET}{_THING}| this)?",
                r"play (?:another|the next)(?: one| song)?",
                rf"agla(?: (?:gaana|gana|song|wala|video))?{_AFTER}",
                rf"(?:dusra|doosra|koi aur){_SONG}{_AFTER}",
            ),
        ),
        (
            "previous",
            (r"previous (?:one|song|video|track)", rf"pichla{_SONG}{_AFTER}"),
        ),
    )
)
_VOLUME: tuple[tuple[str, str], ...] = (
    (rf"volume up|louder|(?:volume|awaaz|aawaz) (?:badhao|badha do|zyada{_DO}|tez{_DO})", "up"),
    (
        rf"volume down|quieter|(?:volume|awaaz|aawaz) (?:kam{_DO}|ghatao|dheere{_DO}|dheemi{_DO})",
        "down",
    ),
)
_CLOSE_IT = re.compile(
    rf"(?:close|band{_DO}) (?:it|this|that)|(?:isse|isko|ise|usko|ye|yeh) band{_DO}"
    rf"|close{_DO}|band{_DO}"
)
_ADDRESS = re.compile(r"[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:com|in|org|net|io|ai|co|dev|app)(?:/\S*)?")


def parse(text: str, *, playing: bool = False, name: str = "") -> Command | None:
    """`playing`: media was the last thing done, so a bare "next" means the next song.
    `name` is the assistant's own, which may lead the words."""
    said = _clean(text, name)
    if not said or len(said.split()) > MAX_WORDS or _NEGATED.search(said):
        return None
    if said == "next":
        return _control("next") if playing else None
    if found := _player(said):
        return found
    if _CLOSE_IT.fullmatch(said):
        return Command("desktop.window", {"app": "", "action": "close"}, or_team=True)
    if _JOINED.search(said):
        return None
    return _play(said) or _open(said) or _window(said)


def _clean(text: str, name: str) -> str:
    """One lower-case line without greetings and "please"; empty when it cannot be an order."""
    said = " ".join(text.strip().lower().replace("\u2019", "'").split())
    if "\n" in text.strip() or _UNSAFE_CHARS.search(said):
        return ""
    said = said.rstrip(".!। ")
    if name:
        said = re.sub(rf"^(?:(?:hey|ok|okay)\s+)?{re.escape(name.lower())}[, ]+", "", said)
    said = _TRAILING.sub("", _LEADING.sub("", said.replace(",", " ").strip()))
    return " ".join(said.split())


def _player(said: str) -> Command | None:
    """Pause, resume, skip, volume and mute: exact phrases only."""
    for pattern, action in _EXACT:
        if re.fullmatch(pattern, said):
            return _control(action)
    for pattern, value in _VOLUME:
        if re.fullmatch(pattern, said):
            return _control("volume", value)
    if said in ("mute", "mute it", "mute the music", "mute music", "unmute"):
        return _control("mute", "off" if said == "unmute" else "on")
    return None


def _control(action: str, value: str = "") -> Command:
    inputs = {"action": action, "value": value} if value else {"action": action}
    return Command("media.control", inputs)


def _object(said: str, before: str, after: str) -> str:
    """X from "<verb> X" or "X <verb>"; empty when it is neither."""
    found = re.fullmatch(rf"(?:{before}) (.+)", said) or re.fullmatch(rf"(.+?) (?:{after})", said)
    return found.group(1).strip() if found else ""


def _play(said: str) -> Command | None:
    wanted = _object(
        said,
        "play|chalao|bajao|lagao",
        rf"chalao|bajao|chala do|baja do|laga do|sunao|suna do|play{_DO}",
    )
    if not wanted or len(wanted.split()) > MAX_PLAY_WORDS or _NOT_A_SONG.match(wanted):
        return None
    wanted = re.sub(r"^(?:some|kuch|koi|me|mujhe)\s+", "", wanted)
    if wanted in ("music", "song", "songs", "gaana", "gana", "gaane", "gane", "something"):
        wanted = "hindi songs"
    kind = "playlist" if "playlist" in wanted.split() else "song"
    return Command("media.play", {"query": wanted, "kind": kind})


def _named(thing: str) -> str:
    """A short app or site name, or empty when it reads like a piece of work."""
    words = thing.removeprefix("the ").split()
    if not words or len(words) > MAX_NAME_WORDS or _NOT_A_NAME.intersection(words):
        return ""
    return " ".join(words)


def _open(said: str) -> Command | None:
    wanted = _named(
        _object(
            said,
            rf"open|launch|kholo|open{_DO}|khol do",
            rf"kholo|khol do|kholiye|open{_DO}",
        )
    )
    if not wanted:
        return None
    if wanted in SITES:
        return Command("browser.open", {"url": SITES[wanted]})
    if _ADDRESS.fullmatch(wanted):
        return Command("browser.open", {"url": wanted})
    return Command("desktop.open", {"app": wanted}, or_team=True)


def _window(said: str) -> Command | None:
    for action, before, after in (
        ("close", rf"close|quit|band{_DO}", rf"band{_DO}|close{_DO}|bandh{_DO}"),
        ("minimise", "minimise|minimize", rf"minimi[sz]e{_DO}"),
        ("maximise", "maximise|maximize", rf"maximi[sz]e{_DO}"),
    ):
        thing = _object(said, before, after)
        if not thing:
            continue
        if action == "close" and thing.removeprefix("the ") in ("tab", "browser"):
            return Command("browser.close", {})
        wanted = _named(thing)
        if not wanted:
            return None
        return Command("desktop.window", {"app": wanted, "action": action}, or_team=True)
    return None
