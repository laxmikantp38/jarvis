"""The brief desk: briefs Kabir writes for Chiku, the outbox Chiku pulls them from, the review.

This service cannot reach Chiku, so a brief is a file: `outbox/<job_id>/brief.json`. The bridge kit
serves it (`GET /briefs?status=open`, `GET /briefs/<id>`, `POST /briefs/<id>/ack`) and Chiku
returns the reel through the normal job route with `job_id` = the brief's `job_id`.

States: open -> acked -> returned -> accepted | revised | final, or expired (no reel in 6 hours).
A reel that has arrived is HELD (the inbox does not import it) until Kabir reviews it. Kabir may
ask for at most two revisions; the third reel is released to the normal approval card as it is.
Nothing here spends, publishes or reaches a network.
"""

from __future__ import annotations

import logging
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from aos.app.marketing.chiku.claims import forbidden_claim
from aos.app.marketing.chiku.files import read_json, write_json
from aos.app.marketing.chiku.jobspec import JobError, validate
from aos.app.marketing.chiku.results import write_result
from aos.domain.marketing import brief as rules
from aos.domain.marketing.brief import Brief, BriefRefused

log = logging.getLogger(__name__)

OPEN, ACKED, RETURNED = "open", "acked", "returned"
ACCEPTED, REVISED, FINAL, EXPIRED = "accepted", "revised", "final", "expired"
WAITING = {OPEN, ACKED}
HELD = {OPEN, ACKED, RETURNED}
SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{2,80}$")
Probe = Callable[[Path], float | None]
"""A reel's length in seconds, or None when it cannot be read."""
Tell = Callable[[str, str], None]
"""(title, text) -> a short job for Kabir, so he is told."""


class DeskRefused(ValueError):
    """The request cannot be done now; the message says why."""


