/**
 * The two offices, each from the owner's own design: "windows" is one shared room, "mac" a wall of glass
 * cabins. Every number is in the design's pixels (2048 x 1152). scripts/office_designs.py makes the pictures
 * and the people (seats.json); the names, titles, states and the company's name are written live over them.
 */
import people from "./seats.json";

export type System = "windows" | "mac";
export type Rect = [number, number, number, number];

/** One cut-out person: where the body and head go, what each turns about, and the eyes. */
export interface FigureSpec {
  body: Rect;
  head: Rect;
  neck: [number, number];
  seat: [number, number];
  eyes: [number, number][];
  lid: [number, number];
  skin: [number, number, number];
  /** In one piece: the head does not turn by itself. */
  calm?: boolean;
  /** Seen down to here at the meeting table, when a laptop hides the rest. */
  chest?: number;
}
export const PEOPLE = people as unknown as Record<System, Record<string, FigureSpec>>;
export const OWNER = "owner";

export interface OfficeSpec {
  /** The part of the design the office shows is from `from` to `bottom`; the page's own header (this tall) and footer frame it. */
  from: number;
  bottom: number;
  /** Where the picture ends: a window with room to spare shows on to here. */
  end: number;
  header: number;
  /** The least of the width that must stay in view, so nobody is cut off in a narrow window. */
  seen: number;
  accent: string;
  plate: Record<string, Rect>;
  cabin: Record<string, Rect>;
  /** The board on the wall that carries the company's name. */
  sign: Rect;
}

const WINDOWS: OfficeSpec = {
  from: 88, bottom: 1004, end: 1076, header: 84, seen: 2036, accent: "#22c8ff",
  plate: {
    engineer: [264, 750, 138, 44], qa: [478, 750, 128, 44], producer: [670, 750, 122, 44], manager: [1514, 750, 142, 44], growth: [1731, 750, 144, 44],
    assistant: [816, 930, 188, 58], owner: [1330, 930, 188, 58],
  },
  cabin: {
    engineer: [208, 506, 242, 240], qa: [454, 500, 212, 246], producer: [672, 512, 138, 234], manager: [1448, 510, 226, 236], growth: [1676, 510, 226, 236],
    assistant: [775, 552, 316, 366], owner: [1112, 534, 412, 382],
  },
  sign: [66, 146, 254, 64],
};

const MAC: OfficeSpec = {
  from: 132, bottom: 942, end: 942, header: 132, seen: 2036, accent: "#ff7a2f",
  plate: {
    owner: [28, 458, 271, 64], assistant: [536, 458, 280, 64], engineer: [1038, 458, 254, 64], growth: [1542, 458, 266, 64],
    manager: [28, 862, 275, 64], qa: [544, 862, 254, 64], producer: [1049, 862, 304, 64],
  },
  cabin: {
    owner: [19, 141, 495, 389], assistant: [527, 141, 491, 389], engineer: [1030, 141, 492, 389], growth: [1535, 141, 494, 389],
    manager: [19, 543, 505, 391], qa: [537, 543, 492, 391], producer: [1042, 543, 501, 391],
  },
  sign: [386, 146, 122, 148],
};

export const OFFICES: Record<System, OfficeSpec> = { windows: WINDOWS, mac: MAC };

export const systemOf = (raw?: string): System => (raw === "mac" ? "mac" : "windows");
export const at = ([x, y, w, h]: Rect | number[]) => ({ left: x, top: y, width: w, height: h });

/** The same box, `by` larger on every side. */
export const around = ([x, y, w, h]: Rect | number[], by: number): Rect => [x - by, y - by, w + 2 * by, h + 2 * by];

export const DESIGN_W = 2048;

/** How the design fits the room between the header and the footer: the scale, and the slice of its width that shows. */
export function fit(office: OfficeSpec, width: number, height: number): { scale: number; shown: number } {
  const scale = Math.min(height / (office.bottom - office.from), width / office.seen);
  return { scale, shown: width / scale };
}
