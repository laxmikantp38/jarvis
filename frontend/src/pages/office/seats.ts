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
}
export const PEOPLE = people as unknown as Record<System, Record<string, FigureSpec>>;

export const OWNER = "owner";

export interface OfficeSpec {
  /** The part of the design the office shows is from `header` to `bottom`; the page's own header and footer frame it. */
  bottom: number;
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
  bottom: 974, header: 84, seen: 1900, accent: "#22d3ee",
  plate: {
    owner: [773, 576, 282, 66], assistant: [228, 649, 232, 65], engineer: [1247, 544, 237, 66], growth: [1687, 534, 212, 61],
    manager: [634, 899, 239, 67], qa: [1194, 845, 233, 66], producer: [1664, 791, 249, 67],
  },
  cabin: {
    owner: [700, 310, 370, 335], assistant: [70, 385, 545, 332], engineer: [1160, 345, 325, 267], growth: [1540, 365, 365, 232],
    manager: [520, 620, 540, 348], qa: [1085, 615, 400, 298], producer: [1560, 600, 410, 262],
  },
  sign: [570, 200, 320, 122],
};

const MAC: OfficeSpec = {
  bottom: 942, header: 132, seen: 2036, accent: "#ff7a2f",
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

export const DESIGN_W = 2048;

/** How the design fits the room between the header and the footer: the scale, and the slice of its width that shows. */
export function fit(office: OfficeSpec, width: number, height: number): { scale: number; shown: number } {
  const scale = Math.min(height / (office.bottom - office.header), width / office.seen);
  return { scale, shown: width / scale };
}
