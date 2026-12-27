"""What the memory limits look at and may start again."""

from __future__ import annotations

from typing import TYPE_CHECKING

from aos.app.system.limits import Limits
from aos.common.workhold import HOLD
from aos.entrypoints.service.voice_process import VoiceProcess

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime


def limits_for(runtime: Runtime) -> Limits:
    voice, switch = runtime.voice_live, runtime.quit

    def quiet() -> bool:
        return not HOLD.shut and not HOLD.helpers() and not runtime.team.wiring.jobs.open()

    limits = Limits(quiet=quiet)
    if isinstance(voice, VoiceProcess):
        limits.voice_pid = lambda: voice.pid
        limits.voice_answers = voice.answers
        limits.restart_voice = voice.end_stuck
    if switch is not None:
        limits.restart_all = lambda: switch.restart("limits")
    return limits
