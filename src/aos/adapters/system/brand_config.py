"""One narrow change to config.toml: turning a brand's `youtube` flag on or off.

The file is his, hand-written and commented, so it is never re-serialised: only the one
`youtube = ...` line inside that brand's `[[marketing.brands]]` block is rewritten (its comment
kept), or added under the brand's key line when it is missing. Written through a temporary
file, so a crash never leaves half a config.
"""

from __future__ import annotations

import re
from pathlib import Path

_HEADER = re.compile(r"^\s*\[")
_BRANDS = re.compile(r"^\s*\[\[\s*marketing\.brands\s*\]\]")
_KEY = re.compile(r"""^\s*key\s*=\s*["']([^"']*)["']""")
_FLAG = re.compile(r"^(\s*youtube\s*=\s*)(true|false)(.*)$")


def set_youtube(path: Path, brand: str, *, on: bool) -> bool:
    """Set the flag for this brand; True when the file changed. A brand not in it: False."""
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    block = _block_of(lines, brand)
    if block is None:
        return False
    start, end = block
    value = "true" if on else "false"
    for index in range(start, end):
        found = _FLAG.match(lines[index].rstrip("\r\n"))
        if found:
            if found.group(2) == value:
                return False
            ending = lines[index][len(lines[index].rstrip("\r\n")) :]
            lines[index] = f"{found.group(1)}{value}{found.group(3)}{ending or chr(10)}"
            break
    else:
        key_line = next(i for i in range(start, end) if _KEY.match(lines[i]))
        lines.insert(key_line + 1, f"youtube = {value}\n")
    temp = path.with_suffix(".toml.tmp")
    temp.write_text("".join(lines), encoding="utf-8")
    temp.replace(path)
    return True


def _block_of(lines: list[str], brand: str) -> tuple[int, int] | None:
    """[start, end) of the brands block whose key is this brand."""
    index = 0
    while index < len(lines):
        if not _BRANDS.match(lines[index]):
            index += 1
            continue
        start, index = index, index + 1
        while index < len(lines) and not _HEADER.match(lines[index]):
            index += 1
        keys = [m.group(1) for line in lines[start:index] if (m := _KEY.match(line))]
        if keys and keys[0] == brand:
            return start, index
    return None
