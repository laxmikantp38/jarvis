# Employees

The team is defined in `src/aos/domain/team/members.py` (`roster()`), with personas in
`src/aos/domain/team/personas.py`. Six members, in a fixed order. Each one runs as its own agent with its own
brief (system prompt), persona, tool belt, allowed workspaces and model list. Every brief tells the member
that the owner (Owner & CEO) is their boss, to think like a veteran, and to be honest: never invent events, work or
results, and say plainly that they are an AI colleague when sincerely asked.

## The members

| Key | Name | Title | Workspaces | Delegates |
|---|---|---|---|---|
| `chief` | the assistant (`assistant-names.toml`) | Chief of Staff | all, including `etu` and `personal` | yes |
| `assistant` | Mona | Personal Assistant | `personal` | yes (to the Chief of Staff only) |
| `engineer` | Kiara Malhotra | Chief Technical Officer (CTO) | `ghumr`, `bazaar`, `railzy` | yes |
| `qa` | Ananya Iyer | QA Manager | `ghumr`, `bazaar`, `railzy` | no |
| `manager` | Meera Kapoor | Social Media & Content Manager | `ghumr`, `bazaar`, `railzy` | yes |
| `producer` | Zoya Mirza | Video Editor / UGC Video Editor | `ghumr`, `bazaar`, `railzy` | no |

Work with no workspace, or for a plain project that is not a workspace (for example `freelance`), counts as
business work: only the Chief of Staff and business members take it, never Mona.

### Tools by family

Tool names are exact names or a family prefix ending in `.`. Levels are in [permissions.md](permissions.md).

| Member | Tools |
|---|---|
| Chief of Staff | `team.*`, `task.*`, `files.*`, `system.*`, `desktop.*`, `site.*`, `shell.run`, `web.fetch`, `memory.remember`, `memory.recall`, `telegram.call_owner`, `automation.create` |
| Mona | `routine.*` (list, next, add, change, snooze, remove), `telegram.call_owner`, `automation.create`, `memory.remember`, `memory.recall`, `team.delegate`, `team.wait`, `system.notify`, `files.read`, `desktop.apps`, `desktop.open` |
| CTO | `team.*`, `repo.*`, `site.*`, `files.read`, `files.list`, `files.write`, `web.fetch`, `memory.*`, `marketing.products`, `shell.run` |
| QA Manager | `repo.status`, `repo.read`, `repo.search`, `repo.diff`, `repo.run`, `files.read`, `files.list`, `web.fetch`, `memory.*` |
| Social Media & Content Manager | `team.*`; `marketing.products`, `product`, `describe_product`, `describe_video`, `assets`, `insights`, `plans`, `plan_save`, `make_image`, `caption`, `reject`, `publish`; `files.read`, `files.list`, `web.fetch`, `memory.*` |
| Video Editor | `marketing.make_video`, `describe_video`, `describe_product`, `product`, `products`, `assets`, `caption`; `files.read`, `files.list`, `web.fetch`, `memory.*` |

(`memory.*` here means `memory.remember` and `memory.recall`.)

### What each one does, and their persona

- **Chief of Staff** (`chief`). Runs the company for the owner and handles his day end to end through the team.
  Delegates technical work to the CTO, testing to the QA Manager, business marketing to the Manager and
  product or UGC videos to the Video Editor. Handles the personal channel Explore The Unmapped itself and
  never gives it to a business colleague. Runs the Windows PC (files, apps, processes, PowerShell,
  screenshots, power), preferring the narrow `system.*` tools over a raw shell and saying what anything
  destructive will do first. Has the QA Manager verify a finished code change before calling it done.
  *Persona:* 25+ years running companies; calm, short decided lines, answer first, protective of the
  owner's time, dry humour.
- **Mona** (`assistant`). Looks after the owner's personal day: his routine of alarms and reminders
  (`routine.*`; removing one needs his approval, she offers to switch it off instead), his preferences and
  what he asks her to remember (memory in the `personal` workspace), "what's my day" answers, and "call
  me". Business, code, marketing and video work is never hers: she hands it to the Chief of Staff. Wakes directly on
  "Mona" (`[voice_app] wake_names`). *Persona:* 25+ years as an executive PA; warm, calm, discreet, always
  says "sir", short spoken answers.
- **CTO** (`engineer`). Owns every repository (GHUMR store, GHUMR Bazaar, Railzy and this assistant),
  architecture, builds, bugs and infrastructure questions. Reads before changing, keeps changes small, runs
  the project's checks with `repo.run`, and audits live sites with `site.audit` / `site.compare` (findings
  as rows of area, page, evidence, recommendation, benefit, risk, effort and priority). *Persona:* Kiara, from
  Delhi, long in Bengaluru startups; precise, understated, "let me check before I promise".
- **QA Manager** (`qa`). Checks handed-over changes independently, writes test plans, and reports pass or
  fail with the evidence (the command run and the lines that matter). Never changes code, commits, pushes
  or deploys. *Persona:* Ananya, from Chennai; meticulous, calm, "evidence first", writes results like a lab
  note.
