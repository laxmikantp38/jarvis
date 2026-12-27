/**
 * Where things sit on the office picture, in scene pixels: the art is 1672 x 941 and every rectangle below
 * was measured on it. scripts/office_scene.py makes the picture (the rooms, without the people) and the people
 * cut out of it, with their places in figures.json; the app seats them and lays live plates, hit areas and
 * light over it.
 */
import figures from "./figures.json";

export const W = 1672;
export const H = 941;

/** The office picture (office-scene-v2.webp, with the meeting room, is what the script starts from). */
export const SCENE_ART = "/assets/studio/design/office-scene-v3.webp?v=2";

export const pct = (n: number, of: number) => `${(n / of) * 100}%`;
export const box = (x: number, y: number, w: number, h: number) => ({ left: pct(x, W), top: pct(y, H), width: pct(w, W), height: pct(h, H) });

type Rect = [number, number, number, number];

/** One cut-out person: where each part goes, what it turns about, the eyes, and the hands that type. */
export interface FigureSpec {
  body: Rect;
  head: Rect;
  neck: [number, number];
  seat: [number, number];
  eyes: [number, number][];
  skin: [number, number, number];
  hands?: Rect;
  /** What stands in front of them (a desk), when it is not part of the picture. */
  front?: Rect;
}
export const FIGURES = figures as unknown as Record<string, FigureSpec>;

/** Each member's live plate (name, title, state, task), placed where it covers no face. */
export const PLATE: Record<string, Rect> = {
  assistant: [1346, 42, 196, 54],
  engineer: [352, 304, 245, 56],
  qa: [1080, 304, 245, 56],
  manager: [334, 806, 250, 56],
  producer: [1088, 806, 250, 56],
  growth: [1112, 64, 218, 54],
};

/** The clickable area of each cabin; the growth officer and the assistant have the two upstairs on the right. */
export const CABIN: Record<string, Rect> = {
  assistant: [1346, 40, 222, 230],
  engineer: [40, 300, 590, 255],
  qa: [1055, 300, 590, 255],
  manager: [58, 572, 570, 310],
  producer: [1055, 572, 590, 310],
  growth: [1098, 60, 242, 222],
};

/** The person in each seat (the body, head to chair): beams and meeting trails start here. */
export const PERSON: Record<string, Rect> = {
  assistant: [1350, 114, 150, 155],
  engineer: [205, 318, 215, 212],
  qa: [1305, 322, 160, 213],
  manager: [218, 582, 175, 278],
  producer: [1368, 595, 160, 265],
  growth: [1160, 124, 100, 130],
};

/** The owner at his desk, in a cabin of his own. */
export const OWNER_SEAT: Rect = [375, 112, 140, 140];

/** The owner's cabin and the lounge, where the team meets: the highlight their buttons give. */
export const ROOM: Record<"owner" | "meeting", Rect> = {
  owner: [85, 18, 545, 268],
  meeting: [575, 690, 545, 222],
};

/** The owner's name sign (the picture has none painted). */
export const OWNER_SIGN: Rect = [205, 46, 160, 28];

/** The camera's screen, hanging at the top centre before the city windows. */
export const CAMERA: Rect = [706, 82, 268, 178];

/** Where each of the team appears round the lounge table for a meeting (scene pixels). */
export const MEETING_SEAT: Record<string, Rect> = {
  engineer: [636, 752, 62, 62],
  manager: [702, 726, 62, 62],
  assistant: [768, 708, 62, 62],
  growth: [860, 708, 62, 62],
  qa: [926, 726, 62, 62],
  producer: [992, 752, 62, 62],
};

/** What the meeting is about, in light over the table, and the "Meeting in progress" chip above it. */
export const MEETING_SCREEN: Rect = [735, 664, 220, 34];
export const ROOM_CHIP: Rect = [760, 638, 170, 22];

/** The lounge: the armchairs' floor ring, the left armchair's seat and the coffee table's cup spot. */
export const LOUNGE = {
  ring: [575, 848, 545, 66] as Rect,
  chair: [712, 790] as [number, number],
  cup: [812, 818] as [number, number],
};
