---
title: 'Jarvis: a publish approval covers one exact post, and any change needs a new approval'
type: 'bugfix'
created: '2026-12-05'
status: 'done'
baseline_commit: '1a3a235ca5df25e7bda421449ca956cb3e4eb621'
route: 'dispatch'
review_loop_iteration: 0
context:
  - 'D:\projects\jarvis\_bmad-output\planning-artifacts\prds\prd-jarvis-intelligence-platform-2026-12-05.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** PRD §13.1 and J-20 say every post needs the owner's approval for that exact post, and a changed version needs a new approval. Today that does not hold:
- `marketing.publish` asks through the generic approval (`app/execution/executor.py` `request`). Its `fingerprint` covers only the tool name and inputs (asset id, platforms).
- `_resolve` never compares that fingerprint with the call that actually runs.
- The caption sits on the asset and can still change through `marketing.caption` (`app/marketing/studio.py` `caption`) after the owner approved. So the post that goes out can differ from the one he approved.

**Approach:** Make the approval cover the exact post: the media file's content hash, caption, title, hashtags, platforms, destination accounts and scheduled time (empty means now).
- When the owner approves, the publish call checks that the post is still exactly that one.
- Any difference refuses the publish with the reason, and a new approval must be requested.
- The approval card shows exactly what will be posted.
- For every tool, the executor also refuses an approved call whose inputs differ from the approved fingerprint.

Owner decisions (2026-12-05): continuous run pre-approved; individual approval is non-negotiable (PRD §25 item 14).

## Boundaries & Constraints

**Always:**
- **Fingerprint check for every approval-gated tool.** `_resolve`, or the run path, compares `request.fingerprint` with `_fingerprint(tool, inputs)` of the call being run. A mismatch is refused: "the approved request was for different inputs; ask again". Approvals stored before this change, with no fingerprint, keep today's behaviour.
- **Publish snapshot.** When `marketing.publish` asks for approval, it records a snapshot of the post: the asset id, a SHA-256 of the media file, caption, title, hashtags parsed from the caption, platforms, account ids resolved from the destinations, and `scheduled_for` (empty means now). The snapshot goes into the approval's consequences text in a readable form, and its hash goes into the fingerprint. At publish time the snapshot is rebuilt and compared. Any difference is refused, and the reason names the field that changed ("the caption changed after approval").
- **Card.** The approval card (Telegram and UI) shows the platform, account, caption (first 300 characters), hashtags, scheduled time and media name, so the owner approves what he sees.
- **Caption changes.** `marketing.caption` on an asset with a pending or granted, unspent publish approval is allowed. The old approval then simply fails its check at publish time, and the tool's reply says a new approval is needed.
- Every refusal is written to the event log (`approval.refused_changed`) with the approval id and the changed field.

**Never:**
- No blanket or campaign approval. An approval is spent once, as today. Never publish on a mismatch, and never auto-request a fresh approval in a loop: one new request per publish attempt at most.
- No change to who may publish, PublishGuard, or the workspace and account matching. No git commits. Never write the assistant's name in source.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Unchanged | approved, then published with the same asset, caption and platform | Publishes as today | — |
| Caption changed | caption edited after approval | Refused: "the caption changed after approval"; a new approval is needed | Event logged |
| Media replaced | file content differs (hash) | Refused: "the video file changed after approval" | Event logged |
| Platform added | approved for instagram, called with instagram and facebook | Refused by the fingerprint mismatch | Event logged |
| Generic tool | any approval-gated tool called with different inputs than approved | Refused: different inputs | — |
| Legacy approval | stored before the change, no fingerprint | Today's behaviour | — |
| Card | approval requested | Card shows platform, account, caption, hashtags, time, media | — |

</frozen-after-approval>

## Code Map

- `src/aos/app/execution/executor.py`:
  - `_resolve` (around line 157) and the run path compare fingerprints.
  - `_fingerprint` exists. Check how inputs are normalised, so key order does not matter.
- `src/aos/domain/execution/approval.py` `Request`: confirm `fingerprint` exists. Add nothing else unless the snapshot hash needs its own field (prefer folding it into the fingerprint).
- `src/aos/app/marketing/studio.py` `publish` / `caption` and `src/aos/app/marketing/tools.py` (the `marketing.publish` tool around line 129):
  - build the snapshot (a new small `app/marketing/post_snapshot.py`: `snapshot(asset, file_path, platforms, accounts, scheduled_for) -> dict`, `describe(snapshot) -> str`, `diff(a, b) -> str | None`);
  - pass it into the approval request;
  - re-check it at publish.
- `src/aos/app/marketing/destinations.py` (`PublishGuard`): read the account ids for the snapshot.
- The approval card rendering: find where Telegram and UI cards show `consequences` (search for `consequences` in `adapters/channel` and `frontend/src`). The readable snapshot goes there.
- `src/aos/domain/events/entry.py`: register `approval.refused_changed`.

## Tasks & Acceptance

**Execution:**
- [ ] The executor fingerprint check, with the legacy exemption.
- [ ] The post snapshot module, its use in publish approval and publish, and caption-change behaviour.
- [ ] Card text and the event type.
- [ ] Tests: one per matrix row, with fake publisher, assets and files.

**Acceptance Criteria:**
- Given an approved post whose caption is then changed, when publish runs, then nothing is published, the reason names the caption, and the event log has `approval.refused_changed`.
- Given an unchanged approved post, when publish runs, then it publishes exactly once and the approval is spent.

## Implementation Notes

## Spec Change Log

## Review Triage Log

## Verification

**Commands:**
- `.venv\Scripts\python.exe -m pytest -q`: expected all pass
- `.venv\Scripts\python.exe -m ruff check src tests` and `-m mypy src`: expected clean
- 2026-12-05 review: the builder ran the full pytest (green), ruff and mypy (323 files) clean; my own full gate after routing passed with these edits in place. Live from the 21:22 restart. No social accounts are connected, so no live publish was possible. Known limits accepted: pre-change unspent publish approvals are refused ("given without the post's details"); the Approvals page shows the raw "version check" line; wiring.py is at 489 lines.
