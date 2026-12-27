"""What an action record says in one word and one line, without claiming more than it shows."""

from __future__ import annotations

from aos.domain.execution.action import Action, Result

DONE, UNVERIFIED, FAILED, REFUSED = "done", "unverified", "failed", "refused"
NEEDS_APPROVAL = "needs_approval"
SHOWN = 5
LINE = 300


def status_of(action: Action) -> str:
    """done only when the tool read it back: partial, ambiguous and save prompts are not done."""
    if action.result is Result.REFUSED:
        return REFUSED
    if action.result is Result.FAILED:
        return FAILED
    said = action.outputs.get("status", "")
    if action.result is Result.PARTIAL or said not in ("", DONE):
        return FAILED if said == FAILED else UNVERIFIED
    return DONE


def evidence_of(action: Action) -> str:
    """One line a person can check."""
    out = action.outputs
    if action.result in (Result.FAILED, Result.REFUSED):
        return _short(action.error)
    if out.get("status") == "ambiguous":
        return _short(f"several apps match: {out.get('matches', '')}. Which one?")
    if action.tool.startswith("files."):
        return _files(action)
    if action.tool == "system.info":
        parts = (out.get("cpu"), out.get("memory"), out.get("disks", "").split("\n")[0])
        return _short("; ".join(p for p in (f"CPU {parts[0]}", parts[1], parts[2]) if p))
    if action.tool == "system.screenshot":
        return _short(f"screenshot saved: {out.get('file', '')}")
    if action.tool == "browser.tabs" and out.get("tabs"):
        return _short(out["tabs"].replace("\n", "; "))
    said = action.landed[0] if action.landed else out.get("note", "") or out.get("title", "")
    if action.landed and out.get("note"):
        said = f"{said} ({out['note']})"
    return _short(said or out.get("status", "") or "no evidence was returned")


def _files(action: Action) -> str:
    out = action.outputs
    if action.tool == "files.usage":
        return _short("; ".join(v.replace("\n", "; ") for k, v in out.items() if k != "looked_at"))
    rows = [r for r in out.get("files", "").split("\n") if r and r != "(none)"]
    if not rows:
        return "no matching files"
    total = out.get("matches") or str(len(rows))
    return _short(f"{total} files: " + "; ".join(rows[:SHOWN]))


def _short(text: str) -> str:
    body = " ".join(str(text).split())
    return body if len(body) <= LINE else body[: LINE - 1] + "…"
