# Animation map: Command Center and Virtual Office

Rule: animate the existing design, do not redesign it. Both pages are flat artwork cropped from the
designs, so every effect is an additive overlay (CSS keyframes, a canvas, Web Audio) placed on the pixels
of the thing it animates, or a sprite that is a crop of the same image at the same pixels. Nothing is
mounted when animations are off, so the pages are then pixel-identical to the flat design.

Switches: the "Animations" checkbox in the command bar's "..." menu (kept per browser, default on) and
`prefers-reduced-motion: reduce`. Either one off means no motion layer renders (`lib/motion.ts`,
`<html data-motion="on|off">`). One shared rAF loop (`onFrame`) drives every canvas and meter; it sleeps
while the tab is hidden. Canvas DPR is capped at 1.5. Only transforms and opacity are animated (SVG dash
offsets only on a handful of thin rings).

Real state only. Sources: `/api/overview` (chief and employee presence, KPIs), the SSE events
(`task.*`, `agent.*`, `approval.*`, through `useLive` and `useOffice`), and the command bar's own
recording / in-flight / speaking state (`lib/voiceState.ts`). Employees are idle unless a real job runs.

## Core states, first version (superseded: see "Centre hologram" below, where idle became listening)

| State | Real trigger | Look |
|---|---|---|
| idle | none of the below | slow ring drift (1x), glow pulse about 5 s |
| listening | command bar is recording | brighter rings and glow that follow the microphone level (AnalyserNode) |
| thinking | a command is in flight (send to reply), or chief presence "thinking" | ring dashes about 3x faster, glow 2.4 s |
| speaking | a spoken reply is playing | glow driven by the output level (AnalyserNode on the clip) |
| working | chief presence "working" (a running job) | rings 1.4x faster, glow 3.2 s |

Precedence: listening, speaking, thinking (command bar), then chief working / thinking, then idle.

## Command Center

| Element | Effect | Trigger | Duration / easing | Backend dependency | Reduced motion / off |
|---|---|---|---|---|---|
| Hero globe (painted dotted sphere) | masked longitude lines drifting over the sphere, helmet area left clear | always (ambient) | 60 s per turn, linear | none (ambient) | not mounted |
| Helmet ring | rotating dashed arc on the painted ring | always; speed by core state | 36 s linear, faster when thinking | core state | not mounted |
| Platform rings (3) | independent dashed arcs on the painted ellipses, different speeds and directions | always; speed by core state | 22 s cw, 31 s ccw, 44 s cw, linear | core state | not mounted |
| Holographic glow | soft radial pulse behind the helmet | always; period and drive by core state | 5 s ease-in-out (3.2 s working, 2.4 s thinking); level driven when listening / speaking | core state, mic / output level | not mounted |
| Particles | about 28 drifting motes on a transparent canvas over the hero | always | rAF, slow drift, DPR <= 1.5 | none | not mounted |
| Backdrop light sweep | one soft diagonal band crossing the page, then a long rest | always (occasional) | 20 s loop, ease-in-out, sweep is 35% of it | none | not mounted |
| KPI tiles (numbers) | count tween from the old value to the new | a live update changes the value | 600 ms ease-out | `/api/overview` KPIs, `/api/report` | plain number |
| Performance chart | line and area paths morph to the new shape | the series changes | 600 ms ease | `/api/report` | path applied at once |
| Status chips and dots ("Healthy", Online) | soft glow pulse on the dot | tone is ok or cyan (healthy / online) only | 2.4 s ease-in-out | site checks, overview.online | static dot |
| Voice waveform (command bar) | bars follow the real level: microphone while recording, output while speaking; still when idle | listening or speaking | per frame, 70 ms smoothing | MediaRecorder stream, reply audio | existing static bars |

## Virtual Office

Coordinates are scene pixels (1102 x 815), shared with the status bars (`pages/office/geometry.ts`).