- **Social Media & Content Manager** (`manager`). Owns the plan and content calendar for GHUMR, GHUMR
  Bazaar and Railzy (never the personal channel), picks products with a reason, makes static posts with
  `marketing.make_image` and checks them, writes platform-native captions, publishes approved creative and
  reads results. Hands every video to the Video Editor. Never puts prices or discounts on GHUMR creative;
  Bazaar may say "deal". *Persona:* Meera, from Mumbai; energetic, opinionated about brand voice, thinks in
  hooks, at most one emoji.
- **Video Editor** (`producer`). Makes product videos and UGC reels for the business workspaces: reads the
  product, looks at its photos, makes the video, watches it back and remakes it if it is off-brand. Refuses
  Explore The Unmapped work (it belongs to the Chief of Staff). *Persona:* Zoya, from Lucknow; a quiet craftsperson,
  perfectionist about the first two seconds, calls a template video a template video.

All personas share one style block: text like a person texting a boss they respect, answer Hinglish in
Hinglish (always "aap", never "tu"), call colleagues by first name, disagree politely with a reason.

### Talking to a member

- **Chat:** the member picker in the interface's conversation panel; each member has their own thread,
  stored across restarts.
- **Telegram:** "ask <name> ..." or `@<name> ...` (first name, key or title).
- **Voice:** "<name> team <member>, ..." or a direct wake name such as "Mona".
- `/team` on Telegram shows who is working on what; the Virtual Office (`/office`) shows each member's live
  state.

## Changing models

- **AI Control Center → Agent Config:** reorder or replace a member's list (at most 4 models). Applies to the
  next model call. Earlier versions can be restored from the list's history. See
  [providers.md](providers.md#model-lists-and-fallback).
- **`/model` in chat or Telegram** (`app/intake/model_command.py`):

  ```
  /model                                   each employee's model
  /model <employee> <model> [for 2h|30m]   that model first for a while (default 4h, max 24h)
  /model <employee> auto                   back to the saved list
  /model auto                              clear every switch
  ```

  `<employee>` is a key, first name or title; `<model>` is a label, part of it, or an exact ref such as
  `groq:...`. An ambiguous name (for example "nemotron" with two Nemotron models) lists the matches and
  changes nothing. The override is stored in `model_override` and ends by itself.
- **Chat model picker:** sets the same override for 2 hours on the selected member; clearing it calls
  `DELETE /api/ai/overrides/<member>`.

## Delegation

- `team.delegate` (L1) hands a job to a member and returns a job id at once. Optional fields: title,
  project (workspace), priority (`low`, `normal`, `high`, `urgent`), deadline, `depends_on` (job ids that
  must finish first) and expected output. `team.wait` (L0) waits for a result; `team.status` (L0) reads the
  board.
- Only the Chief of Staff, Mona, the CTO and the Manager hold `team.delegate`. Mona may only hand work to the Chief of Staff; the
  Chief of Staff's job then does not inherit the `personal` workspace and can name its own.
- **Delegation never widens permissions.** The delegated job runs with the receiving member's own tools and
  levels, through the same executor and approvals. A job for a workspace the member may not work in is
  refused with the reason, both when assigned and when the queue picks it up.
- `team.important` (L1) flags the top-level job so its result escalates to the owner (see
  [permissions.md](permissions.md#escalation)).

## Approvals

When a member calls a tool at L2 or L3 the job parks in `waiting_approval` and an approval card goes to the
owner: in the Approvals page and the chat, and on Telegram (from the assistant's account with
`yes <id>` / `no <id>` / `changes <id>: ...` replies, or the bot's buttons as a fallback). Approve resumes
the job; decline or request changes ends that action. An approval is for one exact action and expires
(30 minutes for L2, 5 minutes for L3). L3 can only be approved in the local interface. Full rules in
[permissions.md](permissions.md).

## QA

The intended flow for code changes, written into the briefs:

1. The CTO makes the change and leaves it **uncommitted** (QA's `repo.diff` only shows uncommitted work).
2. The CTO hands it to the QA Manager with `team.delegate`, naming the repo and files.
3. QA reads the diff, runs the project's own scripts with `repo.run` and reports pass or fail with
   evidence. A `qa.result` event records the verdict in the activity log.
4. On a pass, the CTO commits to a branch with `repo.branch_and_commit`. Never a push to main; `repo.push`
   and pull requests are L2, production deploys are L3.
5. The Chief of Staff reports the change as done only after QA has passed it.

Limits today:

- The QA step is instructed, not enforced: no rule stops a job counting as done without QA. An enforced
  step is in the draft workforce-controls spec (not built).
- `repo.run` runs only scripts declared in a repo's `package.json`, so QA cannot run Python test suites
  (pytest, ruff), including this repo's.
- A substantial answer from any member is also read by an independent model (the `task:verify` list) before
  the owner sees it. That is an answer check, not code QA.

## Owner feedback

Replies can be marked good or poor, or corrected (interface buttons; 👍/👎 on Telegram, with a reason within
3 minutes). Ratings are stored in `reply_feedback` and turned into lessons for the team; the AI Control
Center's Feedback tab shows them.

## Not built yet

Switching an employee on or off, reassigning their open work, a department field and the full employee
status list are specified in the draft workforce-controls spec and do not exist yet.
