import type { BgSpec } from "./bg";

/** The Virtual Office scene (1672 x 941): shapes measured on office-scene-v2.webp, the same in v3. */
export const OFFICE_BG: BgSpec = {
  vw: 1672,
  vh: 941,
  seed: 21,
  ceiling: [
    { cx: 850, cy: 30, rx: 320, ry: 46, seconds: 18, colour: "#59d3ff", w: 3, dash: [10, 18, 6, 26, 10, 30] },
    { cx: 850, cy: 40, rx: 220, ry: 32, seconds: -14, colour: "#b79bff", w: 2.6, dash: [8, 30, 4, 28, 8, 22] },
  ],
  windows: [[668, 90, 360, 190]],
  paths: [
    // The upper floor's edge (copper), under the owner's cabin and the meeting room.
    { pts: [0, 258, 200, 268, 420, 282, 640, 292], colour: "255,190,120", speed: 1, pulses: 2 },
    { pts: [1035, 292, 1250, 282, 1460, 268, 1672, 258], colour: "255,190,120", speed: -1, pulses: 2 },
    // Cabin roofs (cyan).
    { pts: [50, 305, 200, 296, 400, 298, 600, 306], colour: "120,225,255", speed: 1.2, pulses: 2 },
    { pts: [1630, 305, 1480, 296, 1280, 298, 1070, 306], colour: "120,225,255", speed: -1.2, pulses: 2 },
    { pts: [60, 578, 200, 570, 420, 570, 615, 580], colour: "120,225,255", speed: 1.1, pulses: 2 },
    { pts: [1640, 578, 1500, 570, 1250, 570, 1060, 580], colour: "120,225,255", speed: -1.1, pulses: 2 },
    // Cabin floors (violet).
    { pts: [70, 878, 250, 885, 450, 880, 620, 868], colour: "190,140,255", speed: 0.9, pulses: 2 },
    { pts: [1645, 878, 1450, 885, 1250, 880, 1060, 868], colour: "190,140,255", speed: -0.9, pulses: 2 },
  ],
  floor: [0, 860, 1672, 81],
  glows: [[250, 80, 170, 85]],
  dust: { far: 60, near: 0 }, // no near ones: they drifted over people's faces
};

/** The Command Center's backdrop picture (1672 x 941): shapes measured on backgrounds/office.webp. */
export const BACKDROP_BG: BgSpec = {
  vw: 1672,
  vh: 941,
  seed: 33,
  ceiling: [
    { cx: 840, cy: 70, rx: 440, ry: 88, seconds: 26, colour: "#59d3ff", w: 3.4, dash: [10, 18, 6, 26, 10, 30] },
    { cx: 838, cy: 78, rx: 352, ry: 70, seconds: -20, colour: "#b79bff", w: 3, dash: [8, 30, 4, 28, 8, 22] },
    { cx: 835, cy: 128, rx: 112, ry: 26, seconds: 8, colour: "#ffffff", w: 3, dash: [9, 91] },
  ],
  windows: [[600, 240, 490, 100], [600, 405, 490, 140]],
  paths: [
    { pts: [0, 262, 200, 296, 420, 330, 600, 352], colour: "255,190,120", speed: 1, pulses: 2 },
    { pts: [1672, 262, 1470, 296, 1250, 330, 1090, 352], colour: "255,190,120", speed: -1, pulses: 2 },
    { pts: [60, 400, 150, 376, 300, 372, 440, 380, 500, 400], colour: "120,225,255", speed: 1.2, pulses: 2 },
    { pts: [1612, 400, 1522, 376, 1372, 372, 1232, 380, 1172, 400], colour: "120,225,255", speed: -1.2, pulses: 2 },
    { pts: [150, 200, 230, 152, 420, 150, 555, 205], colour: "120,225,255", speed: 1, pulses: 2 },
    { pts: [1522, 200, 1442, 152, 1252, 150, 1117, 205], colour: "120,225,255", speed: -1, pulses: 2 },
    { pts: [75, 640, 250, 645, 500, 615], colour: "190,140,255", speed: 0.9, pulses: 2 },
    { pts: [1597, 640, 1422, 645, 1172, 615], colour: "190,140,255", speed: -0.9, pulses: 2 },
    { pts: [170, 0, 260, 50, 350, 100], colour: "190,140,255", speed: 1, pulses: 1 },
    { pts: [1502, 0, 1412, 50, 1322, 100], colour: "190,140,255", speed: -1, pulses: 1 },
  ],
  floor: [0, 640, 1672, 300],
  glows: [[175, 465, 125, 50], [318, 447, 127, 53], [1232, 448, 58, 57], [1370, 468, 123, 52], [1305, 228, 125, 62], [305, 232, 125, 58]],
  dust: { far: 70, near: 20 },
};
