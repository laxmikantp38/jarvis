"""Mode and the briefing, from wherever he is.

Written to be heard rather than read. Nothing here ends in "check the screen",
because in the car there is no screen to check (FR-60).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import time

from aos.app.briefing.commute import CommuteBriefing
from aos.app.context.modes import Modes
from aos.domain.context.mode import Mode, boundaries_for, suppressed_in

OFFICE_ARRIVAL = time(10, 30)


@dataclass(frozen=True, slots=True)
class CommuteCommands:
    modes: Modes
    briefing: CommuteBriefing

    def mode(self, raw: str = "mode") -> str:
        """`mode` reports; `mode work` overrides; `mode auto` hands it back."""
        argument = raw.removeprefix("mode").strip().lower()

        if not argument:
            return self._report()
        if argument in {"auto", "clear", "reset"}:
            return f"Back to inferring it. Right now: {self.modes.clear().describe()}"

        try:
            chosen = Mode(argument)
        except ValueError:
            names = ", ".join(m.value for m in Mode)
            return f"I know these modes: {names}, or 'auto'."

        context = self.modes.override(chosen)
        held = suppressed_in(chosen)
        note = f" I will hold back {', '.join(sorted(held))}." if held else ""
        return f"{context.describe()}.{note}"

    def brief(self, raw: str = "") -> str:
        arriving = _arrival_in(raw)
        briefing = self.briefing.compose(arriving)
        if not briefing.fits_the_drive:
            # Said rather than silently truncated: a briefing that overruns the
            # drive is a real defect, not a cosmetic one.
            return briefing.text + f"\n\n(That ran to {briefing.spoken_seconds} seconds.)"
        return briefing.text

    def today_shape(self, _: str = "") -> str:
        local = self.modes.now().astimezone(self.modes.zone)
        lines = [
            f"{boundary.at:%H:%M}  {boundary.mode.value}"
            for boundary in boundaries_for(local.date())
        ]
        return f"How {local:%A} is read:\n" + "\n".join(f"  {line}" for line in lines)

    def _report(self) -> str:
        context = self.modes.current()
        if context.is_overridden:
            return f"{context.describe()}. Inferred would be {context.inferred.value}."
        return context.describe()


def _arrival_in(raw: str) -> time | None:
    """`brief 10:30` says when he arrives; bare `brief` assumes the office."""
    argument = raw.removeprefix("brief").removeprefix("ing").strip()
    if not argument:
        return OFFICE_ARRIVAL
    try:
        return time.fromisoformat(argument)
    except ValueError:
        return OFFICE_ARRIVAL
