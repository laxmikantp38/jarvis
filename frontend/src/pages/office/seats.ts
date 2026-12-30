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
/** The two at the Windows front desk (scripts/office_front.py): facing the room, him talking to her, her talking. */
export type Pose = "front" | "listen" | "answer";
interface Sitting { seat: [number, number]; body: Rect }
/** `eyes`: each one's middle and width. */
export interface PoseSpec { desk: Rect; eyes: [number, number, number][]; slant: number; assistant: Sitting; owner: Sitting }
export const POSES = people.poses as unknown as Record<Pose, PoseSpec>;

export const OWNER = "owner";

export interface OfficeSpec {
  /** The part of the design the office shows is from `from` to `bottom`; the page's own header (this tall) and footer frame it. */
  from: number;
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
  from: 122, bottom: 1096, header: 84, seen: 2036, accent: "#22d3ee",
  plate: {
    producer: [68, 422, 132, 42], engineer: [233, 422, 132, 42], growth: [402, 422, 132, 42], qa: [543, 422, 128, 42], manager: [677, 422, 130, 42],
    assistant: [956, 876, 222, 68], owner: [1568, 876, 234, 68],
  },
  cabin: {
    producer: [47, 455, 140, 245], engineer: [232, 453, 140, 235], growth: [392, 465, 140, 215], qa: [545, 462, 130, 215], manager: [692, 458, 135, 205],
    assistant: [1015, 475, 290, 385], owner: [1330, 462, 470, 405],
  },
  sign: [1030, 160, 370, 92],
};

const MAC: OfficeSpec = {
  from: 132, bottom: 942, header: 132, seen: 2036, accent: "#ff7a2f",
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
  const scale = Math.min(height / (office.bottom - office.from), width / office.seen);
  return { scale, shown: width / scale };
}
