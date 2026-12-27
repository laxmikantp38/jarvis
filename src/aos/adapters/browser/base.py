"""What every browser and media tool shares: run on the browser's thread, and report honestly."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from aos.adapters.browser.reading import Blocked
from aos.adapters.browser.session import BrowserSession, BrowserTimeout, NoBrowser, NoWindow
from aos.app.execution.browser_guard import AddressGuard, Refused, clean_error, url_for_log
from aos.ports.execution import ToolResult

DONE, UNVERIFIED, FAILED = "done", "unverified", "failed"
RUN_TIMEOUT_S = 60.0
OFF = "browser control is switched off ([browser] enabled = false)"


def fail(error: str, stage: str, **outputs: str) -> ToolResult:
    return ToolResult(ok=False, error=error, stage=stage, outputs={"status": FAILED, **outputs})


def answer(status: str, landed: str = "", **outputs: str) -> ToolResult:
    kept = {key: value for key, value in outputs.items() if value}
    return ToolResult(
        ok=True,
        outputs={"status": status, **kept},
        landed=(landed,) if landed and status == DONE else (),
    )


def address_of(page: Any) -> str:
    return url_for_log(str(page.url))


@dataclass(frozen=True)
class BrowserTool:
    session: BrowserSession
    guard: AddressGuard
    enabled: bool = True

    name = ""
    opens = False
    """Whether a call may start the window."""
    timeout = RUN_TIMEOUT_S

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        if not self.enabled:
            return fail(OFF, "switched_off")
        early = self.check(inputs)
        if early is not None:
            return early
        try:
            return self.session.run(self._job(inputs), self.timeout, opens=self.opens)
        except NoWindow:
            return fail("the browser is not open; open a page or play something first", "not_open")
        except NoBrowser as missing:
            return fail(str(missing), "no_browser")
        except BrowserTimeout as slow:
            return fail(str(slow), "timeout")
        except Blocked as wall:
            return fail(str(wall), "blocked", blocked=wall.kind)
        except Refused as why:
            return fail(str(why), "address")
        except Exception as failure:
            return fail(clean_error(str(failure), self.secrets(inputs)), "browser")

    def _job(self, inputs: Mapping[str, str]) -> Callable[[Any], ToolResult]:
        def job(browsing: Any) -> ToolResult:
            browsing.clear_notes()
            before = set(browsing.refusals())
            try:
                result = self.run(browsing, inputs)
            except Exception as failure:
                new = [r for r in browsing.refusals() if r not in before]
                if new and not isinstance(failure, (Blocked, Refused)):
                    raise Refused("; ".join(new)) from failure  # the real reason it broke
                raise
            notes = [r for r in browsing.refusals() if r not in before]
            if notes and result.ok:
                result.outputs["refused"] = "; ".join(notes[:5])
            return result

        return job

    def check(self, inputs: Mapping[str, str]) -> ToolResult | None:
        """What can be refused before a window is touched."""
        return None

    def secrets(self, inputs: Mapping[str, str]) -> tuple[str, ...]:
        """Input values that must not appear in an error."""
        return ()

    def run(self, browsing: Any, inputs: Mapping[str, str]) -> ToolResult:
        raise NotImplementedError
