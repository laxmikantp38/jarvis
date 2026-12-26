---
title: '3D Office, foundation: navigable office, stand-in people driven by real status, walking between rooms'
type: 'feature'
created: '2026-12-07'
status: 'superseded'
route: 'dispatch'
context:
  - 'C:\Users\laxmi\Downloads\jarvis-office-kit\PROMPTS.md'
  - 'D:\projects\jarvis\frontend\src\pages\office\geometry.ts'
---

<frozen-after-approval reason="human-owned intent">

## Intent

**Problem:** The owner's spec (2026-12-07, "Realistic Virtual Office & Human AI Employees") asks for a real-time 3D office. Employees should walk between rooms, sit, work, and face him and talk, all driven by real backend status rather than looping videos. The owner chose to do both (2026-12-07):
- **Route 3:** photo-real video clips on the 2D office picture, which stays the main view.
- **Route 1:** a separate 3D Office view. It uses realistic rigged avatars (Avaturn GLB with face blendshapes, plus Mixamo animations) that the owner will supply later.

This spec is **phases 1, 2, 4 and 5 of the owner's spec, built with stand-in characters**. Swapping in the real avatars, conversations and lip-sync, and meetings come in a later spec.

**Approach:**
- **Where it lives:** a new lazy-loaded page, "3D Office", reached from a toggle on the Virtual Office page. It is never loaded unless opened (light on resources).
- **Rendering:** React Three Fiber plus Drei, added to frontend/.
- **The office:** real 3D geometry following the layout of the new picture (frontend/public/assets/studio/design/office-scene-v2.webp). Rooms:
  - the owner's cabin (top-left), the meeting room (top-right) and the central globe;
  - four glass cabins: Dev mid-left, Ananya mid-right, Meera bottom-left, Zoya bottom-right;
  - the lounge (bottom-centre) and a corridor.
  - Each room has glass walls with door gaps, and desks, chairs and monitors as simple well-lit low-poly shapes. The look follows the picture's palette: dark floor, cyan/blue edge light, warm accents, a city-skyline backdrop plane. It must look polished, not grey boxes.
- **Location ids:**
  - rooms: `owner_cabin`, `meeting_room`, `dev_cabin`, `qa_cabin`, `marketing_cabin`, `video_studio`, `lounge`, `ops_centre`;
  - seats: named chair anchors per room (each member's desk chair, five meeting chairs, lounge chairs, and the owner's chair plus Mona's chair in the owner's cabin).
- **Characters:**
  - One component per member, loading `/assets/characters/<key>/model.glb` if it exists. Until then it uses a stand-in: a CC0 rigged humanoid if one can be bundled with a clear licence (e.g. Quaternius Universal Base Characters + Universal Animation Library, CC0), otherwise a clean stylised mannequin.
  - Each wears their colour, with a floating name tag.
  - Animation states: idle, sit, sitIdle, type, think, walk, talk, listen. With the stand-in they can be procedural; the clip names are fixed so real Mixamo clips drop in later.
- **Navigation:**
  - Walkable floor plus obstacles, with a grid or navmesh A* path, avoiding walls and desks and passing through doors. The path is smoothed and walked at a realistic speed, turning to face the direction of travel.
  - A seat is reserved while it is taken, so no two people share a chair.
  - Several people can walk at once.
- **Status (backend is the source of truth):**
  - The page reads the same live team data the 2D office uses (existing endpoints/WebSocket or polling, whichever the 2D office uses).
  - A member with an open job sits at their own desk and works (type/think cycle). Free members idle at their desk.
  - A meeting/away state walks them to the meeting room.
  - The floating status panel shows the name, state and real task title; progress is shown only when real (never invented).
- **Movement commands:**
  - A frontend store action `moveEmployee(key, location)`.
  - A small backend endpoint plus event (`POST /api/office/move {member, location}`, broadcast to the page) so the orchestration can call it later.
  - UI: right-click a person (or a menu on the selected person) → "Go to…" with the rooms.
  - "Call to my cabin" walks them to a standing spot facing the owner's desk.
- **Camera:**
  - Modes: overview (default; angle similar to the picture), focus room, follow selected person, free orbit with limits, and reset. Transitions are smooth.
  - Click to select; the selection opens the same details panel as the 2D office.
- **Performance:**
  - Graphics setting Low/Balanced/High, defaulting to Balanced. No real-time shadows on Low or Balanced, and capped DPR.
  - Rendering pauses when the tab is hidden.
  - The three.js bundle is code-split so the rest of the app is unaffected.
  - Target 30 fps on this PC (16 GB, AMD GPU, Windows 10).

## Boundaries

- Never change task execution, intelligence, Telegram or the DB schema (except a tiny location field if needed, which is optional; in-memory is fine).
- The 2D Virtual Office stays the default and keeps working.
- No faked activity: what the 3D people do follows backend status only.
- No new always-on backend workers. No git commits. Never write the assistant's name as a literal in source. 500-line module cap.
- Assets: only clearly licensed (CC0 / MIT) ones, with the licence file kept next to them.

## Acceptance

- Opening "3D Office" shows the office with all six members plus the owner's chair; switching back to 2D works.
- Starting a real job for Dev makes his 3D figure sit and work; finishing it returns him to idle. The status panel shows the real title.
- "Go to → Meeting room" on Dev walks him there along a path through doors, with no clipping through walls or desks, and he sits in a free chair. "Back to desk" returns him.
- Two people sent at once both walk and never share a chair.
- Calling Mona to the owner's cabin walks her to the spot facing the owner's desk.
- Camera modes work; frame time is acceptable on Balanced (measure and report the fps).

</frozen-after-approval>

## Verification

- frontend: `npx tsc --noEmit -p .`, `npx vitest run`, `npx vite build`.
- Backend: `.venv\Scripts\python.exe -m pytest -q`, `ruff check src tests`, `mypy src`.
- Live: screenshot the 3D Office in the desktop "Jarvis" window and report the fps.