@dataclass
class BriefDesk:
    outbox: Path
    inbox: Path | None
    now: Callable[[], datetime]
    zone: ZoneInfo
    plan_ok: Callable[[], bool]
    """True once the owner has approved today's plan (the daily_run gate)."""
    per_day: int
    probe: Probe = lambda _path: None
    tell: Tell | None = None
    expires: timedelta = timedelta(hours=rules.EXPIRES_HOURS)
    lock: threading.RLock = field(default_factory=threading.RLock, init=False)

    # --- creating ----------------------------------------------------------------------------

    def create(self, **fields: Any) -> dict[str, Any]:
        with self.lock:
            if not self.plan_ok():
                raise DeskRefused(
                    "today's plan is not approved yet; no brief goes to Chiku before it is"
                )
            today = self._today()
            made = sum(
                1
                for r in self._all()
                if int(r.get("revision", 1)) == 1 and self._day_of(r) == today
            )
            if made >= self.per_day:
                raise DeskRefused(
                    f"{made} briefs already went out today, which is the daily reel limit"
                )
            brief = rules.build(self._new_id(), claims=forbidden_claim, **fields)
            return self._write(brief, OPEN)

    def _new_id(self) -> str:
        stamp = self.now().astimezone(self.zone).strftime("%Y%m%d-%H%M%S")
        base = f"gb-{stamp}"
        out, n = base, 1
        while (self.outbox / out).exists():
            n += 1
            out = f"{base}-{n}"
        return out

    def _write(self, brief: Brief, status: str, **extra: Any) -> dict[str, Any]:
        now = self.now()
        record = {
            **brief.to_dict(),
            "status": status,
            "created_at": now.isoformat(),
            "expires_at": (now + self.expires).isoformat(),
            **extra,
        }
        folder = self.outbox / brief.job_id
        folder.mkdir(parents=True, exist_ok=True)
        write_json(folder / "brief.json", record)
        return record

    # --- reading -----------------------------------------------------------------------------

    def get(self, job_id: str) -> dict[str, Any] | None:
        if not SAFE_ID.fullmatch(job_id or ""):
            return None
        return read_json(self.outbox / job_id / "brief.json")

    def _all(self) -> list[dict[str, Any]]:
        if not self.outbox.is_dir():
            return []
        found = [
            r
            for f in sorted(self.outbox.iterdir())
            if f.is_dir()
            and SAFE_ID.fullmatch(f.name)
            and (r := read_json(f / "brief.json")) is not None
        ]
        return found

    def listing(self) -> list[dict[str, Any]]:
        return sorted(self._all(), key=lambda r: str(r.get("created_at", "")), reverse=True)

    def info(self, job_id: str) -> dict[str, Any] | None:
        """The dashboard's view of a brief by the job it belongs to."""
        r = self.get(job_id)
        if r is None:
            return None
        return {
            "brief_id": r["brief_id"],
            "job_id": r["job_id"],
            "revision": r["revision"],
            "status": r["status"],
            "feedback": str(r.get("kabir_feedback") or r.get("feedback") or ""),
            "expires_at": r.get("expires_at", ""),
        }

    def hold(self, job_id: str) -> bool:
        """True while the reel of a briefed job waits for Kabir: the inbox must not import it."""
        r = self.get(job_id)
        return r is not None and r.get("status") in HELD

    def _today(self) -> date:
        return self.now().astimezone(self.zone).date()

    def _day_of(self, record: dict[str, Any]) -> date | None:
        try:
            return datetime.fromisoformat(str(record["created_at"])).astimezone(self.zone).date()
        except (KeyError, ValueError):
            return None

    # --- the sweep: reels that arrived, briefs that expired ---------------------------------

    def sweep(self) -> list[str]:
        """From the inbox tick: note arrived reels (and ask Kabir to review), expire the late."""
        touched: list[str] = []
        with self.lock:
            for r in self._all():
                status, job_id = r.get("status"), str(r["job_id"])
                if status in WAITING and self._arrived(job_id):
                    self._update(r, status=RETURNED, returned_at=self.now().isoformat())
                    self._told(f"Chiku reel in - {job_id}", self._review_text(r))
                    touched.append(job_id)
                elif status in WAITING and self.now() >= datetime.fromisoformat(
                    str(r["expires_at"])
                ):
                    self._update(r, status=EXPIRED, expired_at=self.now().isoformat())
                    self._told(
                        f"Chiku brief expired - {job_id}",
                        f"Brief {job_id} got no reel from Chiku within {rules.EXPIRES_HOURS} hours "
                        "and is expired. It still counts for today. Decide on another.",
                    )
                    touched.append(job_id)
                elif status == RETURNED and self._late(r, "returned_at"):
                    # not reviewed: it must not block forever, the owner still decides
                    self._update(
                        r,
                        status=FINAL,
                        decided_at=self.now().isoformat(),
                        kabir_feedback="not reviewed in time; released as it is",
                    )
                    touched.append(job_id)
        return touched

    def _late(self, record: dict[str, Any], key: str) -> bool:
        try:
            return self.now() >= datetime.fromisoformat(str(record[key])) + self.expires
        except (KeyError, ValueError):
            return False

    def _arrived(self, job_id: str) -> bool:
        if self.inbox is None:
            return False
        folder = self.inbox / job_id
        job = read_json(folder / "job.json")
        video = folder / "reel-muted.mp4"
        return bool(
            job and job.get("status") == "ready" and video.is_file() and video.stat().st_size > 0
        )

    def _told(self, title: str, text: str) -> None:
        if self.tell is None:
            return
        try:
            self.tell(title, text)
        except Exception:  # a failed note never stops the sweep; the list tool still shows it
            log.exception("chiku brief: telling the growth lead failed")

    @staticmethod
    def _review_text(r: dict[str, Any]) -> str:
        return (
            f"Chiku returned the reel for brief {r['job_id']} (revision {r['revision']}). "
            f"Review it with growth.review_chiku_reel brief_id {r['job_id']}."
        )

    def _update(self, record: dict[str, Any], **changes: Any) -> dict[str, Any]:
        record = {**record, **changes}
        write_json(self.outbox / str(record["job_id"]) / "brief.json", record)
        return record

    # --- Chiku's side (the bridge does the same on its own) ----------------------------------

    def ack(self, job_id: str) -> bool:
        with self.lock:
            r = self.get(job_id)
            if r is None or r["status"] != OPEN:
                return r is not None and r["status"] in {ACKED, RETURNED}
            self._update(r, status=ACKED, acked_at=self.now().isoformat())
            return True

    # --- Kabir's review ----------------------------------------------------------------------

    def look(self, job_id: str) -> dict[str, Any]:
        """What Kabir sees before deciding: the brief's state, the reel's checks, the rules."""
        r = self._returned(job_id)
        return {
            "brief": self.info(job_id),
            "checks": self.checks(r),
            "rules": list(rules.DONT_RULES),
        }

    def checks(self, record: dict[str, Any]) -> dict[str, Any]:
        """Objective checks on the muted reel Chiku sent (the studio's own QA runs on accept)."""
        job_id = str(record["job_id"])
        problems: list[str] = []
        notes: list[str] = []
        folder = self.inbox / job_id if self.inbox else None
        job = read_json(folder / "job.json") if folder else None
        if folder is None or job is None:
            return {
                "problems": ["no reel in the inbox for this brief"],
                "notes": [],
                "seconds": None,
                "colourway": record["product"]["colourway"],
            }
        try:
            validate(folder, job)
        except JobError as refusal:
            problems.append(str(refusal))
        product = job.get("product") if isinstance(job.get("product"), dict) else {}
        if str(product.get("url", "")).rstrip("/") != str(record["product"]["url"]).rstrip("/"):
            problems.append("the reel is for a different product page than the brief")
        seconds = self.probe(folder / "reel-muted.mp4")
        if seconds is None:
            notes.append("length could not be read")
        elif not rules.MIN_SECONDS - 1 <= seconds <= rules.MAX_SECONDS + 4:
            problems.append(
                f"length {seconds:.0f}s is outside {rules.MIN_SECONDS}-{rules.MAX_SECONDS}s"
            )
        return {
            "problems": problems,
            "notes": notes,
            "seconds": seconds,
            "colourway": record["product"]["colourway"],
            "job_status": str(job.get("status", "")),
        }

    def _returned(self, job_id: str) -> dict[str, Any]:
        r = self.get(job_id)
        if r is None:
            raise DeskRefused("there is no such brief")
        if r["status"] != RETURNED:
            raise DeskRefused(
                f"brief {job_id} is '{r['status']}', so there is no reel waiting for review"
            )
        return r

    def accept(self, job_id: str) -> dict[str, Any]:
        with self.lock:
            r = self._returned(job_id)
            found = self.checks(r)["problems"]
            if found and int(r["revision"]) <= rules.MAX_REVISIONS:
                raise DeskRefused(
                    "the reel has problems, so ask for a revision: " + "; ".join(found)
                )
            self._update(
                r, status=ACCEPTED if not found else FINAL, decided_at=self.now().isoformat()
            )
            return {
                "status": ACCEPTED if not found else FINAL,
                "note": "released: it goes on to music and the owner's Telegram approval card",
            }

    def revise(self, job_id: str, feedback: str) -> dict[str, Any]:
        with self.lock:
            r = self._returned(job_id)
            if int(r["revision"]) > rules.MAX_REVISIONS:
                self._update(
                    r,
                    status=FINAL,
                    decided_at=self.now().isoformat(),
                    kabir_feedback=feedback.strip()[:600],
                )
                return {
                    "status": FINAL,
                    "note": (
                        f"revision {r['revision']} is the limit; it goes to the owner as it is"
                    ),
                }
            text = " ".join(feedback.split())
            if not text:
                raise DeskRefused("say specifically what to change (feedback is required)")
            new = _brief_of(r).revised(f"{r['brief_id']}-r{int(r['revision']) + 1}", text)
            self._update(
                r, status=REVISED, decided_at=self.now().isoformat(), kabir_feedback=text[:600]
            )
            self._close_old_job(str(r["job_id"]), text)
            made = self._write(new, OPEN)
            return {
                "status": OPEN,
                "job_id": made["job_id"],
                "revision": made["revision"],
                "note": "revision sent to the outbox; Chiku picks it up",
            }

    def _close_old_job(self, job_id: str, feedback: str) -> None:
        """The first reel's inbox job stops here (changes requested), so it is never imported."""
        folder = self.inbox / job_id if self.inbox else None
        job = read_json(folder / "job.json") if folder else None
        if folder is None or job is None:
            return
        job["status"] = "changes_requested"
        write_json(folder / "job.json", job)
        write_result(
            folder,
            {
                "status": "changes_requested",
                "job_id": job_id,
                "error": f"Kabir asked for a revision: {feedback}",
            },
            self.now(),
        )


def _brief_of(record: dict[str, Any]) -> Brief:
    shots = tuple(rules.Beat(str(s["beat"]), str(s["show"])) for s in record["shot_list"])
    return Brief(
        str(record["brief_id"]),
        str(record["job_id"]),
        int(record["revision"]),
        dict(record["product"]),
        str(record["angle"]),
        shots,
        str(record["mood"]),
        str(record["music"]["type"]),
        str(record["caption_direction"]),
        str(record.get("feedback", "")),
    )


__all__ = ["BriefDesk", "BriefRefused", "DeskRefused"]
