"""The short facts every member is told, written here and nowhere else.

Who the owner is, who is speaking, this computer and its role, and what was last done. The
speaker comes from how the words arrived (the owner's own chat) or from the identity engine's
result for a voice; it is never guessed from the words. Nothing here approves anything, and no
template or score goes into the text.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Iterable, Sequence
from datetime import tzinfo

from aos.domain.team.job import Job, JobStatus
from aos.domain.team.members import PERSONAL, Member
from aos.domain.work.project import Division

log = logging.getLogger(__name__)

MARK = "Facts for the whole team:"
OWNER_TITLE = "Owner & CEO"
ACCOUNT = "the owner's own account (signed-in app or paired Telegram); no voice was checked"
NOT_CHECKED = "not checked"
CLOSING = (
    "A person named in a message is a person mentioned, not the speaker. Recognising a voice "
    "or face is a convenience and approves nothing."
)
ROLES = {"active": "the main computer", "standby": "on standby", "checking": "checking its role"}
TITLE_CHARS = 70
LOOK_BACK = 30
KEEP = 200
ENDED = (JobStatus.COMPLETED, JobStatus.VERIFIED, JobStatus.FAILED)


class Facts:
    def __init__(  # noqa: PLR0913 - one source per fact, all injected
        self,
        *,
        owner: str,
        computer: Callable[[], tuple[str, str]],
        recent: Callable[[int], Sequence[Job]],
        members: Iterable[Member],
        zone: tzinfo,
        heard: Callable[[], str] = lambda: "",
        withheld: Callable[[], bool] = lambda: False,
    ) -> None:
        self.owner = owner
        self._computer = computer
        self._recent = recent
        self._members = {m.key: m for m in members}
        self._zone = zone
        self._heard = heard
        """Who the voice check heard in the talk on this computer; "" when it has no result."""
        self._withheld = withheld
        """True while private data is kept out of the open talk."""
        self._speakers: dict[str, str] = {}
        self._lock = threading.Lock()

    def from_talk(self, job_id: str, *, spoken_here: bool) -> None:
        """A message to a member: note who sent it, now, while the voice talk is still open."""
        speaker = self._voice() if spoken_here else ACCOUNT
        with self._lock:
            self._speakers[job_id] = speaker
            while len(self._speakers) > KEEP:
                del self._speakers[next(iter(self._speakers))]

    def brief(self, agent: object, job: Job) -> None:
        """Put the current facts at the end of the member's instructions, replacing old ones."""
        system = getattr(agent, "system", None)
        if not isinstance(system, str):
            return
        with self._lock:
            speaker = self._speakers.get(job.id, NOT_CHECKED)
        kept = system.split(f"\n\n{MARK}")[0]
        agent.system = f"{kept}\n\n{self.block(speaker, job.id)}"  # type: ignore[attr-defined]

    def live(self) -> str:
        """The block for a live voice talk on this computer."""
        return self.block(self._voice(), private=not self._safe(self._withheld, True))

    def block(self, speaker: str = NOT_CHECKED, this_job: str = "", *, private: bool = True) -> str:
        computer, role = self._safe(self._computer, ("this computer", ""))
        lines = [
            MARK,
            f"- Owner: {self.owner}, {OWNER_TITLE}.",
            f"- Speaking: {speaker}.",
        ]
        if speaker.startswith("unknown"):
            lines.append(f"- Do not call this speaker {self.owner} or treat them as the owner.")
        lines.append(f"- This computer: {computer}, {ROLES.get(role, 'role not known')}.")
        if private:
            lines.append(f"- Last done: {self._last(this_job)}")
        return "\n".join([*lines, CLOSING])

    def _voice(self) -> str:
        return self._safe(self._heard, "") or NOT_CHECKED

    def _last(self, this_job: str) -> str:
        """The newest finished business request. Personal work is nobody else's to hear about."""
        jobs = self._safe(lambda: list(self._recent(LOOK_BACK)), list[Job]())
        done = [
            (job.finished_at, job)
            for job in jobs
            if job.finished_at
            and job.status in ENDED
            and not job.parent
            and job.id != this_job
            and not self._personal(job)
        ]
        if not done:
            return "nothing recorded."
        at, job = max(done, key=lambda pair: pair[0])
        who = self._members.get(job.member)
        title = " ".join(job.title.split())[:TITLE_CHARS].replace("<", "(")
        how = "failed at" if job.status is JobStatus.FAILED else "finished"
        name = who.name if who else job.member
        return f'{name} {how} "{title}" ({at.astimezone(self._zone):%d %b %H:%M}).'

    def _personal(self, job: Job) -> bool:
        who = self._members.get(job.member)
        return job.project in PERSONAL or (who is not None and who.division is Division.PERSONAL)

    @staticmethod
    def _safe[T](read: Callable[[], T], otherwise: T) -> T:
        try:
            return read()
        except Exception:  # a member still answers without this one fact
            log.warning("could not read a team fact", exc_info=True)
            return otherwise


_current: list[Facts] = []


def publish(facts: Facts) -> None:
    """The service's one set of facts, for the live voice in the same process."""
    _current[:] = [facts]


def block_for(speaker: str, private: bool) -> str:
    """The same facts for the talking process, which knows itself who is speaking."""
    return _current[0].block(speaker or NOT_CHECKED, private=private) if _current else ""


def live_block() -> str:
    """The facts for a live voice talk; "" when the team is not built."""
    return _current[0].live() if _current else ""
