"""How names are said: a word list applied to the text before any speech engine sees it.

`GHUMR` is read letter by letter by an engine that does not know it, so the list swaps in
a spelling it says properly. Replacement is whole-word and case-insensitive, and chosen per
sentence: a sentence written in Devanagari takes the Hindi spelling, anything else the English.
"""

from __future__ import annotations

import re

DEVANAGARI = re.compile("[ऀ-ॿ]")
SENTENCE = re.compile("(?<=[.!?।॥])(\\s+)|(\n+)")
MAX_WORDS = 50
MAX_WORD, MAX_SAID = 40, 60

type Table = dict[str, dict[str, str]]
"""word -> {"en": spelling for English sentences, "hi": spelling for Hindi sentences}."""


def seeded() -> Table:
    return {
        "GHUMR": {"en": "Ghoomar", "hi": "घूमर"},
        "Railzy": {"en": "Rail-zee"},
    }


def check(table: object) -> Table:
    """The table as stored, or a ValueError that says what is wrong with it."""
    if not isinstance(table, dict):
        msg = "the pronunciation list must be a mapping of words"
        raise ValueError(msg)
    if len(table) > MAX_WORDS:
        msg = f"at most {MAX_WORDS} words in the pronunciation list"
        raise ValueError(msg)
    clean: Table = {}
    for word, said in table.items():
        name = str(word).strip()
        if not name or len(name) > MAX_WORD or not isinstance(said, dict):
            msg = f"{word!r} is not a usable pronunciation entry"
            raise ValueError(msg)
        spellings = {
            lang: str(v).strip()
            for lang, v in said.items()
            if lang in ("en", "hi") and str(v).strip()
        }
        if not spellings or any(len(v) > MAX_SAID for v in spellings.values()):
            msg = f"{name!r} needs a spelling of at most {MAX_SAID} characters"
            raise ValueError(msg)
        clean[name] = spellings
    return clean


def apply(text: str, table: Table) -> str:
    """The text with each listed word swapped for how it should be said."""
    if not table:
        return text
    pieces = re.split(r"((?<=[.!?।॥])\s+|\n+)", text)
    return "".join(piece if i % 2 else _sentence(piece, table) for i, piece in enumerate(pieces))


def _sentence(sentence: str, table: Table) -> str:
    lang = "hi" if DEVANAGARI.search(sentence) else "en"
    for word, said in table.items():
        spelling = said.get(lang) or said.get("en") or said.get("hi")
        if spelling:
            pattern = re.compile(rf"(?<!\w){re.escape(word)}(?!\w)", re.IGNORECASE)
            sentence = pattern.sub(spelling.replace("\\", "\\\\"), sentence)
    return sentence
