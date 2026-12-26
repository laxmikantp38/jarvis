---
title: 'Chiku bridge: muted GHUMR reels in, music mixed, Telegram approval, guarded publish, first comment and stories, dashboard API'
type: 'feature'
created: '2026-12-23'
status: 'implemented, not live'
route: 'dispatch'
context:
  - d:\projects\jarvis-bridge-kit\README.md (read only)
  - d:\projects\jarvis-bridge-kit\chiku_bridge.py (read only; owns the transport)
  - d:\projects\jarvis\src\aos\app\marketing\studio.py
  - d:\projects\jarvis\src\aos\app\marketing\publishing.py
  - d:\projects\jarvis\src\aos\app\marketing\post_card.py
---

# Chiku bridge

Chiku (the owner's Muse agent) makes a muted GHUMR reel and suggests a music type/mood. The
bridge kit (`D:\projects\jarvis-bridge-kit`, `chiku_bridge.py` on 127.0.0.1:8765, private
HTTPS by `tailscale serve`) writes `inbox/<job_id>/job.json` and `reel-muted.mp4`. This
service never listens on a network port for Chiku; it only watches that folder.

## Where the code lives

Package `src/aos/app/marketing/chiku/` (every module under 500 lines):

| module | job |
| --- | --- |
| `jobspec.py` | job.json validation, the music request, the blocking rules |
| `claims.py` | forbidden-words check shared by captions and comments |
| `tracks.py` | recursive music scan, type/mood/keyword pick, seeded by job id |
| `media.py` | mix the track into `reel-final.mp4`, silence check |
| `inbox.py` | the watcher/tick and the per-job state machine |
| `approval.py` | studio import, ONE approval request, ONE card per final-reel version |
| `reshuffle.py` | new pick, new final reel, supersede the old card, new card |
| `followups.py` | after a live publish: first comment, stories, YouTube extras |
| `comments.py` | catchy first-comment templates, UTM links |
| `results.py` | `result.json` (atomic) |
| `card.py` | the short Telegram card text |
| `views.py` | read model for the dashboard API |

Dashboard API: `src/aos/entrypoints/api/chiku_api.py` (+ `chiku_status.py`). Story picture:
`src/aos/adapters/media/story_card.py`. Comment methods: `Instagram.comment`,
`FacebookPage.comment`, `YouTubeChannel.comment` (port `src/aos/ports/comment.py`).

## Gap analysis (state of the tree before this work)

| Spec point | Before | Now |
| --- | --- | --- |
| 1-2 job + muted video in inbox | done by the bridge kit | unchanged |
| 3 watch the inbox | `chiku_inbox.py` ticked from the scheduler loop (801 lines, over the limit) | split into the package; tick every 10 s |
| 4 random music by type/mood/keywords | scan of mp3/m4a/wav/aac/ogg, no `.mp4` | recursive, `.mp4` with audio included, `exclude` for reshuffle |
| 5 mix into `reel-final.mp4` | done, no silence check | silence check (volumedetect mean > -60 dB) |
| 6 studio asset + Telegram card | card was the long generic card, no price/sizes | short card (<= 700 chars) with product, price, sizes, caption, platforms, music |
| 7 Approve/Reject | existing `post <id> <verb>` path | same path; the kit's `ghumr:<job>:approve|reject` maps onto it |
| 8 publish after Approve | existing guarded publish | same; plus first comment and stories (new) |
| 8 first comment, pin, stories | missing | `followups.py`; pin is always `manual_required` |
| 9 result.json | partial | status, mode, music, asset_id, approval_id, per-platform url/post_id/comment/story, errors |
| 10 autostart | bridge kit had `start-bridge.ps1` using the Microsoft Store python stub | `scripts/windows/chiku-autostart.ps1` (not run) |
| safety: test mode | `DryRunPublisher` picked per brand, `Publishing` refuses live publishers | plus a hard stop in `adapters/social/transport.py` |
| safety: licensed audio | blocked | unchanged |
| dashboard API | missing | `/api/chiku/*` |
| config | keys under `[growth]` (wrong table) | `[studio]` and the GHUMR brand |

Deleted as superseded: `jarvis-chiku-integration-v3.patch` (its content is identical to the
tree), `README_INSTALL_V3.md` (install steps for that patch), the abandoned "Muse drop folder"
attempt (`adapters/system/muse_settings.py`, `app/marketing/muse_product.py`,
`adapters/reels/`, `ports/reel_source.py`; nothing referenced them).

## Rules implemented

* No auto-publish: a job is blocked if `[marketing] auto_publish = true`.
* One approval request per final-reel version; one card per version (claim marker written
  before the send, so a crash never sends two). Reject publishes nothing, `result.json`
  says `rejected`.
* `publish_mode = "test"` (default): the whole flow runs, publishers are dry-run, comments and
  stories are skipped, `result.json` says `mode: test`, `status: test_approved`.
* Comments/stories only after a live publish; each is claimed in `job.json` before the call and
  never repeated. A failure there never hides the publish. Pinning is always
  `pin_comment: "manual_required"`.
* Exact licensed Instagram song without a local mode: blocked, never muted, never substituted.
* Claims check (COD, discount, % off, free shipping, sale, offer) on captions and comments.
* AI disclosure: YouTube `synthetic = yes`; Instagram/Facebook have no API field, recorded as such.

## Owner steps

Start the assistant the normal way (the desktop app, or `D:\projects\jarvis\.venv\Scripts\python.exe run.py`).
It starts the bridge watcher itself. See the final report for the exact autostart commands.

Live switch: set `publish_mode = "live"` on the GHUMR brand in `config.toml`, restart.
Autostart: `powershell -ExecutionPolicy Bypass -File D:\projects\jarvis\scripts\windows\chiku-autostart.ps1`
(`-ReplaceOld` drops the old task, `-Remove` undoes). Set `CHIKU_BRIDGE_TOKEN` as a user environment variable yourself.

Tests: full suite 2227 collected, 1 failure (frontend naming rule, see final report); chiku tests 111 pass.
