"""Which names start a command runner: a shell, a script, an interpreter or an installer.

Opening Notepad, a document or a link needs no approval; anything that could run commands of
someone else's choosing does. Names are judged as Windows, macOS and Linux would read them:
without quotes, folders, case or a known program ending.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping

from aos.app.execution.approval_context import may_carry_data
from aos.app.execution.desktop_match import is_risky_click

_ENDINGS = (
    # programs, scripts, installers, shortcuts and settings that run or change something
    "exe com bat cmd pif scr cpl msc lnk url appref-ms application gadget scf jar jnlp hta chm "
    "ps1 psm1 psd1 ps1xml psc1 vbs vbe vb js jse mjs cjs ws wsf wsh wsc sct reg inf ppkg xll "
    "msi msp mst msix msixbundle appx appxbundle appinstaller settingcontent-ms library-ms "
    "iso img vhd vhdx diagcab rdp py pyw pyz pyc rb pl php "
    "sh bash zsh fish ksh csh command tool app pkg mpkg dmg workflow scpt scptd applescript "
    "desktop appimage run deb rpm flatpakref snap"
)
PROGRAM_ENDINGS = frozenset(f".{e}" for e in _ENDINGS.split())
_STRIPPED = (".exe", ".com", ".app")

# Anywhere in a name: "Windows PowerShell", "Git Bash", "gnome-terminal", "python3.12".
_RUNNERS = re.compile(
    r"\b(?:\w*power ?shell\w*|pwsh\w*|cmd|command (?:line|interpreter)|prompt|\w*terminal\w*|"
    r"mintty|cmder|conemu\w*|conhost|openconsole|alacritty|wezterm\w*|xterm|uxterm|konsole|"
    r"iterm\w*|ghostty|putty|bash|zsh|tcsh|nushell|busybox|wsl\w*|ubuntu\w*|debian\w*|kali\w*|"
    r"cygwin\w*|msys\w*|mingw\w*|wscript|cscript|script host|mshta|rundll32|regsvr32|regasm|"
    r"regsvcs|installutil|msbuild|msiexec|odbcconf|cmstp|wmic|forfiles|bitsadmin|certutil|"
    r"schtasks|psexec\w*|regedit|regedt32|registry editor|mmc|python\w*|pyw|ipython\w*|nodejs|"
    r"deno|npm|npx|pnpm|perl\w*|ruby\w*|php\w*|javaw|jshell|osascript|script editor|automator|"
    r"\w*installer|\w*setup|uninstall\w*|winget|choco\w*|runas|sudo|doas|shutdown|logoff|"
    r"diskpart)\b"
)
# Only as the whole name: too short or too common to look for inside one.
# fmt: off
_WHOLE = frozenset(
    {
        "sh", "ksh", "csh", "dash", "fish", "nu", "su", "ssh", "wt", "py", "node", "bun", "yarn",
        "irb", "lua", "java", "at", "sc", "reg", "run", "start", "env", "install", "scoop", "brew",
        "apt", "dpkg", "format", "warp", "hyper", "tabby", "kitty", "idle",
    }
)
# fmt: on
_VERSION = re.compile(r"(?<=[a-z])[\d .]+$")
# Not runners themselves, but what is typed or pressed in them can start a program.
# fmt: off
_COMMAND_BOXES = frozenset(
    {
        "explorer", "file explorer", "windows explorer", "run box", "run dialog", "run dialogue",
        "taskmgr", "task manager", "start menu", "search", "searchhost", "searchapp", "searchui",
        "startmenuexperiencehost", "shellexperiencehost", "spotlight", "alfred", "raycast",
        "krunner", "ulauncher", "rofi",
    }
)
# fmt: on
_INVISIBLE = re.compile("[\u00ad\u200b-\u200f\u202a-\u202e\u2060\ufeff]")
_QUOTES = re.compile("[\"'`^\u2018\u2019\u201c\u201d]")
_WORDS = re.compile(r"[a-z0-9]+")


def _plain(text: str) -> str:
    text = _INVISIBLE.sub("", unicodedata.normalize("NFKC", text))
    return _QUOTES.sub("", text).strip().rstrip(". \\/").lower()


def _last(text: str) -> str:
    return re.split(r"[\\/]", text)[-1]


def has_program_ending(target: str) -> bool:
    """A file that runs when it is opened, also behind a stream name (`x.bat::$DATA`)."""
    pieces = [p.rstrip(". ") for p in _last(_plain(target)).split(":")]
    return any(p[p.rfind(".") :] in PROGRAM_ENDINGS for p in pieces if "." in p)


def runs_commands(name: str) -> bool:
    """Whether an app or process of this name is a shell, script host, interpreter or installer."""
    leaf = _last(_plain(name)).split(":")[-1]
    for ending in _STRIPPED:
        leaf = leaf.removesuffix(ending)
    words = " ".join(_WORDS.findall(leaf))
    return bool(_RUNNERS.search(words)) or _VERSION.sub("", words) in _WHOLE


def takes_commands(name: str) -> bool:
    """Whether typing or clicking in this app can start a program: also Explorer and Run."""
    leaf = _last(_plain(name)).removesuffix(".exe")
    return runs_commands(name) or " ".join(_WORDS.findall(leaf)) in _COMMAND_BOXES


def is_path(target: str) -> bool:
    return any(mark in target for mark in ("/", "\\", ":"))


def is_web(target: str) -> bool:
    return target.strip().lower().startswith(("http://", "https://"))


# --- `raises` for the catalogue --------------------------------------------------------------


def is_risky_open(inputs: Mapping[str, str]) -> bool:
    """`system.open`: with arguments, or a program, script, shell or installer."""
    target = inputs.get("target", "")
    if inputs.get("args", "").strip():
        return True
    if is_web(target):
        return may_carry_data(inputs)
    if "%" in target or has_program_ending(target):
        return True
    return not is_path(target) and runs_commands(target)


def is_risky_app(inputs: Mapping[str, str]) -> bool:
    """`desktop.open`: a terminal, script host, interpreter or installer by name."""
    return runs_commands(inputs.get("app", ""))


def is_risky_typing(inputs: Mapping[str, str]) -> bool:
    """`desktop.type`: into something that runs commands."""
    return takes_commands(inputs.get("app", ""))


def is_risky_press(inputs: Mapping[str, str]) -> bool:
    """`desktop.click`: there too, or on a control that sends, pays, deletes or the like."""
    return is_risky_typing(inputs) or is_risky_click(inputs)
