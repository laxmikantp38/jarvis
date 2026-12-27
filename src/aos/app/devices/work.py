"""One piece of work for another computer: a quick command from the fixed list, and nothing else."""

from __future__ import annotations

import hashlib
import json
import re
import secrets
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from aos.app.computer.control import ALLOWED, MAX_INPUT
from aos.app.computer.result import DONE, FAILED, NEEDS_APPROVAL, REFUSED, UNVERIFIED
from aos.app.devices.book import short
from aos.app.devices.envelope import Refused
from aos.domain.execution.approval import Channel

EXPIRY_S = 60.0
MAX_EXPIRY_S = 300.0
MAX_INPUTS = 8
EVIDENCE_CHARS = 300
WORK_ID = re.compile(r"[0-9a-f]{24}")
STATUSES = frozenset({DONE, UNVERIFIED, FAILED, REFUSED, NEEDS_APPROVAL})


def fingerprint(device: str, tool: str, inputs: Mapping[str, str]) -> str:
    """What an approval covers: this tool with these inputs on this computer only."""
    material = json.dumps([device, tool, sorted(inputs.items())], ensure_ascii=False)
    return hashlib.sha256(material.encode()).hexdigest()


@dataclass(frozen=True, slots=True)
class Approval:
    """His yes, given on the main computer."""

    id: str
    via: Channel
    fingerprint: str


@dataclass(frozen=True, slots=True)
class Work:
    id: str
    tool: str
    inputs: dict[str, str]
    issued: float
    expires: float
    approval: Approval | None = None

    def as_json(self) -> dict[str, Any]:
        given = self.approval
        return {
            "id": self.id,
            "tool": self.tool,
            "inputs": self.inputs,
            "issued": self.issued,
            "expires": self.expires,
            "approval": None
            if given is None
            else {"id": given.id, "via": given.via.value, "fingerprint": given.fingerprint},
        }


@dataclass(frozen=True, slots=True)
class Answer:
    status: str
    evidence: str
    stage: str = ""

    def as_json(self) -> dict[str, str]:
        return {"status": self.status, "evidence": self.evidence, "stage": self.stage}


def new_work(
    tool: str, inputs: Mapping[str, str], now: float, approval: Approval | None = None
) -> Work:
    return Work(secrets.token_hex(12), tool, dict(inputs), now, now + EXPIRY_S, approval)


def read_work(raw: object) -> Work:
    """A work item from a checked message; its shape is still checked, piece by piece."""
    if not isinstance(raw, dict):
        raise Refused("the work is not an object")
    ident, tool, inputs = raw.get("id"), raw.get("tool"), raw.get("inputs")
    issued: Any = raw.get("issued")
    expires: Any = raw.get("expires")
    if not isinstance(ident, str) or not WORK_ID.fullmatch(ident):
        raise Refused("bad work id")
    if not isinstance(tool, str) or tool not in ALLOWED:
        raise Refused("that tool never travels")
    if not isinstance(inputs, dict) or len(inputs) > MAX_INPUTS:
        raise Refused("bad inputs")
    if any(not isinstance(v, str) or len(v) > MAX_INPUT for v in inputs.values()):
        raise Refused("bad inputs")
    times = [float(t) for t in (issued, expires) if type(t) in (int, float)]
    if len(times) != 2:  # noqa: PLR2004 - both of them
        raise Refused("no expiry")
    if not 0 < times[1] - times[0] <= MAX_EXPIRY_S:
        raise Refused("bad expiry")
    return Work(ident, tool, dict(inputs), times[0], times[1], _approval(raw.get("approval")))


def _approval(raw: object) -> Approval | None:
    if raw is None:
        return None
    try:
        given: Any = raw
        return Approval(str(given["id"]), Channel(given["via"]), str(given["fingerprint"]))
    except (KeyError, TypeError, ValueError):
        raise Refused("bad approval") from None


def read_answer(raw: Mapping[str, Any]) -> Answer:
    """What the other computer reports; anything odd is not taken as success."""
    status = raw.get("status")
    evidence = short(raw.get("evidence", ""), EVIDENCE_CHARS)
    stage = short(raw.get("stage", ""), 40)
    if not isinstance(status, str) or status not in STATUSES:
        return Answer(UNVERIFIED, evidence or "it gave no clear answer", stage)
    return Answer(status, evidence or "no evidence was returned", stage)
