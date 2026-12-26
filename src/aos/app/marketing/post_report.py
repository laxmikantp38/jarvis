"""The final report he gets on Telegram after a post goes out (or does not).

Per platform: published with its link, or failed with the honest reason and what happens
next. A partial result offers Retry, which sends only the platforms that failed (publishing's
idempotency never sends a published one again). A story's report repeats the link on its own
line, because the link sticker is added by hand in the Instagram app.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from aos.app.execution.approval_context import running_approval
from aos.app.marketing.post_card import POST, Rows
from aos.app.marketing.studio import Studio
from aos.domain.marketing.asset import AssetStatus
from aos.ports.execution import ToolResult

Send = Callable[[str, Rows], None]
"""(text, button rows) to his phone."""


def report_text(lines: list[str], *, story_link: str = "") -> str:
    """The publish results, one line each, with what happens next for anything not live."""
    failed = [line for line in lines if ": failed" in line]
    waiting = [line for line in lines if ": scheduled" in line]
    out = ["Post report:", *lines]
    if failed:
        out.append("Next: tap Retry to send only the failed platform(s) again; the rest stay.")
    if waiting:
        out.append("Scheduled posts go out at their time; reply 'slot <asset id> pick' to move.")
    if story_link and not failed:
        out += ["Link sticker: add it by hand in the Instagram app now. The link:", story_link]
    return "\n".join(out)


def retry_rows(approval_id: str) -> Rows:
    return ((("Retry failed", f"{POST} {approval_id} retry"),),)


@dataclass(frozen=True)
class ReportingPublish:
    """The publish tool, plus the report to his phone, and no publish of a rejected post."""

    inner: object
    studio: Studio
    send: Send

    @property
    def name(self) -> str:
        return str(getattr(self.inner, "name", "marketing.publish"))

    def invoke(self, inputs: Mapping[str, str]) -> ToolResult:
        asset = self.studio.assets.get(inputs.get("asset_id", "").strip())
        if asset is not None and asset.status is AssetStatus.REJECTED:
            return ToolResult(
                ok=False, error=f"{asset.id} was rejected; it never publishes", stage="studio"
            )
        result: ToolResult = self.inner.invoke(dict(inputs))  # type: ignore[attr-defined]
        lines = [line for line in result.outputs.get("results", "").splitlines() if line]
        if not lines and result.error:
            lines = [f"failed: {result.error}"]
        if lines:
            approval = running_approval()
            story = asset.link if asset is not None and asset.is_story else ""
            failed = any(": failed" in line for line in lines)
            rows = retry_rows(approval.id) if approval is not None and failed else ()
            self.send(report_text(lines, story_link=story), rows)
        return result
