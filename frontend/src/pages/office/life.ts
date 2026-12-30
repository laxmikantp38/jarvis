/** Where each office lives: its globe, plants, cups, neon and city lights, all in the design's pixels. */
import type { BgSpec } from "../../components/fx/bg";
import type { Rect, System } from "./seats";

export interface LifeSpec {
  /** The assistant's globe: where the cut-out (490 x 500) goes, and whether its platform shows. */
  globe: { left: number; top: number; scale: number; platform: boolean };
  /** The leafy part of each plant, and how long one sway takes. */
  plants: { r: Rect; s: number }[];
  /** The rim of each person's cup. */
  cups: Record<string, [number, number]>;
  /** Where the light of each person's screen falls on them. */
  screens: Record<string, [number, number]>;
  light: BgSpec;
}

const NEON = { windows: "190,245,255", mac: "255,205,150" };
const line = (system: System, speed: number, ...pts: number[]) => ({ pts, colour: NEON[system], speed, pulses: 2 });

export const LIFE: Record<System, LifeSpec> = {
  windows: {
    globe: { left: 1228, top: 86, scale: 0.65, platform: false },
    plants: [
      { r: [486, 332, 100, 118], s: 9.4 }, { r: [922, 326, 60, 80], s: 8.1 }, { r: [1156, 330, 66, 80], s: 7.6 }, { r: [134, 552, 60, 62], s: 6.8 },
      { r: [408, 806, 106, 88], s: 8.8 }, { r: [1036, 752, 62, 76], s: 7.2 }, { r: [1414, 332, 96, 82], s: 7.9 }, { r: [1462, 738, 54, 54], s: 6.4 },
      { r: [1890, 680, 70, 66], s: 7 }, { r: [1128, 488, 60, 54], s: 6.6 },
    ],
    cups: { assistant: [614, 588], manager: [592, 862], qa: [1151, 812] },
    screens: { owner: [915, 480], assistant: [432, 520], engineer: [1325, 480], growth: [1692, 480], manager: [755, 760], qa: [1308, 740], producer: [1752, 690] },
    light: {
      vw: 2048, vh: 1152, seed: 21, ceiling: [], glows: [[902, 716, 100, 98]], windows: [[14, 215, 80, 300], [175, 280, 130, 230], [1680, 260, 250, 190]],
      paths: [
        line("windows", 1, 300, 165, 440, 104, 560, 101, 1000, 131, 1185, 158), line("windows", -0.8, 1160, 205, 1500, 162, 2048, 92),
        line("windows", 0.9, 320, 965, 440, 976, 1075, 905, 1580, 842, 1990, 785), line("windows", 0.7, 1290, 1085, 1650, 1025, 1990, 965),
        line("windows", -0.9, 40, 870, 105, 930, 290, 925), line("windows", 1.1, 448, 118, 448, 480),
      ],
      floor: [0, 960, 2048, 118], dust: { far: 0, near: 0 },
    },
  },
  mac: {
    globe: { left: 1602, top: 546, scale: 0.77, platform: true },
    plants: [
      { r: [22, 350, 60, 76], s: 7.5 }, { r: [968, 205, 48, 60], s: 6.8 }, { r: [1460, 185, 62, 160], s: 9.2 }, { r: [1966, 390, 62, 90], s: 7.9 },
      { r: [22, 808, 48, 56], s: 7.1 }, { r: [478, 762, 46, 66], s: 8.2 }, { r: [538, 788, 52, 64], s: 6.6 }, { r: [1486, 808, 58, 56], s: 7.4 },
    ],
    cups: { owner: [457, 436], assistant: [938, 444], growth: [1628, 414], manager: [473, 840], qa: [994, 836] },
    screens: { owner: [190, 395], assistant: [650, 388], engineer: [1175, 394], growth: [1870, 394], manager: [385, 780], qa: [905, 780], producer: [1278, 780] },
    light: {
      vw: 2048, vh: 1152, seed: 33, ceiling: [], glows: [], windows: [[22, 270, 140, 110], [380, 280, 126, 100], [530, 270, 120, 100], [1036, 190, 120, 110], [1546, 290, 90, 80], [1080, 670, 90, 60], [1360, 640, 150, 70]],
      paths: [
        line("mac", 0.9, 1130, 172, 1300, 146), line("mac", 1, 898, 142, 898, 440), line("mac", -0.9, 1540, 152, 1720, 176, 1900, 150),
        line("mac", 1, 20, 562, 124, 580, 262, 546), line("mac", -1, 540, 560, 760, 602, 1024, 556), line("mac", 0.9, 1044, 556, 1206, 588, 1420, 548), line("mac", 0.8, 124, 580, 124, 800),
      ],
      floor: [0, 936, 2048, 98], dust: { far: 0, near: 0 },
    },
  },
};
