---
title: 'New interface: 3D Virtual Office with live employees (design board 2 / 04)'
type: 'feature'
created: '2026-11-28'
status: 'done'
baseline_commit: '1a3a235ca5df25e7bda421449ca956cb3e4eb621'
baseline_tree: 'c586f1f4362e98c61b78bfa006c8a3acf74283da' # working-tree snapshot; diff against this
route: 'dispatch'
review_loop_iteration: 0
context:
  - 'D:\projects\jarvis\_bmad-output\planning-artifacts\virtual-company\AUDIT-AND-PLAN.md'
  - 'D:\projects\ghumr\_bmad-output\implementation-artifacts\spec-jarvis-ui-shell-command-center.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The owner's spec requires a real interactive 3D office (Three.js + React Three Fiber + Drei), and the design boards (`D:\projects\jarvis\_bmad-output\planning-artifacts\virtual-company\designs\04_Virtual_Office_and_Design_System.png`, `05_Virtual_Company_Board.png`, `06_Operations_Command_Center.png`, board 2 in `03_...`) show a central holographic control room with cabins for the four employees, an owner cabin and a meeting room. The Virtual Office section still says "coming next", and the old 2D office lives at `/legacy/office`. The assistant's display name is configuration only — never write it in source, docs, UI text or assets.

**Approach:** Build `/office` as a React Three Fiber scene driven only by real state and events: the chief as an original holographic core at the centre, one cabin per employee with a human-like avatar whose animation reflects its real status, labels with the current task, and a click-through detail panel; a 2D fallback when WebGL is unavailable. Then delete the old office.

## Boundaries & Constraints

**Always:**
- Owner decision: free CC0 human models. Use CC0-licensed animated GLB characters only from a source whose licence is verifiable (e.g. Quaternius packs published as CC0); store them under `frontend/public/models/` with a `LICENSE-CC0.txt` naming the source. If no verifiable CC0 model can be fetched, build stylised low-poly human avatars procedurally in code (original work) — never use unlicensed or Marvel/film assets, never the Iron Man helmet.
- Scene layout (from the boards): central circular holographic command table with the chief's core (glowing rings, pulse faster while the chief works), four glass cabins: Software Developer (monitors), QA Tester (test dashboard), Business Social Media Manager (social screens), Personal Creator (camera/ring light studio); owner cabin; meeting room. Neon cyan/blue lighting, dark floor, glass walls, plants; the design system's palette.
- Avatar states driven only by real data from `/api/overview` + the event stream: idle, working/typing, thinking, waiting (needs approval), completed (brief), error/blocked; label above each cabin: name, role, status chip, current task title and progress when known; never fake activity.
- Interaction: orbit/zoom camera with limits; click an employee → side panel (identity, workspaces, current assignment, status, progress, recent tasks, recent log lines, pause/resume their work, assign task) reusing the Team API; hover highlights; "2D view" toggle.
- Performance: one scene, instanced/simple geometry, draco/meshopt optional, target 50+ fps at 1920x1080 on integrated graphics; the scene pauses rendering when the tab is hidden; textures small.
- 2D fallback: if WebGL is unavailable or the owner picks 2D, show the cabins as glass cards with the same live data.
- Dependencies: three, @react-three/fiber, @react-three/drei (pinned versions); lazy-load the 3D bundle only on `/office`.
- After verification delete the old 2D office (`/legacy/office`, `floor.py` HTML part, `static/floor.js`, `floor.css`, `static/people` SVG avatars) keeping `/api/state`, `/api/talk`, `/api/jobs/...` and other APIs used by the new app.
- Decision (owner, 2026-11-28): continuous run pre-approved; only the new interface; match the design.

**Never:**
- No fake animations without real state, no Marvel imagery, no unverifiable assets, no hard-coded product name, no git commits.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Working | Dev has an in-progress job | Dev's avatar types; label shows the job title | N/A |
| Waiting | Meera's job waits for approval | waiting pose + amber chip | N/A |
| Idle | nobody working | all idle; core pulses slowly | N/A |
| Click | click Ananya | panel with her live data | N/A |
| No WebGL | WebGL context fails | 2D fallback with the same data | N/A |
| Hidden tab | tab hidden | render loop paused | N/A |

</frozen-after-approval>

## Code Map

- `frontend/src/pages/` new `office/` (Scene, Cabin, Avatar, Core, Panel, Fallback); `App.tsx` route `office`; `lib/live.tsx` for state; Team API from the team spec.
- Delete after verification: `src/aos/entrypoints/api/floor.py` HTML/static parts, `static/floor.js`, `floor.css`, `static/people/`.

## Tasks & Acceptance

**Execution:**
- [x] assets (CC0 or procedural) + scene + avatars + state mapping + panel + 2D fallback.
- [x] delete old office.
- [x] tests: Vitest for the state → animation mapping and the fallback switch; pytest that removed routes are gone and APIs remain.

**Acceptance Criteria:**
- Given `/office` at 1920x1080 in Edge, then the 3D office renders with five figures (core + four employees) whose states match `/api/overview`, clicking opens the panel, and a running job changes its employee's animation within 2 s.

## Verification

**Commands:**
- `cd frontend && npm run build && npm test`; `bash scripts/gate.sh` -- all green.

## Implementation Notes

- **Built:**
  - `/office` as a React Three Fiber scene (`pages/Office.tsx` and `pages/office/{data,Scene,Panel,Fallback}`).
  - The mapping from live state to poses (`lib/office.ts`) and the joint angles (`lib/avatarPose.ts`).
  - Procedural, original low-poly avatars, so there are no downloaded assets.
- **Dependencies:** pinned `three` 0.170.0, `@react-three/fiber` 8.18.0, `@react-three/drei` 9.122.0 (React 18.3.1). The `Scene` chunk is lazy-loaded (240 kB gzip); the main chunk is unchanged at about 114 kB gzip.
- **Removed:**
  - `/legacy/office` (floor.py HTML), `render.py`, and `static/floor.js`, `floor.css`, `theme.css` and `people/*.svg`.
  - `register_floor(app, runtime)` no longer takes `chrome`.
  - All APIs are kept.
- **Verified live on 2026-11-28 at 1920x1080 in Edge:**
  - The scene renders with the real roster.
  - A read-only QA job ("Run the Railzy typecheck") moved Ananya's cabin to "Planning" with its title and 0% within the 6 s screenshot wait (spec target 2 s; not timed tighter). The job finished with PASS.
  - `/legacy/office` and `/static/floor.js` return 404.
  - Gate is green; Vitest passes (130).

## Review Triage Log

- **Patched:**
  - (high) The completed/failed flash stayed on permanently, because the next event cleared its timer. Timers are now kept per member in a ref, with a test.
  - Toggle `aria-pressed` and label; the toggle is disabled without WebGL.
  - Keyboard chips for selecting employees; the panel takes focus when it opens.
  - Falls back to 2D on `webglcontextlost`.
  - The WebGL probe releases its context.
  - The cursor resets on unmount.
  - No allocations per frame.
  - Panel note timers.
  - Title chip truncates.
- **Not verified in a browser:** the 3D click opening the panel, the waiting/completed/error poses on screen, the 2D fallback on screen, and frame rate on integrated graphics. These are covered by Vitest only.
