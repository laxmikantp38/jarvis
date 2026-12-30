"""The Windows office from the owner's design of 30 December 2026: one room, the team at a long desk,
the owner and the personal assistant talking in front.

    python scripts/office_windows.py

Reads scripts/art/office-windows-new.webp (2048 x 1152) and writes the pictures and seats.json as
scripts/office_designs.py does. Names, numbers and the company's name come out: the app writes them live.
"""

# ruff: noqa: E501, PLR2004 - a drawing: every number is a place on the picture

from __future__ import annotations

import json

import cv2
import numpy as np
import office_designs as base

SX, SY = 2048 / 1670, 1152 / 941


def team(*points: tuple[int, int]) -> list[list[int]]:
    """Outlines drawn on the team's part of the picture, at twice its size."""
    return [[round((20 + x / 2) * SX), round((350 + y / 2) * SY)] for x, y in points]


def front(*points: tuple[int, int]) -> list[list[int]]:
    """The same for the two in front."""
    return [[round((790 + x / 2) * SX), round((360 + y / 2) * SY)] for x, y in points]


OUTLINES = {
    "producer": team((68, 235), (108, 180), (112, 110), (135, 70), (175, 58), (215, 75), (240, 120), (250, 180), (262, 260), (290, 332), (272, 345), (262, 395), (258, 432), (190, 440), (45, 440), (40, 400), (38, 300), (50, 250)),
    "engineer": team((390, 90), (388, 55), (430, 38), (465, 48), (472, 75), (505, 95), (522, 140), (522, 200), (515, 230), (545, 270), (572, 323), (538, 330), (522, 385), (520, 415), (440, 422), (425, 425), (438, 333), (342, 333), (335, 265), (360, 235), (412, 200), (398, 150)),
    "growth": team((640, 140), (655, 90), (715, 63), (770, 85), (790, 150), (802, 230), (828, 295), (828, 312), (802, 318), (785, 372), (788, 405), (752, 405), (745, 360), (698, 356), (697, 322), (598, 322), (592, 250), (610, 210)),
    "qa": team((905, 130), (925, 75), (965, 55), (1010, 70), (1030, 120), (1037, 200), (1057, 230), (1070, 302), (1040, 305), (1025, 360), (1028, 388), (985, 395), (938, 393), (952, 312), (852, 310), (848, 240), (890, 205)),
    "manager": team((1140, 110), (1160, 70), (1205, 50), (1250, 75), (1262, 130), (1277, 200), (1300, 240), (1308, 290), (1272, 293), (1250, 345), (1253, 372), (1215, 380), (1175, 380), (1188, 300), (1090, 298), (1088, 225), (1112, 190)),
    "assistant": front((55, 505), (75, 420), (130, 330), (190, 220), (225, 130), (270, 80), (340, 53), (430, 62), (480, 98), (502, 150), (500, 225), (488, 262), (522, 282), (530, 320), (518, 370), (540, 390), (553, 430), (576, 490), (470, 494), (490, 665), (467, 665), (467, 612), (355, 612), (350, 640), (340, 670), (165, 672), (155, 650), (78, 642)),
    "owner": front((797, 100), (803, 60), (850, 30), (930, 26), (990, 48), (1032, 110), (1030, 190), (1015, 243), (1060, 262), (1200, 305), (1252, 380), (1312, 520), (1353, 630), (1348, 692), (1230, 706), (1130, 700), (1040, 706), (942, 703), (928, 612), (916, 505), (745, 497), (650, 495), (620, 440), (588, 365), (612, 358), (680, 395), (696, 348), (725, 348), (735, 335), (780, 322), (773, 280), (763, 240), (778, 150)),
}
EYES = {"producer": [[133.7, 516], [155.8, 515.6]], "engineer": [[314.2, 519.2], [333.4, 518.4]], "growth": [[470, 514.8], [487, 514.6]], "qa": [[622, 509.6], [639.6, 509.4]], "manager": [[765.8, 504.6], [782.6, 505]]}
NECKS = {"producer": [124, 562], "engineer": [308, 562], "growth": [460, 558], "qa": [611, 552], "manager": [756, 546]}
SEATS = {"producer": [120, 690], "engineer": [310, 680], "growth": [465, 670], "qa": [612, 660], "manager": [758, 650]}
# Above what the laptops hide: at the meeting table everybody is seen down to here.
CHEST = {"producer": 630, "engineer": 628, "growth": 616, "qa": 612, "manager": 602, "assistant": 736, "owner": 738}
CALM = {
    "assistant": {"head": [1130, 482, 145, 160], "neck": [1200, 640], "seat": [1160, 845], "eyes": [[1234.5, 562.5]], "lid": [25, 13], "skin": [0, 0, 0], "calm": True},
    "owner": {"head": [1435, 455, 175, 190], "neck": [1540, 640], "seat": [1590, 870], "eyes": [], "lid": [0, 0], "skin": [0, 0, 0], "calm": True},
}

