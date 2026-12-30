"""Her face while they talk, from the owner's six pictures of her: head and shoulders only.

    python scripts/office_closeup.py

Reads scripts/art/closeup-<n>.webp (already cut to the face) and writes, for each, the picture and the same
picture with the eyes closed: the skin of her own upper lid drawn down over the eye, so a blink is hers.
"""

# ruff: noqa: E501, PLR2004 - a drawing: every number is a place on the picture

from __future__ import annotations

import cv2
import numpy as np
import office_designs as base
from PIL import Image

# Each eye: its two corners, and how far the lashes' upper edge and the lower lid are from the line between them.
EYES = {
    1: [((240, 254), (293, 239), 17, 8), ((337, 218), (373, 195), 19, 7)],
    2: [((250, 262), (307, 241), 17, 9), ((344, 221), (373, 200), 21, 6)],
    3: [((202, 243), (260, 234), 17, 8), ((304, 222), (340, 207), 20, 5)],
    4: [((191, 212), (226, 228), 14, 6), ((268, 235), (317, 236), 15, 5)],
    5: [((208, 249), (267, 225), 20, 7), ((309, 203), (342, 180), 20, 6)],
    6: [((198, 214), (250, 199), 17, 6), ((286, 185), (323, 163), 14, 5)],
}
# Screens behind her (x0, y0, x1, y1): out of focus, as nothing on them is true.
SCREENS = {5: (225, 0, 560, 118), 6: (322, 0, 560, 292)}
LASH = 7


def shut(img: np.ndarray, eyes: list) -> np.ndarray:
    out = img.astype(np.float32)
    h, w = img.shape[:2]
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    for (ax, ay), (bx, by), up, down in eyes:
        long = float(np.hypot(bx - ax, by - ay))
        ux, uy = (bx - ax) / long, (by - ay) / long
        along = (x - ax) * ux + (y - ay) * uy
        off = (y - ay) * ux - (x - ax) * uy  # below the line is more
        arch = np.clip(1 - (2 * along / long - 1) ** 2, 0, 1) ** 0.7
        top, lash, low = -up * arch - 9, -up * arch + LASH * arch, down * arch
        share = np.clip((off - top) / np.maximum(low - top, 1), 0, 1)
        source = top + share * (lash - top)
        inside = (arch > 0) & (off > top) & (off < low)
        moved = cv2.remap(img, np.where(inside, ax + along * ux - source * uy, x).astype(np.float32), np.where(inside, ay + along * uy + source * ux, y).astype(np.float32), cv2.INTER_CUBIC)
        a = cv2.GaussianBlur(inside.astype(np.float32), (0, 0), 0.9)[..., None]
        out = moved * a + out * (1 - a)
    return np.clip(out, 0, 255).astype(np.uint8)


def main() -> None:
    folder = base.OUT / "windows"
    for n, eyes in EYES.items():
        img = base.read(base.HERE / f"art/closeup-{n}.webp")
        if n in SCREENS:
            x0, y0, x1, y1 = SCREENS[n]
            box = np.zeros(img.shape[:2], np.uint8)
            box[y0:y1, x0:x1] = 255
            blue = cv2.dilate(((img[..., 0].astype(int) - img[..., 2] > 12) | (img.min(axis=2) > 170)).astype(np.uint8) * 255, np.ones((9, 9), np.uint8))
            img = base.over(img, cv2.GaussianBlur(img, (0, 0), 13), base.soft(cv2.bitwise_and(box, blue), 3))
        for name, picture in ((f"closeup-{n}", img), (f"closeup-{n}-shut", shut(img, eyes))):
            Image.fromarray(picture[..., ::-1]).save(folder / f"{name}.webp", quality=90, method=6)


if __name__ == "__main__":
    main()
