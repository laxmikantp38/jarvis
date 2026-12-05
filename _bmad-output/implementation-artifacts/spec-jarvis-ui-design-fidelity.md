---
title: 'New interface: match the design boards exactly (shell + all 13 pages)'
type: 'feature'
created: '2026-11-28'
status: 'done'
route: 'dispatch'
review_loop_iteration: 0
context:
  - 'D:\projects\jarvis\_bmad-output\planning-artifacts\virtual-company\AUDIT-AND-PLAN.md'
  - 'D:\projects\jarvis\_bmad-output\planning-artifacts\virtual-company\designs\crops\'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The owner says the interface must look exactly like the design boards (owner, 2026-11-28: "design should be exact same as in the design"). The pages work on real data, but their layout, chrome and visual weight differ from the boards:
- the top bar has breadcrumbs instead of a title and subtitle;
- there is no "System Healthy" pill, owner avatar or notification badge;
- the sidebar has no brand subtitle and no online/version card;
- the command bar lacks the mic circle, waveform and round send button;
- cards lack the boards' neon glass glow;
- page compositions differ: the Command Center has a big core on the left with KPI tiles, project cards, employee cards, Today's Activity and Pending Approvals; Team uses large portrait cards; and so on.

The assistant's display name is configuration only. Never write it in source, docs, UI text or assets; read it from the overview.

**Approach:** A pixel-level design pass, page by page. Compare against the cropped boards in `designs/crops/`. Each page appears in up to three variants: `01-*`, `02-*` and `03-*`, plus `04-*` for the office and the Live Operations rail. Owner, 2026-11-28 (later): the real design is `01_All_Pages_Overview.png`. Follow only the `01-*` crops, exactly; boards 02–06 are superseded. Keep every feature and real data.

## Boundaries & Constraints

**Always:**
- **Shell (every page):**
  - Sidebar: logo mark, the assistant name from config, and the subtitle "AI Virtual Company". The 13 sections have the boards' icons; the active item is a glowing cyan pill. The Notifications item shows a red count badge. Workspaces go in a group under the sections. At the bottom, an "<name> Online · v<version>" card with a green ring icon; the version comes from the API.
  - Top bar: page title and subtitle on the left, in place of breadcrumbs. On the right: the "All Projects" workspace selector, a bell with an unread badge, the owner avatar or initials with "Owner / Business Head" and a chevron, and a "System Healthy" pill driven by the real health state.
  - Command bar: a glowing rounded bar with a mic circle on the left, the placeholder "Ask <name> anything… (e.g., "Create UGC video for GHUMR")", an animated waveform while listening, and a round cyan send button on the right. The slash chips (/Status /Create Task /Generate Video /Today's Report /Set Alarm) sit under or beside it as in board 04.
  - Cards: dark navy glass (#0B1A2E to #12263F), 1px cyan border at about 35% alpha, an outer cyan glow, 14–16px radius, and the boards' spacing.
  - Palette from the boards: #071321 primary background, #102A4C secondary, #00BFFF cyan, #895CFF purple, #20D98A success, #FFB547 warning, #FF4D5E danger, #F5F8FC text. Font: Inter or Plus Jakarta Sans.
- **Pages:** match the board composition for each.
  - **Command Center** (`02-01`/`01-01`/`03-01`): large holographic core with name and "AI Operations Manager" on the left. KPI tiles (Projects, Active Tasks, AI Employees, System Health). Workspace project cards with image, Healthy chip, progress %, task and in-progress counts. Four employee cards with avatar, role, status and %. Today's Activity list with time-ago. Pending Approvals with a count badge. Today's plan stays, placed below.
  - **Virtual Office** (`04-*`): the 3D scene as the hero. Overlay cabin cards with status chip, task and %, and a centre panel "Online · Managing Operations" with 4 stats. Right rail "Live Operations" (`04-live-operations`): workspace health cards, Today's Highlights, Next Alarms & Reminders, Telegram Connected. Quick buttons Team View, Activity Stream, Meeting Room, Owner's Cabin.
  - **Projects, Team, Task Manager, Content Studio, Marketing Calendar, Development Center, Reports, AI Control Center, Alarms, Notifications, Settings:** per their crops (headers, tab pills, card grids, chips, charts, tables, toggles, the "+ New/Add/Create" primary buttons).
- **Images:**
  - Projects use the real brand logos and images already in the repos (GHUMR logo/lockup, Bazaar logo), never invented ones.
  - People: show a cast photo when one exists under `static/people/`. Otherwise show a designed avatar: a gradient ring plus initials, or the employee's 3D figure snapshot. Never stock or celebrity faces.
  - Never the Iron Man helmet or Marvel imagery. The core is the original holographic core already in the app.
- **Data:** real data only. A number the boards show that does not exist (for example "System Health 97%") is computed from real health checks or omitted. Nothing is invented.
- **Responsive and accessible:** the layout holds at 1920×1080 and 1366×768, and collapses on narrow screens. Keyboard access and the existing tests are kept.
- **Verification:** screenshot every page at 1920×1080. Compare side by side with its crop. List the remaining differences honestly.
- Decision (owner, 2026-11-28): continuous run pre-approved.

**Never:**
- No fabricated metrics, no Marvel assets, no hard-coded product name, no feature removed, no git commits.

</frozen-after-approval>

## Code Map

- `frontend/src/app/Shell.tsx`, `sections.ts`, `components/CommandBar.tsx`, `components/ui.tsx`, `components/kit.tsx`, `components/Emblem.tsx`, `components/Person.tsx`, `index.css`, `tailwind.config.*`
- `frontend/src/pages/*`

## Verification

- `cd frontend && npm run build && npx vitest run`; `bash scripts/gate.sh` if the backend is touched.
- Screenshots: `node C:\Users\laxmi\AppData\Local\Temp\claude\6e171b2fb3117ee1\0afc8a8c-00ed-439b-96f1-605b1eaf5600\scratchpad\cdp\shot.mjs <url> <out> 1920 1080 9000`

- 2026-12-05: closed on the owner's "flush all pending". Code audit: built and tested (pytest 1192, tsc, vitest 223 green). Remaining live/visual checks moved to deferred-work.md.
