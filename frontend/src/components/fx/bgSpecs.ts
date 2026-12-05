import type { BgSpec } from "./bg";

/** The Virtual Office scene (1102 x 815 design pixels): shapes measured on office-scene.webp. */
export const OFFICE_BG: BgSpec = {
  vw: 1102,
  vh: 815,
  seed: 21,
  ceiling: [
    { cx: 580, cy: 42, rx: 235, ry: 32, seconds: 18, colour: "#59d3ff", w: 2.4, dash: [10, 18, 6, 26, 10, 30] },
    { cx: 582, cy: 52, rx: 150, ry: 20, seconds: -14, colour: "#b79bff", w: 2, dash: [8, 30, 4, 28, 8, 22] },
  ],
  windows: [[470, 90, 185, 98]],
  paths: [
    // Balcony rails (copper), left and right.
    { pts: [0, 146, 150, 160, 300, 176, 420, 186], colour: "255,190,120", speed: 1, pulses: 2 },
    { pts: [690, 186, 800, 176, 950, 160, 1102, 148], colour: "255,190,120", speed: -1, pulses: 2 },
    // Cabin roofs (cyan).
    { pts: [70, 230, 150, 222, 230, 222, 300, 232, 350, 238], colour: "120,225,255", speed: 1.2, pulses: 2 },
    { pts: [1032, 230, 952, 222, 872, 222, 802, 232, 752, 238], colour: "120,225,255", speed: -1.2, pulses: 2 },
    { pts: [75, 458, 150, 455, 260, 455, 369, 458], colour: "120,225,255", speed: 1.1, pulses: 2 },
    { pts: [1027, 458, 952, 455, 842, 455, 733, 458], colour: "120,225,255", speed: -1.1, pulses: 2 },
    // Cabin floors (violet).
    { pts: [80, 688, 200, 692, 330, 692, 400, 684], colour: "190,140,255", speed: 0.9, pulses: 2 },
    { pts: [1022, 688, 902, 692, 772, 692, 702, 684], colour: "190,140,255", speed: -0.9, pulses: 2 },
  ],
  floor: [0, 560, 1102, 140],
  glows: [[190, 116, 104, 44]],
  dust: { far: 46, near: 14 },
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
