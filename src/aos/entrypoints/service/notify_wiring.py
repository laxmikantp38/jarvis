"""Where the team's messages go: back to where he asked, and approvals to wherever reaches him."""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

from aos.domain.scheduling.trigger import NotificationClass
from aos.ports.channel import Channel, OutboundMessage


class TeamNotify:
    """Work asked for in the local interface is shown there, so it is not echoed to his phone.

    An approval goes to the phone whatever its origin, because the point is that he can answer
    it from anywhere. Only an approval message carries ids, and so only it gets buttons.
    """

    def __init__(self, channels: list[Channel]) -> None:
        self._channels = channels

    def __call__(self, origin: str, text: str, files: tuple[str, ...]) -> None:
        if origin == "local-ui":
            return
        self._send(origin, text, files, (), urgent=origin == "approval")

    def approval(self, text: str, ids: tuple[str, ...], files: tuple[str, ...]) -> None:
        self._send("approval", text, files, ids, urgent=True)

    def reply(self, origin: str, text: str, files: tuple[str, ...], job_id: str) -> None:
        """A top-level job's final reply: like any result, plus good / poor buttons for the job."""
        if origin == "local-ui":
            return
        self._send(origin, text, files, (), urgent=origin == "approval", feedback=job_id)

    def _send(  # noqa: PLR0913 - one message's facts
        self,
        origin: str,
        text: str,
        files: tuple[str, ...],
        ids: tuple[str, ...],
        *,
        urgent: bool,
        feedback: str = "",
    ) -> None:
        real = [c for c in self._channels if c.reaches_a_real_person]
        named = [c for c in self._channels if c.name == origin]
        for channel in named or real[:1] or self._channels[-1:]:
            channel.send(
                OutboundMessage(
                    dedupe_key=f"team:{uuid4().hex}",
                    title="",
                    body=text,
                    notification_class=NotificationClass.NORMAL,
                    urgent=urgent,
                    approvals=ids,
                    feedback=feedback,
                )
            )
            sender = getattr(channel, "send_file", None)
            for file in files[:4]:
                if sender is not None:
                    sender(Path(file), "")
