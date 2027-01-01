"""The Windows office from the owner's design of 31 December 2026: the commander on the wall, the team at the
long desk, the personal assistant and the owner side by side in front.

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

# The owner's file is 1672 x 941; everything below is measured on it, in enlarged parts.
SX, SY = 2048 / 1672, 1152 / 941
Points = list[list[int]]


def placed(x0: int, y0: int, by: float, points: tuple[tuple[int, int], ...]) -> Points:
    return [[round((x0 + x / by) * SX), round((y0 + y / by) * SY)] for x, y in points]


def left(*points: tuple[int, int]) -> Points:
    return placed(160, 400, 3.5, points)


def right(*points: tuple[int, int]) -> Points:
    return placed(1160, 400, 4, points)


def front(*points: tuple[int, int]) -> Points:
    return placed(620, 420, 3, points)


def whole(*points: tuple[int, int]) -> Points:
    return placed(0, 0, 1, points)


OUTLINES = {
    "engineer": left((430, 62), (500, 85), (545, 140), (560, 230), (580, 330), (578, 395), (605, 410), (625, 470), (680, 580), (722, 680), (720, 725), (680, 742), (640, 745), (600, 726), (598, 540), (198, 533), (196, 726), (160, 745), (80, 745), (42, 720), (45, 680), (95, 570), (140, 470), (165, 405), (200, 360), (260, 260), (290, 180), (340, 100)),
    "qa": left((1040, 48), (1095, 70), (1105, 95), (1155, 130), (1168, 200), (1180, 250), (1155, 290), (1130, 340), (1200, 380), (1240, 410), (1270, 500), (1300, 590), (1340, 680), (1335, 725), (1270, 735), (1250, 720), (1248, 530), (858, 528), (858, 728), (780, 735), (748, 710), (755, 660), (810, 560), (840, 420), (870, 390), (920, 365), (925, 280), (960, 240), (955, 170), (975, 130), (962, 90), (990, 55)),
    "producer": left((1660, 85), (1730, 110), (1770, 170), (1790, 280), (1825, 380), (1830, 420), (1860, 500), (1862, 560), (1810, 640), (1792, 715), (1788, 532), (1400, 530), (1402, 722), (1370, 722), (1362, 690), (1375, 620), (1410, 500), (1425, 410), (1455, 395), (1500, 310), (1510, 200), (1560, 120), (1600, 90)),
    "manager": right((370, 88), (450, 105), (510, 160), (545, 250), (570, 330), (625, 430), (600, 455), (650, 465), (680, 530), (720, 640), (780, 740), (797, 790), (790, 816), (700, 820), (695, 606), (230, 602), (228, 822), (110, 822), (92, 800), (100, 740), (140, 620), (170, 500), (185, 460), (210, 420), (235, 350), (240, 260), (270, 170), (320, 105)),
    "growth": right((1085, 82), (1150, 90), (1210, 130), (1260, 220), (1285, 300), (1330, 370), (1360, 420), (1355, 445), (1410, 455), (1430, 500), (1460, 600), (1520, 700), (1557, 790), (1550, 822), (1480, 822), (1427, 820), (1425, 606), (945, 602), (943, 822), (850, 822), (832, 800), (840, 740), (890, 610), (925, 480), (960, 455), (955, 420), (1000, 300), (1000, 200), (1030, 110)),
    "assistant": front((455, 100), (540, 125), (600, 180), (650, 250), (670, 330), (700, 400), (735, 460), (745, 500), (750, 540), (770, 590), (800, 650), (826, 716), (665, 720), (650, 735), (648, 945), (635, 965), (600, 980), (500, 975), (350, 976), (250, 978), (100, 962), (38, 940), (33, 900), (60, 800), (100, 700), (130, 620), (148, 540), (170, 490), (215, 400), (235, 330), (270, 250), (310, 170), (370, 115)),
    "owner": front((1180, 52), (1260, 60), (1330, 100), (1360, 160), (1365, 235), (1388, 245), (1385, 310), (1370, 340), (1372, 400), (1420, 425), (1500, 450), (1640, 490), (1680, 560), (1740, 660), (1800, 760), (1865, 880), (1868, 940), (1800, 960), (1680, 975), (1560, 975), (1330, 980), (1318, 900), (1318, 740), (1300, 720), (862, 716), (880, 680), (920, 600), (950, 510), (1040, 480), (1170, 450), (1135, 410), (1120, 380), (1095, 310), (1095, 250), (1062, 170), (1080, 100)),
}
EYES = {"engineer": left((430, 215), (497, 225)), "qa": left((1068, 232), (1130, 243)), "producer": left((1625, 228), (1698, 238)), "manager": right((342, 268), (430, 248)), "growth": right((1055, 268), (1140, 245))}
NECKS = {"engineer": left((385, 375))[0], "qa": left((1040, 365))[0], "producer": left((1625, 372))[0], "manager": right((420, 420))[0], "growth": right((1165, 405))[0]}
SEATS = {"engineer": left((390, 730))[0], "qa": left((1050, 730))[0], "producer": left((1610, 720))[0], "manager": right((450, 830))[0], "growth": right((1190, 830))[0]}
# Above what the laptops hide: at the meeting table everybody is seen down to here.
CHEST = {"engineer": 672, "qa": 671, "producer": 671, "manager": 673, "growth": 673, "assistant": 783, "owner": 783}


def calm(head: Points, neck: Points, seat: Points, eyes: Points | None = None) -> dict:
    (x0, y0), (x1, y1) = head
    return {"head": [x0, y0, x1 - x0, y1 - y0], "neck": neck[0], "seat": seat[0], "eyes": eyes or [], "lid": [31, 17] if eyes else [0, 0], "skin": [0, 0, 0], "calm": True}


CALM = {
    "assistant": calm(front((330, 100), (600, 470)), front((470, 480)), front((420, 970)), front((453, 317), (549, 291))),
    "owner": calm(front((1060, 52), (1390, 490)), front((1270, 490)), front((1370, 970))),
}

# Painted words and numbers: each plain surface is filled from its own colours.
PLAIN = [
    whole((60, 120), (254, 156), (254, 424), (238, 446), (228, 470), (210, 498), (206, 507), (60, 520)),  # the menu on the left wall, up to her hair
    whole((345, 211), (585, 222), (585, 353), (345, 358)),  # Mission Hub
    whole((1157, 214), (1396, 208), (1396, 405), (1157, 405)),  # Business Overview
    whole((222, 560), (325, 560), (325, 600), (222, 600)), whole((410, 558), (512, 558), (512, 600), (410, 600)), whole((566, 558), (666, 558), (666, 600), (566, 600)),
    whole((1222, 558), (1328, 558), (1328, 600), (1222, 600)), whole((1402, 558), (1512, 558), (1512, 600), (1402, 600)),
    whole((1284, 526), (1317, 526), (1319, 547), (1284, 547)),  # a badge on green cloth
    whole((649, 532), (675, 532), (677, 549), (649, 549)),  # and on red
    whole((880, 680), (1020, 680), (1020, 766), (880, 766)),
    whole((217, 613), (328, 613), (336, 648), (209, 648)), whole((391, 613), (493, 613), (501, 648), (383, 648)), whole((548, 613), (652, 613), (658, 648), (541, 648)),
    whole((1237, 613), (1350, 613), (1358, 648), (1229, 648)), whole((1414, 613), (1530, 613), (1538, 648), (1406, 648)),
    whole((666, 760), (820, 760), (828, 806), (656, 806)), whole((1086, 760), (1239, 760), (1248, 806), (1077, 806)),
]
# Lettering on clothes, on the cube and across the commander's chest (x0, y0, x1, y1).
LETTERS = [(300, 530, 326, 552), (478, 524, 506, 550), (1476, 530, 1502, 548), (718, 634, 766, 664), (1078, 616, 1122, 645), (124, 726, 182, 780), (778, 354, 1002, 418)]
# Her blouse, closed up to under the pendant.
BLOUSE = front((432, 636), (470, 652), (520, 660), (560, 652), (590, 632), (600, 700), (592, 790), (560, 850), (525, 886), (488, 850), (466, 770), (448, 700))


def plain(img: np.ndarray, points: Points) -> np.ndarray:
    """A flat surface without its writing: a smooth colour fitted to its own darker pixels."""
    mask = base.poly(points)
    ys, xs = np.nonzero(mask)
    x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    part, inner = img[y0:y1, x0:x1].astype(np.float32), mask[y0:y1, x0:x1] > 0
    gy, gx = np.mgrid[-1 : 1 : (y1 - y0) * 1j, -1 : 1 : (x1 - x0) * 1j]
    terms = np.stack([np.ones_like(gx), gx, gy, gx * gy, gx * gx, gy * gy], axis=2)
    light = part.max(axis=2)
    dark = inner & (light <= np.percentile(light[inner], 42))
    fill = terms @ np.linalg.lstsq(terms[dark], part[dark], rcond=None)[0]
    fill += np.random.default_rng(3).normal(0, 1.2, fill.shape)
    layer = img.copy()
    layer[y0:y1, x0:x1] = np.clip(fill, 0, 255)
    return base.over(img, layer, base.soft(cv2.erode(mask, np.ones((3, 3), np.uint8)), 2.5))


def closed(img: np.ndarray) -> np.ndarray:
    """Her blouse goes up to the collarbone: its own white, folded in the middle, in the jacket's shade."""
    mask = base.poly(BLOUSE)
    ys, xs = np.nonzero(mask)
    x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
    gy, gx = np.mgrid[0 : base.H, 0 : base.W].astype(np.float32)
    u, v = (gx - (x0 + x1) / 2) / ((x1 - x0) / 2), (gy - y0) / (y1 - y0)
    shade = 0.97 - 0.2 * np.abs(u) ** 1.8 - 0.1 * v
    for middle, deep in ((0.02 + 0.03 * v, 0.13), (-0.42 + 0.3 * v, 0.06), (0.46 - 0.3 * v, 0.06)):
        shade -= deep * np.exp(-(((u - middle) / 0.055) ** 2)) * np.clip(v * 3, 0, 1)
    white = np.clip(shade[..., None] * np.array([238, 232, 240], np.float32), 0, 255).astype(np.uint8)
    edge = np.clip(1 - np.abs(cv2.distanceTransform(255 - mask, cv2.DIST_L2, 5) - 2) / 4, 0, 1) * (gy < y0 + 0.16 * (y1 - y0))
    shadowed = (img * (1 - 0.28 * edge[..., None])).astype(np.uint8)
    return base.over(shadowed, white, base.soft(mask, 1.3))


