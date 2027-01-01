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

const NEON = { windows: "255,214,150", mac: "255,205,150" };
const line = (system: System, speed: number, ...pts: number[]) => ({ pts, colour: NEON[system], speed, pulses: 2 });

export const LIFE: Record<System, LifeSpec> = {
  windows: {
    globe: { left: 975, top: 160, scale: 0.5, platform: false }, // the commander on the wall is painted; only the face's place counts
    plants: [
      { r: [428, 488, 112, 100], s: 8.1 }, { r: [0, 516, 112, 190], s: 9.4 }, { r: [130, 642, 72, 70], s: 6.8 }, { r: [1354, 522, 92, 74], s: 7.2 }, { r: [1840, 528, 94, 76], s: 7.6 },
      { r: [1974, 584, 74, 108], s: 8.9 }, { r: [500, 836, 118, 80], s: 6.4 }, { r: [1812, 822, 206, 110], s: 10.2 }, { r: [0, 304, 46, 100], s: 9.8 },
    ],
    cups: {},
    screens: { engineer: [335, 660], qa: [565, 660], producer: [752, 660], manager: [1565, 662], growth: [1785, 662], assistant: [1040, 780], owner: [1250, 780] },
    light: {
      vw: 2048, vh: 1152, seed: 21, ceiling: [], glows: [[607, 864, 98, 98]], windows: [[334, 220, 62, 330], [1936, 520, 50, 110], [2016, 290, 32, 270]],
      paths: [
        line("windows", 1, 44, 772, 250, 816, 810, 818), line("windows", -0.9, 1520, 818, 1860, 812, 2036, 768), line("windows", 0.8, 14, 1000, 330, 1032, 1024, 1040, 1720, 1032, 2034, 1000),
        line("windows", 0.9, 205, 88, 356, 172), line("windows", -0.9, 1802, 88, 1642, 178), line("windows", 0.7, 330, 88, 480, 180), line("windows", -0.7, 1950, 88, 1764, 190),
      ],
      floor: [700, 985, 700, 56], dust: { far: 0, near: 0 },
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