# Lettering lifted off things (x0, y0, x1, y1), and boards whose whole face is cleared.
LETTERS = [
    (212, 650, 258, 684), (380, 645, 422, 680), (535, 638, 578, 673), (684, 630, 727, 664), (823, 623, 860, 656),
    (336, 604, 354, 618), (484, 596, 512, 614), (650, 594, 666, 608), (787, 588, 808, 602),
    (1106, 706, 1164, 750), (1564, 694, 1616, 732), (1196, 836, 1250, 882),
    (690, 696, 806, 822),
]
# Wood in upright slats: each column carried down across the sign.
SLATS = (984, 150, 1446, 262)
BOARDS = [(1050, 1008, 1540, 1124), (822, 278, 1040, 470), (1108, 406, 1322, 466), (1390, 274, 1628, 466), (1352, 796, 1456, 868), (962, 882, 1172, 942), (1578, 882, 1794, 942)]


def cleared(img: np.ndarray) -> np.ndarray:
    out = img.copy()
    mask = np.zeros((base.H, base.W), np.uint8)
    for x0, y0, x1, y1 in LETTERS:
        part = img[y0:y1, x0:x1].astype(int)
        size = 61 if y1 - y0 > 80 else 31
        behind = np.dstack([cv2.medianBlur(img[y0:y1, x0:x1, c].copy(), size) for c in range(3)]).astype(int)
        mask[y0:y1, x0:x1] = np.where((part - behind).max(axis=2) > 12, 255, 0)
    out = cv2.inpaint(out, cv2.dilate(mask, np.ones((5, 5), np.uint8)), 5, cv2.INPAINT_TELEA)
    x0, y0, x1, y1 = SLATS
    down = np.linspace(0, 1, y1 - y0)[:, None, None]
    above, below = (np.median(out[y : y + 6, x0:x1], axis=0, keepdims=True) for y in (y0, y1 - 6))
    wood = out.copy()
    wood[y0:y1, x0:x1] = np.clip(above * (1 - down) + below * down + np.random.default_rng(5).normal(0, 1.5, (y1 - y0, x1 - x0, 3)), 0, 255)
    inner = np.zeros((base.H, base.W), np.uint8)
    inner[y0 + 6 : y1 - 4, x0 + 14 : x1 - 14] = 255
    out = base.over(out, wood, base.soft(inner, 5))
    for x0, y0, x1, y1 in BOARDS:
        ramp = np.linspace(0, 1, x1 - x0)[None, :, None]
        left, right = (np.median(out[y0:y1, x : x + 4], axis=1, keepdims=True) for x in (x0, x1 - 4))
        fill = cv2.GaussianBlur((left * (1 - ramp) + right * ramp).astype(np.float32), (0, 0), 6)
        fill += np.random.default_rng(3).normal(0, 1.2, fill.shape)
        edge = np.zeros((base.H, base.W), np.uint8)
        edge[y0 + 2 : y1 - 2, x0 + 2 : x1 - 2] = 255
        layer = out.copy()
        layer[y0:y1, x0:x1] = np.clip(fill, 0, 255)
        out = base.over(out, layer, base.soft(edge, 7 if (x0, y0) == (1108, 406) else 1.5))
    return out


def main() -> None:
    img = cleared(base.read(base.HERE / "art/office-windows-new.webp"))
    people = {}
    for key, outline in OUTLINES.items():
        if key in CALM:
            people[key] = CALM[key]
            continue
        xs, ys = [p[0] for p in outline], [p[1] for p in outline]
        nx, ny = NECKS[key]
        box = [[min(xs) - 4, min(ys) - 6], [max(xs) + 4, min(ys) - 6], [max(xs) + 4, ny + 14], [min(xs) - 4, ny + 14]]
        people[key] = {"head": box, "neck": [nx, ny], "seat": SEATS[key], "eyes": EYES[key]}
    masks = {key: base.cut(img, outline) for key, outline in OUTLINES.items()}
    seats = base.ROOT / "src/pages/office/seats.json"
    figures = json.loads(seats.read_text(encoding="utf-8"))
    figures["windows"] = base.figures_of("windows", img, masks, people)
    for key, y in CHEST.items():
        figures["windows"][key]["chest"] = y
    seats.write_text(json.dumps(figures) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