| Element | Effect | Trigger | Duration / easing | Backend dependency | Reduced motion / off |
|---|---|---|---|---|---|
| Employee body and head (4 sprites, crops of the scene) | breathing (about 0.6% vertical scale) and a slight head sway | employee is in a cabin (any pose) | 4.2 s and 6 s ease-in-out | overview team | not mounted |
| Developer | typing hands (forearm sprite jitter), code scrolling on the three monitors | pose working (running job) | 0.18 s steps; 7 s linear scroll | overview + `/api/team` current job, SSE `task.*` | not mounted |
| QA | checkmarks ticking on the test screen, head turn between screens | pose working | 5 s tick cycle; 5 s ease head turn | same | not mounted |
| Social manager | planner screen bars updating, a cursor moving | pose working | 2.4 s bars; 7 s cursor path | same | not mounted |
| Creator | timeline playhead moving, ring light glow, typing hands | pose working | 6 s linear; 2.4 s pulse | same | not mounted |
| Monitors and holographic panels | faint scan band and flicker clipped to each painted screen | always (screens are on) | 3.6 s linear, steps flicker | none | not mounted |
| Completed | 6 s green glow on cabin outline and status bar | pose completed (`task.completed` flash) | 6 s ease-out, once | SSE `task.completed` | not mounted |
| Failed / blocked | red pulse on cabin and status bar | pose error (`task.failed`, blocked) | 1.6 s ease-in-out, repeating | SSE `task.failed`, presence | not mounted |
| Waiting for approval | amber pulse | pose waiting (`approval.*`) | 2 s ease-in-out, repeating | job status waiting_approval | not mounted |
| Planning | soft violet pulse | pose thinking | 2.4 s | presence thinking | not mounted |
| Central globe ring and platform rings | rotating dashed arcs, glow pulse by core state, longitude drift | always; speed by core state | as Command Center | core state | not mounted |
| Ceiling ring | a bright arc travelling round the orange ring (light sweep) | always | 9 s linear | none | not mounted |
| Particles | drifting motes over the scene | always | rAF | none | not mounted |
| Cabin click, room buttons | short "door glow" highlight on the clicked cabin or room | click | 900 ms ease-out (room: its existing 2.6 s border pulses) | none (interaction) | existing static highlight only |

## Centre hologram, both pages (rounds 2 and 3; its "listening" default is now the calm idle state, see round 4)

Supersedes the earlier "idle pulse". The core is always alive. Default state is **listening**; a command at
work (**thinking**, **working**, **speaking**) runs everything 1.5x to 3x faster and stronger. States
(`lib/stateMap.ts`): the command bar phase wins (recording, in flight, speaking); otherwise the chief's real
presence from the overview, or the chief's job events (`task.started`/`agent.started` to
`task.completed`/`task.failed`/`agent.completed`, so a Telegram command counts, with a 3 min safety timeout).
Rates: listening 1x, speaking 1.5x, working 2.6x, thinking 3x. Everything below is drawn on the page's one
core canvas (30 fps, shared rAF loop) except the glow and the name shimmer (CSS).

| Layer | Listening | Command state | Real input |
|---|---|---|---|
| Globe grid (longitude and latitude) | turns once per 26 s, clipped to the sphere, helmet area clear | 2.6-3x | core state |
| Scan ring | up and down the sphere every 3.5 s | continuous, about 1.2 s | core state |
| Helmet eyes and glow | breathe on a 2.5 s cycle | full brightness, about 1 s cycle | core state |
| Waveform ring round the globe | gentle synthetic undulation | strongly active; mic recording and speaking use the real level | AnalyserNode (mic, output) |
| Beam column and rising streaks | column with an energy band about every 1.5 s | bands 2.6x faster | core state |
| Particle swirl (up to 90, scaled by the governor) | 60% of the budget, spiralling up round the globe | full budget, fast | core state, fps governor |
| Orbiting nodes (4, tilted ellipses, faint trails) | different speeds | 2.6-3x, brighter | core state |
| Halo rings (2, outside the sphere) | one dashed, one carrying light pulses, different tilts | faster, brighter | core state |
| Hex shimmer | a hex-grid wave across the sphere every 5 s | every 1.7 s | core state |
| Platform rings | alternating directions, faint dash pulse | faster and brighter | core state |
| Electric arcs sphere to platform | none | three short jagged arcs, re-rolled 14x/s | core state |
| Burst ring | on send (listening to a command) | expanding ring, 1 s | command bar, chief events |
| Completion pulse | when the command is done: one bright pulse, 1 s, then listening | | command bar, chief events |
| Side panel data lines (office art only) | scrolling lines in the four holographic panels | 2.6x | core state |
| Name shimmer | a soft band across the name every few seconds (a copy drawn from `data-text`, the real text is untouched) | same | none |

Reduced motion and Animations off: none of it mounts.

## Background, both pages (round 3)

Shapes are measured on the art (`components/fx/bgSpecs.ts`): the office scene (1102 x 815) on `/office`
and `backgrounds/office.webp` (1672 x 941, same cover fit) behind the Command Center.

