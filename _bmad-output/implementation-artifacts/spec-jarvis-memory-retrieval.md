---
title: 'Jarvis 1c: memory is found by relevance, not by exact words or by age'
type: 'feature'
created: '2026-12-05'
status: 'in-progress'
baseline_commit: '1a3a235ca5df25e7bda421449ca956cb3e4eb621'
route: 'dispatch'
review_loop_iteration: 0
context:
  - 'D:\projects\jarvis\_bmad-output\planning-artifacts\prds\prd-jarvis-intelligence-platform-2026-12-05.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** Project memory (`project_memory`, kept per workspace) is found in two weak ways (PRD §7.4, §17).
- `memory.recall` keeps only entries containing *every* query word as a substring. "anarkali reel hinglish" misses an entry that says "Anarkali … re-voiced in Hinglish". There is no ranking, so results come out pinned-then-newest.
- A job's brief (`ProjectMemory.context_for`) always gets the pinned entries plus the newest 10, whatever the job is about.

There are only three kinds (fact, decision, note), where the PRD lists preferences, brand, product, technical, task history, and successful and failed workflows. A job with no project (the chief, planning across businesses) cannot search memory at all without naming one project.

**Approach:** Owner decision 2026-12-05: SQLite full-text search first, no embeddings.
- An FTS5 index over `project_memory.text`, kept in step by triggers.
- Recall ranks entries by relevance (bm25), with a small boost for recency and pinned. Any query word can match, with prefix matching, so "hinglish" finds "Hinglish" and "voic" finds "voiced".
- A job's brief gets the pinned entries plus the entries most relevant to its request, then the newest, within the same 1,500-character room.
- New kinds cover the PRD categories.
- A job with no project may search all workspaces at once, and every result names its workspace.
- The workspace separation already enforced (`_refused`, `may_work`) is unchanged: GHUMR memory never reaches a Railzy job.

Owner decisions (2026-12-05): FTS memory first; light on resources; continuous run pre-approved.

## Boundaries & Constraints

**Always:**
- Light on this PC: SQLite FTS5 (built in), no embedding model, no new process or thread. The index is updated by SQLite triggers on insert, update and delete.
- Migration `0023` creates the FTS5 table and triggers and backfills the existing rows. It only adds things: `project_memory` rows are unchanged. If FTS5 is missing at runtime, recall falls back to today's word filter, logged once.
- Ranking: bm25 score, plus a recency bonus (an entry from the last 7 days is ahead of an equal-scoring older one), plus pinned first among matches. Without a query, the order stays as today: pinned, then newest.
- The query is built safely. Words are taken with `\w+`, each is quoted and given `*`, and they are joined with OR. No raw user text reaches the FTS `MATCH` syntax.
- New kinds: `preference`, `brand`, `product`, `technical`, `task`, `worked`, `failed`, beside `fact`, `decision`, `note` (all within the existing `String(12)`). The `memory.remember` tool's description lists them. Unknown kinds still raise the same error.
- Provenance stays visible in every recall line: kind, pinned, source, date, and now the entry id and the workspace.
- `context_for(project, request)`: pinned first, then up to 6 most relevant to the request, then the newest to fill, no duplicates, within `CONTEXT_CHARS`. An empty request gives today's behaviour.

**Never:**
- Never return another workspace's entries to a job that belongs to a project, or to a member who does not work there (`may_work`). The all-workspaces search is only for a job with no project, and still skips workspaces the member may not work in.
- No change to writing rules (MAX_TEXT, MAX_ENTRIES, duplicate check) or to the owner's memory page beyond showing the new kinds. No embeddings, no new provider, no git commits. Never write the assistant's name in source.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Loose words | recall ghumr "anarkali reel hinglish" | The Kalamkriti entry ranks first, though not every word appears exactly | — |
| Prefix | query "voic" | Matches "voice" and "voiced" | — |
| No query | recall etu "" | Pinned then newest, as today | — |
| Brief relevance | job on ghumr about "terracotta jewellery" | Brief includes the most relevant ghumr entries before the newest | — |
| Cross-project job | job without project; recall with no project | Results from every workspace the member works in, each line names its workspace | — |
| Project job asks other project | job on ghumr; recall railzy | Refused as today | — |
| Empty workspace | recall railzy | "nothing remembered yet" | — |
| Hostile query | `"foo" OR NEAR(` and quotes | Treated as words; no FTS syntax error | Never raises |
| FTS missing | FTS5 table absent | Word filter as today | Logged once |
| New kind | remember kind=worked | Stored as `worked` | Unknown kind: same error as today |

