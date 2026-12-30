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
    globe: { left: 1093, top: 232, scale: 0.5, platform: false }, // the face on the wall is painted; only its place counts
    plants: [
      { r: [0, 380, 112, 170], s: 9.4 }, { r: [0, 655, 92, 165], s: 7.4 }, { r: [494, 425, 68, 120], s: 8.1 }, { r: [562, 138, 256, 160], s: 10.2 },
      { r: [1596, 122, 250, 175], s: 9.8 }, { r: [828, 500, 78, 66], s: 6.8 }, { r: [910, 538, 48, 36], s: 6.2 }, { r: [1902, 592, 146, 162], s: 8.6 },
      { r: [858, 652, 92, 66], s: 7.2 }, { r: [1394, 546, 40, 30], s: 6.4 },
    ],
    cups: {},
    screens: { producer: [196, 650], engineer: [345, 645], growth: [505, 635], qa: [660, 630], manager: [798, 622], assistant: [1236, 800], owner: [1560, 800] },
    light: {
      vw: 2048, vh: 1152, seed: 21, ceiling: [], glows: [[748, 818, 104, 104]], windows: [[4, 220, 104, 170], [320, 330, 170, 110], [410, 250, 80, 140]],
      paths: [
        line("windows", 1, 115, 908, 480, 866, 862, 822), line("windows", -0.8, 80, 712, 480, 690, 948, 668), line("windows", 0.9, 590, 995, 1250, 998, 1920, 998),
        line("windows", -1, 1003, 1150, 940, 1008, 700, 1006), line("windows", 1, 1592, 1150, 1650, 1008, 1920, 1006), line("windows", 0.7, 1850, 150, 1852, 520), line("windows", -0.8, 1866, 770, 1952, 804),
      ],
      floor: [0, 910, 560, 230], dust: { far: 0, near: 0 },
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
