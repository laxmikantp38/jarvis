---
title: 'JARVIS 2.0 phases 7 and 9: one identity for the whole team, and the app window'
type: 'feature'
created: '2026-12-27'
status: 'approved'
baseline_commit: 'c8c2b23 plus the uncommitted phase 1-8 work'
---

## Phase 7: the team shares one identity
- All seven members get the same short facts block from one place: who the owner is ("Owner & CEO"), who is speaking (from the identity engine
  when it has a result, otherwise "not checked"), this computer and its role, what was last done. No member keeps an own copy.
- Speaker and person mentioned stay separate. In chat and Telegram the speaker is the signed-in or paired owner account, never a guess from the text; a name typed in
  a message is a person mentioned.
- The block says that recognition approves nothing. Test for every member: same facts, no templates or scores in any prompt, an unknown speaker is not called by the owner's name.
- Titles are the same everywhere (Chief of Staff, CGO as a peer reporting to the owner).

## Phase 9: the app window
The owner uses the native desktop window, never a browser tab. Look at everything at 1600x960 (the window's default), 1366x768 and 1920x1080.
- **Top bar is broken at 1600x960:** the page title is squeezed out and overlaps the workspace picker and pills. Evidence:
  `C:\Users\laxmi\AppData\Local\Temp\p4b\desktop-control.png`. Give it a clear order: menu, page title, workspace; then ONE compact status group (role, power, voice,
  computer control) as icons with short labels and details on click; meters; notifications; owner. Move Shut down into the owner menu's end with its existing
  confirmation. Nothing overlaps or wraps at any of the three sizes; keep every function and its keyboard access.
- **Always-visible indicators:** microphone (off, waiting for its name, listening, muted, no sound), camera (off / on; stays off here), computer control (off, ready, acting).
  Words as well as colour.
- **Voice state** shown in plain words from the phase 3 `phase` field.
- **Pages in place:** Desktop Control, Settings > Voice, People and voices, Mona, Devices: one consistent settings layout with a section list; no dead links,
  sensible empty, loading and error states, no "NaN" when a value is missing.
- **Emergency stop** button in the status group: one click, stops voice, media and running actions; turning on again is separate.
- **Native window check:** open the window code path against a dev service if possible; no `window.open`, `target=_blank` without the app's own opener, browser notifications, page
  microphone or camera, or downloads that depend on a browser.

## Limits
Never commit, push, git stash / checkout / reset, start the live service, replace `frontend/dist`, or touch config.toml, secrets or live data. Phase 5 owns `voice_app/`, Settings >
Voice and the Mona page; phase 8 owns the Devices page and devices code: do not redesign their insides while they are working. No assistant name in source. Same visual style (design files 07 and 08). Files under
500 lines. Only your own and related tests.

## Tests and evidence
Vitest for the status group states, emergency stop, missing values, owner menu. Playwright headless screenshots of every main page at the three sizes from a temporary build, with a script that
reports overlapping or clipped top bar items and horizontal scrolling. Save to `_bmad-output/implementation-artifacts/evidence/phase9/`.