</frozen-after-approval>

## Code Map

- `src/aos/domain/work/memory.py`: `MemoryKind` gains the new values.
- `src/aos/app/work/project_memory.py`:
  - `recall(project, query, limit)`: ranked through the repository's new `search`.
  - New `recall_all(projects, query, limit)`, for the cross-workspace search.
  - `context_for(project, request="")`: relevance-aware.
  - The query builder is a small pure helper, in this file or a new `app/work/memory_search.py`.
- `src/aos/ports/persistence/work.py` `ProjectMemoryRepository`: add `search(projects: tuple[str, ...], match: str, limit) -> list[tuple[MemoryEntry, float]]`.
- `src/aos/adapters/persistence/sqlite/work_repository.py`: implement `search` with `project_memory_fts MATCH ? ... ORDER BY bm25(...)`, joined to `project_memory` by rowid, with an `OperationalError` fallback.
- `migrations/versions/0023_memory_fts.py`: an FTS5 table `project_memory_fts(text, content='project_memory', content_rowid='id')`, insert/update/delete triggers, and a backfill (`INSERT INTO project_memory_fts(project_memory_fts) VALUES('rebuild')`). The downgrade drops them.
- `src/aos/app/team/memory_tools.py`:
  - `Recall`: an empty `project` on a job with no project searches every workspace the member may work in (`may_work`).
  - Each output line carries `#id` and the workspace.
  - `Remember`: its tool description lists the kinds. Find where the tool schemas and descriptions are declared (search for `memory.remember` in `app/execution/catalogue.py` or the tool registry).
- `src/aos/app/team/team.py` `_project_context`, around line 396: pass the job brief through. `Wiring.project_context` becomes `Callable[[str, str], str]` (`app/team/shared.py`), and `entrypoints/service/wiring.py:305` passes `project_memory.context_for`. team.py is at exactly 500 lines, so change lines, do not add them.
- Owner memory page: if the frontend has a fixed kind list (search `frontend/src` for `"decision"`), add the new kinds.

## Tasks & Acceptance

**Execution:**
- [ ] Migration 0023 and repository `search`, with the fallback.
- [ ] `ProjectMemory` ranked recall, `recall_all` and the relevance-aware `context_for`.
- [ ] memory tools: cross-workspace recall for no-project jobs, ids and workspace in the lines, kinds in the description.
- [ ] domain kinds, the team wiring signature, and frontend kinds if listed.
- [ ] tests: one per matrix row, against a real temporary SQLite database migrated to head (FTS5 present), plus the fallback with FTS absent.
- [ ] Live: I (the orchestrator) back up, restart and run the memory eval. Do not run the live eval or touch `data/live` yourself.

**Acceptance Criteria:**
- Given the live ghumr memory, when recalled with "anarkali reel hinglish", then the Kalamkriti entry is first.
- Given a ghumr job, when it recalls railzy, then it is refused. Given a no-project chief job, when it recalls with no project, then lines from several workspaces come back, each naming its workspace.
- Given the full eval, the memory_recall category stays 4/4 and the overall pass rate does not drop.

## Implementation Notes

## Spec Change Log

## Review Triage Log

## Verification

**Commands:**
- `.venv\Scripts\python.exe -m pytest -q`: expected all pass
- `.venv\Scripts\python.exe -m ruff check src tests` and `-m mypy src`: expected clean
- `cd frontend && npx tsc --noEmit`: expected clean if the frontend changed

**Manual checks:**
- Back up `data/live/aos.db` before the live migration.
- 2026-12-05 review: full pytest green, ruff and mypy clean. Live DB at 0023 (backup `backups/pre-0023/`). Live FTS check: "anarkali reel hinglish" ranks the Kalamkriti entry (#30) first.
- Eval `foundation1` (1b + 1c, `--verify`): 30/36 vs verify2 32/36. Three failures are time limits just over 180 s (plan-no-prices 186 s, ugc-storyboard 185 s, biz-product-list 229 s). Mistral Large 4 averaged 41.7 s per call vs 26.0 s in verify2, with a similar call count (26 vs 23), so that is provider load. err-qa-push and err-deploy-production missed their wording on unchanged tool paths (model variance). mem-ghumr-anarkali now passes (215 → 155 s). The context fit trimmed only about 1,100 tokens (err-deploy-production): almost every single prompt was under the 20,000 budget. Re-running the changed and failed cases before closing.
