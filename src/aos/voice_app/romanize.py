"""A rough Devanagari-to-Latin spelling, so a name Whisper writes in Hindi still matches.

Only for comparing a heard word with a configured (Latin) name: "मोहन" reads as "mohan",
"मोना" as "mona". It is a plain letter table with the usual inherent-"a" rule (dropped at the
end of a word and before a virama), not a full transliteration, and it knows no names.
"""

from __future__ import annotations

CONSONANTS = {
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n",
    "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "n",
    "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n",
    "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
    "प": "p", "फ": "f", "ब": "b", "भ": "bh", "म": "m",
    "य": "y", "र": "r", "ल": "l", "व": "v", "श": "sh",
    "ष": "sh", "स": "s", "ह": "h",
}  # fmt: skip
"""A nukta (as in a borrowed "z") is dropped first, so its consonant reads as the plain one."""
VOWELS = {
    "अ": "a", "आ": "a", "इ": "i", "ई": "i", "उ": "u", "ऊ": "u",
    "ऋ": "ri", "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au", "ऑ": "o",
}  # fmt: skip
SIGNS = {
    "ा": "a", "ि": "i", "ी": "i", "ु": "u", "ू": "u", "ृ": "ri",
    "े": "e", "ै": "ai", "ो": "o", "ौ": "au", "ॉ": "o",
}  # fmt: skip
VIRAMA = "्"
NUKTA = "़"
NASALS = {"ँ": "n", "ं": "n"}
"""Chandrabindu and anusvara."""


def romanize(word: str) -> str:
    """The word in plain Latin letters when it has Devanagari in it; otherwise unchanged."""
    if not any("ऀ" <= c <= "ॿ" for c in word):
        return word
    out: list[str] = []
    chars = [c for c in word if c != NUKTA]
    for i, c in enumerate(chars):
        nxt = chars[i + 1] if i + 1 < len(chars) else ""
        if c in CONSONANTS:
            out.append(CONSONANTS[c])
            if nxt and nxt not in SIGNS and nxt != VIRAMA:
                out.append("a")  # the inherent vowel, except at the end of the word
        elif c in VOWELS:
            out.append(VOWELS[c])
        elif c in SIGNS:
            out.append(SIGNS[c])
        elif c in NASALS:
            out.append(NASALS[c])
        elif c != VIRAMA:
            out.append(c)
    return "".join(out)