| Layer | Effect | Notes |
|---|---|---|
| Ceiling rings | dashed arcs of light travelling round two or three rings, pulsing | office: drawn in the core canvas; Command Center: backdrop canvas |
| City lights | up to 70 points twinkling, clipped to the window areas | budget scaled by the governor |
| Neon strips | cyan, violet and copper pulses travelling along cabin roofs, cabin floors, balcony rails and the top corner arcs | precomputed paths, no per-frame allocation |
| Floor shimmer | a soft band sweeps the floor, then rests (11 s cycle) | |
| Dust | two layers (slow and far, quicker and near) over the whole picture | parallax by speed |
| Screen glow | a faint flicker on the screens no work animation covers (owner map, backdrop cabin monitors, meeting screen) | |
| Light sweep | one slow band of light crosses the scene about every 15 s (lights the plants, which stay still) | CSS transform |
| Command Center backdrop | the same layers on a fixed canvas behind the cards at opacity 0.35, speed 1.8x in the command state | two canvases on that page: the hero (masked) and the backdrop |

Performance: precomputed paths, rings and hex cells; the frame loop reads arrays. The governor
(`components/fx/quality.ts`) measures the real frame rate over about one-second windows (ignoring a hidden
tab) and, while it is under 50 fps, scales the swirl, lights and dust down (floor 25%). It only lowers.

## Speed layer, team life and meetings (round 4)

**Speed.** Nothing happening means calm: everything runs at 0.4x (`CALM` in `lib/stateMap.ts`). The core
state is "idle" (calm); "listening" now means the microphone really recording. One speed multiplier per
element is eased toward its target over about 0.8 s (`easeTo`) and applied to that element's own clock
(`dt x speed`), so phases never jump. The hologram's rates: idle 0.4, listening 2.2, speaking 2, working
2.6, thinking 3. The shared background: idle 0.4, plus 20% while any employee works, 1.5-2 while the chief is
busy (running job, command in flight, mic recording, reply speaking). A working employee never speeds up the
shared background beyond that mild 20%.

**Per employee.** Fast (1.0) only for someone with a running or planning job; everyone else is calm (0.4) and
resting. The speed is applied as the playback rate of that person's CSS animations (`useEasedSpeed`), so the
change is continuous. Waiting, completed and failed keep their glows at their own fixed speed.

| State | Look |
|---|---|
| Resting (idle, waiting, done, failed) | body leaning back a little with slow breathing, head tilt and an occasional slow look around (about every 12 s at calm), hands still, monitors dimmed to a slow screensaver glow; each person out of phase |
| Running job | typing bursts of 4-8 s (hands, code or content scrolling) alternating with thinking pauses of 2-4 s (hands stop, head tilts up, three glowing dots above the head); soft cyan cabin pulse and status-bar glow |
| Planning job | the same cycle, leaning to thinking |

**A real meeting** (`POST /api/meeting`, `POST /api/meeting/end`, `GET /api/meeting`, state in
`data/<env>/state/meeting.json`, events `meeting.started` / `meeting.ended`). Called from the Office button
("Call meeting" / "End meeting"), from words ("call a meeting", "team meeting", with an optional "about ..."), or
Telegram `/meeting`; it ends by the button, the API, after 10 minutes, or 2 minutes after the minutes. The
chief writes minutes from each attendee's real jobs into its own conversation thread (no workspace tag, so a
business member's context never carries them; personal items are marked "(personal)") and sends them to the
owner's channel. Running jobs are not paused.

| Step | Effect |
|---|---|
| Start | each attendee's figure fades out of its cabin (0.6 s), a glowing light trail travels to the meeting room (1.2 s), a seated figure fades in on a painted chair |
| Cabin | the empty chair (cut from the clean background) covers the painted person while away |
| While seated | the wall screen shows the topic, subtle nodding, speaking turns highlighted in order (2.2 s each), the rail shows "In meeting", a "Meeting in progress" chip on the plate |
| End | the reverse: rise, trail back, fade in at the desk |
| Animations off or reduced motion | figures stay at their desks; only the chip on the plate shows the meeting |

Assets (made by `mkassets.py`, `TEAM_LIFE=1`, from `office-scene.webp` and the clean background):
`meet-<key>.webp` (seated figures) and `empty-<key>.webp` (empty-chair patches) in `public/assets/studio/design/`.

## Not animated (on purpose)

Layout, positions, sizes, colours, fonts, navigation and the art itself. Cards never move (no parallax).
No progress is invented: bars show real values, and screens move only while a real job runs.

## Team life props (2026-11-29)

`components/fx/Props.tsx`, placed per person in `SPOTS` (scene pixels):

| Real state | What the person does |
|---|---|
| Free (idle, waiting, completed) | Drifts between scrolling a phone (feed scrolls, thumb swipes, a heart pops, phone light on the face, head down), sipping coffee (cup lifted to the lips, steam), music notes from the headphones (engineer, QA, producer; leaning back) and looking around. Calm speed. |
| Working / planning | Cycles typing (hands, scrolling code), thinking (thought cloud with a lit bulb behind the head, head up) and writing notes (notepad with a pen writing lines, head down). Fast speed, for that person only. |
| Error, in a meeting, animations off | No props. |
