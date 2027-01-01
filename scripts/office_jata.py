"""Where the commander's hair on the Windows office's wall may move, and the circuits that grow out of it.

Makes `jata.webp` for components/fx/Jata.tsx, over the part REGION of the room. Red: how much a pixel is hair.
Green: when the light passes on that circuit. Blue: the circuit lines and their nodes. Run from `scripts/`.
"""

# ruff: noqa: E501 - a drawing: every number is a place on the picture

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

OUT = Path(__file__).parents[1] / "frontend/public/assets/studio/offices/windows/jata.webp"
K = 2048 / 1672  # points below are in the pixels of the owner's design
REGION = (734, 88, 666, 444)  # x, y, w, h in the room; the same numbers are in Jata.tsx
FINE = 2  # the map is this much finer than the room

LEFT = [(850, 135), (870, 140), (862, 165), (850, 185), (845, 215), (836, 240), (836, 290), (830, 312), (812, 325), (760, 343), (725, 352), (640, 374), (598, 400), (598, 270), (625, 240), (690, 245), (755, 240), (766, 180), (800, 178), (830, 165)]
RIGHT = [(905, 140), (940, 138), (970, 138), (1010, 152), (1060, 188), (1135, 222), (1144, 352), (1100, 345), (1050, 337), (1000, 322), (960, 308), (950, 285), (958, 240), (955, 215), (945, 200), (940, 170)]
STILL = [[(660, 136), (762, 136), (762, 240), (735, 252), (690, 252), (660, 240)], [(698, 140), (725, 140), (725, 410), (698, 410)]]  # the trident
ROUND = [((1010, 300), (32, 46)), ((845, 262), (9, 20)), ((947, 262), (9, 20)), ((812, 137), (36, 36))]  # snake, earrings, moon
KNOT = ((891, 113), (46, 44))
CIRCUITS = [
    [(845, 160), (818, 186), (796, 198), (778, 198), (766, 186)],
    [(842, 215), (805, 250), (778, 262), (762, 278), (745, 278), (737, 268)],
    [(840, 240), (800, 275), (770, 292), (730, 300), (690, 300), (660, 282), (640, 264), (622, 264), (612, 254)],
    [(835, 270), (795, 300), (740, 315), (690, 315), (655, 325), (632, 350), (618, 350), (609, 341)],
    [(690, 315), (672, 299), (640, 299), (628, 311)],
    [(825, 290), (790, 325), (765, 336), (745, 336), (735, 326)],
    [(945, 155), (965, 172), (985, 180), (1000, 168), (1000, 150), (1012, 138)],
    [(948, 180), (975, 200), (1010, 200), (1040, 210), (1058, 210), (1070, 198), (1086, 198)],
    [(950, 205), (985, 222), (1045, 222), (1056, 230), (1078, 230)],
    [(955, 235), (1000, 250), (1050, 262), (1090, 256), (1110, 268), (1122, 290), (1122, 312), (1132, 322)],
    [(960, 250), (1010, 258), (1050, 285), (1080, 310), (1080, 332), (1092, 344)],
    [(956, 262), (974, 284), (974, 300), (966, 308)],
    [(880, 148), (868, 136), (868, 116), (859, 107)], [(904, 148), (916, 136), (916, 116), (925, 107)], [(892, 148), (892, 98)],
]


def place(points: list[tuple[int, int]]) -> np.ndarray:
    return ((np.array(points, float) * K - REGION[:2]) * FINE).round().astype(np.int32)


def blob(img: np.ndarray, middle: tuple[int, int], size: tuple[int, int], value: int) -> None:
    cv2.ellipse(img, tuple(int(v) for v in place([middle])[0]), tuple(round(v * K * FINE) for v in size), 0, 0, 360, value, -1)


def main() -> None:
    w, h = REGION[2] * FINE, REGION[3] * FINE
    hair, still, lines, turn = (np.zeros((h, w), np.uint8) for _ in range(4))
    for side in (LEFT, RIGHT):
        cv2.fillPoly(hair, [place(side)], 255)
    blob(hair, *KNOT, 255)
    for part in STILL:
        cv2.fillPoly(still, [place(part)], 255)
    for middle, size in ROUND:
        blob(still, middle, size, 255)
    hair = cv2.GaussianBlur(hair, (0, 0), 24)
    still = cv2.GaussianBlur(cv2.dilate(still, np.ones((13, 13), np.uint8)), (0, 0), 9)
    hair = (hair.astype(float) * (1 - still / 255)).astype(np.uint8)
    edge = np.ones((h, w), np.uint8) * 255  # nothing is cut off at the sides of the region
    edge[:, :3] = edge[:, -3:] = edge[:3] = edge[-3:] = 0
    hair = np.minimum(hair, cv2.GaussianBlur(cv2.erode(edge, np.ones((25, 25), np.uint8)), (0, 0), 9))
    for i, path in enumerate(CIRCUITS):
        points = place(path)
        cv2.polylines(turn, [points], False, 20 + (i * 53) % 230, 26)
        cv2.polylines(lines, [points], False, 200, 3, cv2.LINE_AA)
        for x, y in points[2:-1:2]:
            cv2.circle(lines, (int(x), int(y)), 5, 230, -1, cv2.LINE_AA)
        x, y = (int(v) for v in points[-1])
        cv2.circle(lines, (x, y), 10, 0, -1)
        cv2.circle(lines, (x, y), 10, 255, 3, cv2.LINE_AA)
        cv2.circle(lines, (x, y), 4, 255, -1, cv2.LINE_AA)
    lines = (lines.astype(float) * (1 - still / 255)).astype(np.uint8)
    cv2.imwrite(str(OUT), cv2.merge([lines, turn, hair]), [cv2.IMWRITE_WEBP_QUALITY, 101])  # above 100: lossless


if __name__ == "__main__":
    main()
