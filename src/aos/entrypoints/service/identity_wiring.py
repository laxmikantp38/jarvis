"""The identity engine's real parts, one set per environment for the whole service.

Building it loads nothing and creates nothing: the models, the key and the file all wait for
their first use. The voice and the settings page share the same one.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from typing import Any

from aos.adapters.identity.face import OpenCvCamera, OpenCvFace
from aos.adapters.identity.models import models_folder
from aos.adapters.identity.store import EncryptedStore
from aos.adapters.identity.voice import SherpaVoice
from aos.adapters.system.keyring_secrets import KeyringSecretStore
from aos.adapters.system.settings import Settings
from aos.app.identity.engine import IdentityEngine
from aos.app.identity.enrolment import Enrolment
from aos.app.identity.listening import PhraseTap
from aos.app.identity.talk import TalkIdentity, speaker_line
from aos.app.system.role import RoleKeeper
from aos.app.team.facts import Facts, publish
from aos.common import paths
from aos.common.timeutil import utc_now
from aos.domain.identity.decision import VOICE_RULE, Rule
from aos.domain.team.job import Job
from aos.domain.team.members import Member

NEAR_BELOW = VOICE_RULE.accept - VOICE_RULE.near


@dataclass
class IdentityParts:
    engine: IdentityEngine
    tap: PhraseTap
    enrolment: Enrolment
    talk: TalkIdentity


_built: dict[str, IdentityParts] = {}
_lock = threading.Lock()


def rule_of(settings: Settings) -> Rule:
    asked = settings.identity
    accept = asked.voice_threshold
    return replace(
        VOICE_RULE,
        accept=accept,
        near=accept - NEAR_BELOW,
        margin=asked.voice_margin,
        strong=max(VOICE_RULE.strong, accept),
    )


def build_identity(settings: Settings) -> IdentityParts:
    folder = models_folder()
    environment = settings.environment
    engine = IdentityEngine(
        store=EncryptedStore(
            paths.data_dir(environment) / "identity", environment, KeyringSecretStore()
        ),
        voice=SherpaVoice(folder),
        face=OpenCvFace(folder),
        camera=OpenCvCamera(settings.identity.face, settings.identity.camera),
        now=utc_now,
        voice_rule=rule_of(settings),
    )
    tap = PhraseTap()
    return IdentityParts(
        engine=engine,
        tap=tap,
        enrolment=Enrolment(engine, tap, engine.camera.available),
        talk=TalkIdentity(engine, settings.identity.guard_private, tap=tap),
    )


def identity_for(settings: Settings) -> IdentityParts:
    """The service's one set of parts, built when first asked for."""
    with _lock:
        if settings.environment not in _built:
            _built[settings.environment] = build_identity(settings)
        return _built[settings.environment]


_elsewhere: list[Callable[[], tuple[str, bool]]] = []


def speaks_elsewhere(speaker: Callable[[], tuple[str, bool]]) -> None:
    """The talk runs in a process of its own: (who was heard, private things withheld)."""
    _elsewhere[:] = [speaker]


def _speaker(settings: Settings) -> tuple[str, bool]:
    if _elsewhere:
        return _elsewhere[0]()
    talk = identity_for(settings).talk
    return speaker_line(talk.speaker, settings.owner_name), talk.withholds_private()


def team_facts(
    settings: Settings,
    role: RoleKeeper | None,
    recent: Callable[[int], Sequence[Job]],
    members: tuple[Member, ...],
) -> Facts:
    """The one facts block for every member; the voice talk reads it through `facts.live_block`.
    The identity parts are only built when a voice is actually asked about."""
    facts = Facts(
        owner=settings.owner_name,
        computer=lambda: (role.computer, role.role.value) if role else ("this computer", ""),
        recent=recent,
        members=members,
        zone=settings.zone,
        heard=lambda: _speaker(settings)[0],
        withheld=lambda: _speaker(settings)[1],
    )
    publish(facts)
    return facts


def microphone_problem(snapshot: Callable[[], dict[str, Any]]) -> Callable[[], str]:
    """Why a phrase cannot be recorded now, from the voice's own state."""

    def problem() -> str:
        voice = snapshot()
        if not voice.get("enabled"):
            return "The voice is turned off in the settings, so there is no microphone to use."
        if voice.get("muted"):
            return "The microphone is muted. Unmute it with the microphone icon first."
        if not voice.get("mic_ok"):
            return "No microphone is working right now."
        if voice.get("member"):
            return "A talk is open. Finish it first."
        return ""

    return problem
