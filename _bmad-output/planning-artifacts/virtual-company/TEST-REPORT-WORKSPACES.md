# Workspace addendum: test report

Run on 2026-11-28 at about 21:40 IST, against the live service on 127.0.0.1:8420 at migration 0016.

The gate is all green: ruff, ruff format, mypy (250 files) and the full pytest suite. The frontend builds and all 117 Vitest tests pass.

Nothing was published to any real social account. Every account below shows as "not connected", so publishing is off.

| # | Check | Result | Evidence |
|---|-------|--------|----------|
| 1 | All four workspaces appear | **Passed** | `/api/projects` returns ghumr, bazaar and railzy (business) and etu (personal). The sidebar and the selector list all four. |
| 2 | Workspace switching works | **Passed** | `/api/tasks/board?project=X` returns only X's jobs (ghumr 13, bazaar 1, railzy 1, etu 3). Every page reads the same selector. |
| 3 | Each website has independent project management | **Passed** | `/api/workspaces/{ghumr,bazaar,railzy,etu}` each return 200 with their own site, repo, memory, tasks, assets and settings. |
| 4 | GHUMR social accounts mapped correctly | **Passed** | `/api/social`: GHUMR has YouTube @Ghumr, Facebook ghumr.in and Instagram ghumr.in. Bazaar and Railzy have no accounts registered yet. All are "not connected". |
| 5 | Explore The Unmapped social accounts mapped correctly | **Passed** | `/api/creator`: YouTube @ExploreTheUnmapped, Facebook and Instagram explore_the_unmapped, using the credentials `youtube_refresh_token_etu` and `meta_token_etu`. These are separate from the business credentials. |
| 6 | The business manager cannot publish to personal accounts | **Passed** | PublishGuard checks the brand's workspace and division before every publish. The guard and division tests pass. `/social` never lists etu. |
| 7 | The personal creator cannot publish to business accounts | **Passed** | Same guard. The division file guard refused Zoya's business reads live earlier today, logged with stage `division`. `/creator` lists only etu. |
| 8 | Tasks go to the right employees and workspaces | **Passed** | Live routing earlier today: a Railzy job went to QA; "update on Bazaar" went to bazaar; etu went to Zoya. The board per workspace shows only its own members' jobs. |
| 9 | Telegram commands identify the workspace | **Pending (owner)** | Telegram uses the same intake path, which is covered by passing tests and checked live through `/api/command`. A real Telegram message from the owner's phone has not been sent. |
| 10 | Voice commands identify the workspace or ask | **Passed (text path) / Pending (microphone)** | `POST /api/command` "Create an Instagram campaign" returned "Which workspace - GHUMR, GHUMR Bazaar or Railzy?". The microphone sends text to the same endpoint; a real spoken test is pending. |
| 11 | Reports show the correct workspace data | **Passed** | `/api/reports?project=ghumr&days=30`: the by-workspace breakdown is GHUMR only, with 8 completed, 5 failed, 6 videos and 69 model calls. etu and all are scoped the same way. |
| 12 | Calendar filters work | **Passed** | Nov–Dec: "all" has 256 items (227 triggers and 29 posts); ghumr has 15 posts, all GHUMR; railzy and etu have 0. etu's creator calendar also has nothing planned in that range. |
| 13 | Existing functionality keeps working | **Passed** | Gate green. `status` command answers. Approvals, the job engine, the alarm scheduler (an alarm fired on time at 21:31 IST, and snooze worked), the event stream and the NVIDIA model all still work. |
| 14 | Integrations, credentials and task history intact | **Passed** | Live DB has 112 jobs, 1,290 events and is at migration 0016. The NVIDIA key is still in the keychain (provider shows "stored"). Backups were taken before every migration. |

## Pending and needs the owner

- A real Telegram message naming a workspace (check 9).
- A spoken command through the microphone (check 10).
- Social tokens for any live publishing. Publishing stays off until they are added.
