---
title: 'Animate the existing Command Center and Virtual Office (no redesign)'
type: 'feature'
created: '2026-11-29'
status: 'done'
route: 'dispatch'
review_loop_iteration: 0
context:
  - 'D:\projects\jarvis\_bmad-output\planning-artifacts\virtual-company\designs\07_Command_Center_Final.png'
  - 'D:\projects\jarvis\_bmad-output\planning-artifacts\virtual-company\designs\08_Virtual_Office_Final.png'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The owner is happy with the current Command Center and Virtual Office design and wants them animated and alive, reflecting real activity. The design must not change (owner, 2026-11-29: "ANIMATE THE EXISTING DESIGN. DO NOT REDESIGN IT."). The assistant's display name is configuration only. Never write it in source, docs, UI text or assets.

**Approach:** Both pages are built from flat design artwork, cropped from designs 07 and 08 and the office backdrop. There are no 3D models or rigs; R3F, three and GLB assets were removed. So the animation is 2.5D layering over the existing art:
- **Effect overlays** placed exactly on painted elements: glow pulses, ring arcs, scan lines, screen content, particles, light sweeps.
- **Sprite layers** cut from the same art (an avatar's forearms and hands, head and shoulders, a monitor face, the helmet and globe), animated with small transforms such as typing jitter, breathing, nodding or a slow globe turn.
- **No new dependencies.** CSS keyframes and transforms, `requestAnimationFrame` canvas for particles and waveforms, and the Web Audio `AnalyserNode` for real audio. Framer Motion and GSAP are not installed and are not needed.

Every layer is additive and removable. With animations off, or with `prefers-reduced-motion`, the page is pixel-identical to today.

## Boundaries & Constraints

**Always:**
- **Design is untouched:** no change to layout, positions, sizes, colours, fonts, backgrounds, components or navigation. Overlays sit at the exact coordinates of the elements they animate. Sprite layers are cut from the same images at the same pixels, so at rest they line up perfectly.
- **Mapping document first:** before implementing, write `frontend/docs/animation-map.md`. It is a table with these columns: existing component or element, animation effect, trigger condition, duration and easing, backend event or state dependency, and reduced-motion behaviour. The animations below are the starting list.
- **Command Center:**
  - Globe: a slow rotation illusion, either a masked longitude-line drift over the painted globe or a slow rotation of the globe sprite inside its circle (about 60 s per turn).
  - Orbital and platform rings: independent rotating arcs and dashes overlaid on the painted rings, each at a different speed and direction.
  - Particles: a subtle drift on a transparent canvas over the hero.
  - Holographic glow: a gentle pulse, roughly 4–6 s.
  - Light sweep: occasional and soft across the backdrop. There is no parallax that moves card positions.
- **Core states**, from real state:
  - idle: slow pulse;
  - listening: the mic is recording (from the command bar), shown as brighter rings reacting to mic level;
  - thinking: a command is in flight (between send and reply), shown as faster orbit dashes;
  - speaking: a TTS reply is playing, with the glow driven by the output level;
  - working: the chief has a running job.
- **Voice waveform** in the command bar: bars driven by the real mic input level while recording and the real output level while speaking. It is still when idle.
- **KPI numbers and charts:** a short count tween when a value changes on a live update, and a chart path transition. No random motion.
- **Status chips and dots:** a soft pulse on working or online states only.
- **Virtual Office**, with everything in place:
  - **Each employee from real state:**
    - idle: breathing, a slight head sway;
    - working: role activity:
      - developer: typing hands, a code scroll on the monitors;
      - QA: checkmarks ticking on the test screen, a head turn between screens;
      - social: the planner screen updating, a cursor moving;
      - creator: the timeline playhead moving, the ring light glow;
    - completed: a 6 s success glow on the cabin and the status bar;
    - failed or blocked: a red pulse;
    - waiting for approval: an amber pulse.
  - **Monitors and holographic screens:** subtle scrolling and flicker overlays clipped to the painted screen areas.
  - **Lights, particles and rings:** central rings rotate and pulse; the ceiling ring has a light sweep; particles drift.
  - **Interactive elements:** clicking a cabin or a room button gives a short highlight or "door glow" animation. The art has no doors, so no new objects are added.
- **Real backend only:**
  - States come from `/api/overview` plus the SSE events (`task.*`, `agent.*`, `approval.*`), the command bar's recording, in-flight and speaking state, and the running jobs.
  - No fake progress, and no animation implying work that isn't happening.
- **Toggle and reduced motion:**
  - An "Animations" on/off control in the command bar's "…" menu, remembered per browser with try/catch; default on.
  - With `prefers-reduced-motion: reduce` or the toggle off, there is no motion: overlays are hidden or static and sprites sit at rest.
- **Performance:**
  - One rAF loop per page, paused while the tab is hidden.
  - GPU-friendly transforms and opacity only.
  - Canvas DPR capped at 1.5.
  - No layout shifts (overlays are absolutely positioned and pointer-events: none).
  - Target 50+ fps at 1920×1080 on the owner's Intel HD 530.
- **Before and after:**
  - Screenshot both pages (1909×930 and 1920×1080) before any change.
  - After the change, screenshot again with animations OFF and pixel-diff against the before shots (scratchpad `cdp/diff.mjs`, pixelmatch). The diff must be about 0, apart from live data such as the clock and counts.
  - Also capture a few frames with animations ON to show motion.
- **Tests:** Vitest for the state → animation mapping (each employee state, each core state), reduced-motion and toggle-off rendering no motion layers, and the waveform using a fake AnalyserNode.
- Decision (owner, 2026-11-29): continuous run pre-approved.

**Never:**
- No redesign, no new environment, no replaced art.
- No new heavy dependencies.
- No fake activity.
- No hard-coded product name.
- No git commits.

</frozen-after-approval>

## Verification

- `cd frontend && npx tsc --noEmit && npx vitest run`; `bash scripts/gate.sh`.
- Animations OFF pixel diff ≈ 0 vs before shots; ON frames show motion; fps sampled with `performance.now` in the page.

- 2026-12-05: closed on the owner's "flush all pending". Code audit: built and tested (pytest 1192, tsc, vitest 223 green). Remaining live/visual checks moved to deferred-work.md.
