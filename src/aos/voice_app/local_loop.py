"""The engine's wait for a wake with the local detector. Claps and `talk()` work without it."""

from __future__ import annotations

from typing import TYPE_CHECKING

from aos.voice_app import activity as mark
from aos.voice_app import arbiter, local_wake
from aos.voice_app.clap import ClapDetector
from aos.voice_app.keywords import Name
from aos.voice_app.local_wake import Capture
from aos.voice_app.look import State
from aos.voice_app.wake import CHIEF, Wake

if TYPE_CHECKING:
    from aos.voice_app.engine import Engine


async def wait_for_wake(engine: Engine) -> Wake | None:
    """None when muted or stopping. No audio goes anywhere from here."""
    settings = engine.parts.settings
    gate = engine.parts.local
    claps = ClapDetector(settings.clap_threshold, settings.clap_window_s)
    if gate is not None:
        gate.reset()
    while not engine.stopping:
        item = await engine.next_item()
        if isinstance(item, Wake):
            return item
        if isinstance(item, str):
            return None
        if settings.clap_wake and engine.clapped(claps, item):
            return engine.clap_wake()
        name = gate.feed(item) if gate is not None else None
        if gate is None or name is None:
            continue
        capture = gate.capture()  # before asking: what he says meanwhile waits in the queue
        if await arbiter.ours(engine, name.name, bytes(capture.audio)):
            return open_wake(engine, name, capture)
        await arbiter.overheard(engine, capture)
        gate.reset()
    return None


def open_wake(engine: Engine, name: Name, capture: Capture) -> Wake:
    """The instant answer (the wake state and a short sound), and what was said so far."""
    member = name.member
    if member == CHIEF and engine.who:
        member = engine.who
    engine.parts.activity.note(mark.WAKE, f"Wake word: {engine.display(member)}")
    engine.parts.view.show(State.WAKE, engine.display(member))
    if engine.parts.settings.wake_sound:
        engine.set_volume()
        engine.parts.audio.play(local_wake.chime())
    return Wake(member, "", capture=capture)
