"""`telegram.send_file`: a file on this PC goes to the owner's Telegram, so he sees it on his phone.

A screenshot from system.screenshot, an image, a video, a PDF or a document. It goes from the
assistant's own account when `[telegram] sender = "account"` (which hands it to the bot when it
fails), otherwise from the bot.

Only a file inside the allowed places goes: the marketing data, the screenshots folder, the
desktop and the workspaces' folders. A `.env` file, anything of the keyring and the database
never go, whichever folder they are in, and nothing over 50 MB.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from aos.domain.execution.permission import Level
from aos.domain.execution.registry import ToolSpec
from aos.ports.channel import DeliveryResult
from aos.ports.execution import ToolResult

SEND_FILE = "telegram.send_file"
MAX_BYTES = 50 * 1024 * 1024
_DATABASE = (".db", ".sqlite", ".sqlite3", ".db-wal", ".db-shm", ".db-journal")

SPECS = (
    ToolSpec(
        SEND_FILE,
        "send a file on this PC (a screenshot, image, video, PDF or document) to the owner's "
        "Telegram",
        "the file appears in his Telegram chat",
        Level.OBSERVE,
        inputs=("path",),
        optional=("caption",),
        reads_untrusted_content=False,
        guidance=(
            "path: the full path of a file in the screenshots folder (system.screenshot gives "
            "it), the marketing data, the desktop or a workspace folder; at most 50 MB. "
            "caption: one short line he reads with it."
        ),
    ),
)

Send = Callable[[Path, str], DeliveryResult]
"""(file, caption) -> whether it went; on success `detail` is the Telegram message id."""


def refused(path: Path, places: tuple[Path, ...]) -> str | None:
    """Why `path` may not go to his Telegram, or None when it may."""
    name = path.name.lower()
    if name.startswith(".env"):
        return f"{path.name} holds secrets and is never sent"
    if any("keyring" in part.lower() or "keychain" in part.lower() for part in path.parts):
        return f"{path.name} belongs to the keyring and is never sent"
    if name.endswith(_DATABASE):
        return f"{path.name} is a database and is never sent"
    if not any(path.is_relative_to(place) for place in places):
        return (
            f"{path} is not in an allowed place (the screenshots folder, the marketing data, "
            "the desktop or a workspace folder)"
        )
    if not path.is_file():
        return f"{path} is not a file"
    if path.stat().st_size > MAX_BYTES:
        return f"{path.name} is over 50 MB"
    return None


@dataclass(frozen=True)
class SendFile:
    senders: tuple[Send, ...]
    """Tried in order until one delivers; empty when no Telegram channel is set up."""
    places: tuple[Path, ...]
    """The allowed folders, resolved."""

    @property
    def name(self) -> str:
        return SEND_FILE

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        raw = inputs.get("path", "").strip()
        if not raw or not Path(raw).expanduser().is_absolute():
            return _failed("path is the full path of the file", "inputs")
        path = Path(raw).expanduser().resolve()
        reason = refused(path, self.places)
        if reason is not None:
            return _failed(reason, "confinement")
        caption = inputs.get("caption", "").strip()
        why: list[str] = []
        for send in self.senders:
            result = send(path, caption)
            if result.delivered:
                sent = result.detail if result.detail and result.detail.isdigit() else ""
                return ToolResult(
                    ok=True,
                    outputs={"status": "done", "message_id": sent, "file": path.name},
                    landed=(f"{path.name} sent to his Telegram",),
                )
            why.append(result.detail or f"{result.channel} did not deliver it")
        return _failed("; ".join(why) or "no Telegram channel is set up", "send")


def _failed(reason: str, stage: str) -> ToolResult:
    return ToolResult(
        ok=False, error=reason, stage=stage, outputs={"status": "failed", "reason": reason}
    )
