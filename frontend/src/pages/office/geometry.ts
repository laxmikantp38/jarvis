/** Where things sit on the office picture, in scene pixels (the art is 1102 x 815 design pixels). */
export const W = 1102;
export const H = 815;

export const pct = (n: number, of: number) => `${(n / of) * 100}%`;
export const box = (x: number, y: number, w: number, h: number) => ({ left: pct(x, W), top: pct(y, H), width: pct(w, W), height: pct(h, H) });

/** Where each employee's status bar sits on the picture (scene pixels) and how it is tilted by the perspective. */
export const BAR: Record<string, { x: number; y: number; w: number; h: number; deg: number }> = {
  engineer: { x: 89, y: 397, w: 309, h: 43, deg: 0 },
  qa: { x: 736, y: 397, w: 306, h: 43, deg: 0 },
  manager: { x: 103, y: 637, w: 301, h: 49, deg: -3.4 },
  producer: { x: 736, y: 618, w: 293, h: 55, deg: 3.7 },
};

/** The assistant's desk: no cabin is painted for her, so a glass desk card sits in the lounge below the core. */
export const DESK: Record<string, [number, number, number, number]> = {
  assistant: [465, 604, 200, 78],
};

/** The clickable area of each cabin (and of the assistant's desk). */
export const CABIN: Record<string, [number, number, number, number]> = {
  ...DESK,
  engineer: [50, 230, 380, 215],
  qa: [715, 230, 380, 215],
  manager: [20, 450, 410, 245],
  producer: [705, 450, 395, 245],
};

/** The two rooms, for the highlight the Owner's Cabin and Meeting Room buttons give. */
export const ROOM: Record<string, [number, number, number, number]> = {
  owner: [92, 36, 318, 184],
  meeting: [728, 36, 350, 184],
};


/** Where each person's empty-cabin patch lies (scene pixels): it covers the painted person. */
export const COVER: Record<string, [number, number, number, number]> = {
  engineer: [150, 298, 102, 98],
  qa: [884, 296, 92, 100],
  manager: [184, 514, 98, 112],
  producer: [916, 520, 92, 106],
};

/** The painted chairs round the meeting-room table, one seated figure each (scene pixels). */
export const MEETING_SEAT: Record<string, [number, number, number, number]> = {
  engineer: [784, 162, 26, 30],
  qa: [827, 162, 26, 30],
  manager: [871, 160, 26, 30],
  producer: [920, 158, 26, 30],
};

/** The meeting-room plate's "Meeting in progress" chip. */
export const ROOM_CHIP: [number, number, number, number] = [846, 104, 128, 15];
