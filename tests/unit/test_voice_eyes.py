"""The camera: on by default, off at once, and shown only to the personal assistant."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from aos.adapters.system.settings import VoiceAppSettings
from aos.domain.team.members import ASSISTANT
from aos.voice_app import eyes as module
from aos.voice_app.choices import VoiceChoices
from aos.voice_app.eyes import MISSING, SEES, Eyes


class Webcam:
    def __init__(self, there: bool = True) -> None:
        self.there, self.released = there, False

    def isOpened(self) -> bool:
        return self.there

    def grab(self) -> bool:
        return True

    def read(self) -> tuple[bool, Any]:
        return True, "image"

    def release(self) -> None:
        self.released = True


def wait(check: Callable[[], bool]) -> None:
    until = time.monotonic() + 5
    while not check():
        assert time.monotonic() < until
        time.sleep(0.01)


def eyes_with(cam: Webcam, wanted: bool = True) -> Eyes:
    return Eyes(wanted, opener=lambda _i: cam, encode=lambda _image: b"jpeg")


def test_on_by_default_then_off_at_once_and_on_again(tmp_path: Path) -> None:
    assert VoiceAppSettings().camera is True
    cam = Webcam()
    eyes = eyes_with(cam)
    eyes.start()
    wait(lambda: eyes.on)
    assert eyes.picture() == b"jpeg"
    eyes.set(False)
    assert eyes.picture() is None
    wait(lambda: cam.released and not eyes.on)
    eyes.set(True)
    wait(lambda: eyes.on)
    eyes.close()
    assert not eyes.on

    picks = VoiceChoices(tmp_path / "choices.json")
    assert picks.camera() is True
    picks.set_camera(False)
    assert VoiceChoices(tmp_path / "choices.json").camera() is False


def test_pictures_come_faster_only_while_he_watches(monkeypatch: pytest.MonkeyPatch) -> None:
    taken: list[int] = []
    monkeypatch.setattr(module, "LOOK_EVERY_S", 0.2)
    monkeypatch.setattr(module, "WATCHED_EVERY_S", 0.01)
    eyes = Eyes(True, opener=lambda _i: Webcam(), encode=lambda _i: taken.append(1) or b"jpeg")
    eyes.start()
    wait(lambda: eyes.on)
    first = eyes._latest
    eyes.picture(watched=True)
    wait(lambda: eyes._latest is not first)
    second, began = eyes._latest, time.monotonic()
    wait(lambda: eyes._latest is not second)
    assert time.monotonic() - began < 0.15
    eyes.close()


def test_off_never_touches_the_camera_and_a_missing_one_says_so() -> None:
    off = Eyes(False, opener=pytest.fail)
    off.start()
    assert off.picture() is None and off.state()["wanted"] is False
    assert off.state()["id"] == "CAM-01"

    gone = eyes_with(Webcam(there=False))
    gone.start()
    wait(lambda: gone.problem == MISSING)
    assert gone.on is False and gone.picture() is None
    gone.close()


def talk(member: str, channel: str = "desk", withheld: bool = False) -> Any:
    eyes = SimpleNamespace(on=True, wanted=True, picture=lambda: b"jpeg")
    notes = SimpleNamespace(note=lambda *_a: None)
    return SimpleNamespace(
        parts=SimpleNamespace(eyes=eyes, activity=notes),
        member=member, channel=channel, withheld=lambda: withheld, standing_by_at=None,
    )  # fmt: skip


def sent(conversation: Any, fail: bool = False) -> int:
    pictures: list[bytes] = []

    async def send_picture(jpeg: bytes) -> None:
        if fail:
            raise ConnectionError
        pictures.append(jpeg)

    async def script() -> None:
        async with module.seeing(conversation, SimpleNamespace(send_picture=send_picture)):  # type: ignore[arg-type]
            await asyncio.sleep(0.1)

    asyncio.run(script())
    return len(pictures)


def test_only_she_sees_him_at_the_desk_and_a_failure_does_not_end_the_talk(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(module, "SEND_EVERY_S", 0.01)
    hers = talk(ASSISTANT)
    assert sent(hers) > 1 and module.note(hers) == SEES
    for other in (talk("chief"), talk(ASSISTANT, "call"), talk(ASSISTANT, withheld=True)):
        assert sent(other) == 0 and module.note(other) == ""
    assert sent(talk(ASSISTANT), fail=True) == 0