def cleared(img: np.ndarray) -> np.ndarray:
    out = img.copy()
    mask = np.zeros((base.H, base.W), np.uint8)
    for box in LETTERS:
        x0, y0, x1, y1 = (round(n * k) for n, k in zip(box, (SX, SY, SX, SY), strict=True))
        part = img[y0:y1, x0:x1].astype(int)
        behind = np.dstack([cv2.medianBlur(img[y0:y1, x0:x1, c].copy(), 41) for c in range(3)]).astype(int)
        mask[y0:y1, x0:x1] = np.where((part - behind).max(axis=2) > (45 if x1 - x0 > 200 else 16), 255, 0)
    out = cv2.inpaint(out, cv2.dilate(mask, np.ones((7, 7), np.uint8)), 6, cv2.INPAINT_TELEA)
    for points in PLAIN:
        out = plain(out, points)
    return closed(out)


def brow(img: np.ndarray, eyes: Points) -> list[int]:
    """The skin between and above the eyes: what a closed lid looks like."""
    (ax, ay), (bx, by) = eyes[0], eyes[1]
    wide = bx - ax
    x, y = round((ax + bx) / 2 + (by - ay) * 0.55), round((ay + by) / 2 - wide * 0.55)
    r = max(2, round(wide * 0.12))
    tone = np.median(img[y - r : y + r + 1, x - r : x + r + 1].reshape(-1, 3), axis=0) * (0.8, 0.88, 0.97)
    return [int(c) for c in tone[::-1]]  # OpenCV keeps blue first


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
    figures.pop("poses", None)
    figures["windows"] = base.figures_of("windows", img, masks, people)
    for key, y in CHEST.items():
        figures["windows"][key]["chest"] = y
        who = figures["windows"][key]
        if key not in CALM:  # this picture has large eyes
            who["lid"] = [round(who["lid"][0] * 1.4, 1), round(who["lid"][1] * 1.9, 1)]
        if who["eyes"]:
            who["skin"] = brow(img, who["eyes"])
    seats.write_text(json.dumps(figures) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
