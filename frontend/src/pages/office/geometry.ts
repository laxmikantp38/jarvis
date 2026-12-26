/**
 * Where things sit on the office picture, in scene pixels: the art is 1672 x 941 and every rectangle below
 * was measured on it. The team is painted into the picture, seated at their desks; the app only lays live
 * plates, hit areas and light over it.
 */
export const W = 1672;
export const H = 941;

/** The office picture (the older 1102 x 815 office-scene.webp stays on disk for rollback). */
export const SCENE_ART = "/assets/studio/design/office-scene-v2.webp";

export const pct = (n: number, of: number) => `${(n / of) * 100}%`;
export const box = (x: number, y: number, w: number, h: number) => ({ left: pct(x, W), top: pct(y, H), width: pct(w, W), height: pct(h, H) });

type Rect = [number, number, number, number];

/** Each member's live plate (name, title, state, task), placed where it covers no face. */
export const PLATE: Record<string, Rect> = {
  assistant: [140, 50, 232, 56],
  engineer: [352, 304, 245, 56],
  qa: [1080, 304, 245, 56],
  manager: [334, 806, 250, 56],
  producer: [1088, 806, 250, 56],
  growth: [722, 206, 236, 56],
};

/** The clickable area of each cabin; the assistant sits in the owner's cabin, left of him, so hers is her own seat. */
export const CABIN: Record<string, Rect> = {
  assistant: [166, 108, 152, 162],
  engineer: [40, 300, 590, 255],
  qa: [1055, 300, 590, 255],
  manager: [58, 572, 570, 310],
  producer: [1055, 572, 590, 310],
  growth: [715, 84, 250, 178],
};

/** The painted person in each seat (the body, head to chair): beams and meeting trails start here. */
export const PERSON: Record<string, Rect> = {
  assistant: [175, 112, 130, 155],
  engineer: [205, 318, 215, 212],
  qa: [1305, 322, 160, 213],
  manager: [218, 582, 175, 278],
  producer: [1368, 595, 160, 265],
  growth: [790, 96, 120, 106],
};

/** The owner at his desk, right of the assistant. */
export const OWNER_SEAT: Rect = [375, 112, 140, 140];

/** The two rooms, for the highlight the Owner's Cabin and Meeting Room buttons give. */
export const ROOM: Record<"owner" | "meeting", Rect> = {
  owner: [85, 18, 545, 268],
  meeting: [1090, 30, 475, 258],
};

/** The rooms' name signs (the picture has none painted). */
export const ROOM_SIGN: Record<"owner" | "meeting", Rect> = {
  owner: [418, 40, 170, 30],
  meeting: [1112, 46, 170, 30],
};

/** The meeting-room chairs, one seated figure each (scene pixels). */
export const MEETING_SEAT: Record<string, Rect> = {
  engineer: [1166, 160, 48, 54],
  qa: [1241, 156, 48, 54],
  manager: [1298, 152, 48, 54],
  producer: [1374, 158, 46, 52],
  assistant: [1456, 160, 46, 52],
  growth: [1506, 158, 44, 50],
};

/** The meeting room's wall screen. */
export const MEETING_SCREEN: Rect = [1345, 95, 136, 82];

/** The meeting room's "Meeting in progress" chip, beside its sign. */
export const ROOM_CHIP: Rect = [1112, 82, 170, 22];

/** The lounge: the armchairs' floor ring, the left armchair's seat and the coffee table's cup spot. */
export const LOUNGE = {
  ring: [575, 848, 545, 66] as Rect,
  chair: [712, 790] as [number, number],
  cup: [812, 818] as [number, number],
};
