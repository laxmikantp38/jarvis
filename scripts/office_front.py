"""The two at the front desk: facing the room when nobody talks, turned to each other when they do.

    python scripts/office_front.py        (after office_windows.py, which makes the room)

Reads scripts/art/office-windows-{front,listen,answer}.webp (the owner's own pictures of the same room; only
these two sit differently) and lays each on the first picture, so that the desk and what stands on it do not
move when they turn. Writes <pose>-desk.webp (their chairs and the desk) and <pose>-<key>.webp, with their
places in seats.json.
"""

# ruff: noqa: E501, PLR2004 - a drawing: every number is a place on the picture

from __future__ import annotations

import json

import cv2
import numpy as np
import office_designs as base
import office_windows as room
from PIL import Image

Boxes = list[tuple[int, int, int, int]]

# Things that stand still in both pictures: they decide how the second is laid on the first.
STILL: Boxes = [(700, 700, 965, 960), (1262, 740, 1560, 925), (1822, 830, 1960, 940), (900, 925, 1900, 1140), (1860, 480, 2048, 820), (950, 870, 1190, 955), (1560, 870, 1810, 955), (1000, 150, 1660, 490)]
# "front": nobody talks; "listen": he talks to her; "answer": she talks.
OUTLINES = {
    "front": {
        "assistant": [[1105, 459], [1070, 475], [1030, 520], [1005, 590], [984, 640], [955, 675], [938, 730], [975, 750], [970, 790], [928, 826], [934, 853], [1045, 860], [1060, 869], [1190, 869], [1195, 826], [1258, 822], [1260, 869], [1275, 869], [1277, 770], [1272, 730], [1250, 680], [1226, 655], [1220, 610], [1196, 550], [1171, 490], [1140, 464]],
        "owner": [[1545, 454], [1495, 478], [1479, 520], [1477, 580], [1498, 621], [1395, 655], [1370, 700], [1357, 743], [1525, 748], [1535, 790], [1532, 860], [1545, 873], [1790, 873], [1796, 840], [1766, 760], [1721, 675], [1660, 645], [1602, 620], [1613, 560], [1609, 500], [1580, 464]],
    },
    "listen": {
        "assistant": [[1112, 463], [1059, 483], [1027, 527], [1005, 577], [985, 634], [979, 659], [968, 681], [954, 721], [949, 740], [970, 765], [959, 793], [931, 815], [931, 855], [1031, 860], [1053, 871], [1189, 871], [1192, 840], [1201, 826], [1261, 826], [1262, 871], [1274, 871], [1269, 815], [1264, 746], [1250, 702], [1234, 662], [1213, 646], [1201, 577], [1196, 521], [1176, 484], [1150, 467]],
        "owner": [[1525, 456], [1477, 474], [1471, 502], [1458, 546], [1449, 587], [1455, 609], [1452, 643], [1403, 656], [1387, 696], [1364, 746], [1522, 747], [1531, 790], [1542, 871], [1816, 870], [1821, 840], [1800, 796], [1772, 740], [1734, 671], [1719, 659], [1656, 634], [1599, 607], [1613, 577], [1617, 521], [1610, 487], [1572, 463]],
    },
    "answer": {
        "assistant": [[1119, 463], [1069, 477], [1033, 515], [1011, 577], [992, 621], [982, 656], [961, 671], [949, 715], [945, 738], [978, 759], [966, 793], [931, 815], [931, 848], [1031, 857], [1047, 870], [1184, 871], [1189, 840], [1199, 822], [1257, 822], [1259, 871], [1273, 871], [1266, 815], [1273, 743], [1262, 702], [1241, 657], [1217, 649], [1220, 621], [1210, 565], [1207, 509], [1182, 481], [1150, 465]],
        "owner": [[1516, 456], [1461, 474], [1455, 502], [1443, 546], [1433, 590], [1441, 609], [1440, 640], [1387, 659], [1372, 696], [1350, 744], [1528, 747], [1534, 790], [1539, 871], [1794, 870], [1804, 840], [1787, 796], [1753, 740], [1722, 665], [1706, 652], [1644, 634], [1592, 609], [1607, 577], [1612, 521], [1601, 490], [1562, 463]],
    },
}
SEATS = {"assistant": [1115, 868], "owner": [1580, 872]}
# Her eyelids: each eye's middle and width, and their slant in degrees. His face never moves.
EYES = {
    "front": {"eyes": [[1085, 553, 27], [1143, 552, 27]], "slant": 0},
    "listen": {"eyes": [[1154.5, 564.5, 21]], "slant": -14},
    "answer": {"eyes": [[1153.7, 568, 23], [1182, 567.5, 9]], "slant": -6},
}
# The maker's lettering on the clothes and the mug.
LETTERS: dict[str, Boxes] = {
    "front": [(1025, 710, 1080, 750), (1565, 702, 1627, 740), (1206, 846, 1254, 887)],
    "listen": [(1028, 716, 1079, 751), (1571, 704, 1625, 741), (1212, 847, 1257, 888)],
    "answer": [(1026, 719, 1074, 752), (1577, 703, 1627, 738), (1208, 844, 1251, 884)],
}
# The part of the room the second picture replaces; the wall's screens above it and the name plates and the laptop's lid (live lettering) stay.
DESK = [[904, 500], [1850, 500], [1866, 520], [1866, 830], [1808, 850], [1808, 948], [800, 948], [848, 900], [848, 830], [796, 770], [830, 715], [904, 700]]
LID = [[1310, 775], [1500, 777], [1506, 885], [1318, 880]]
KEPT = [LID, [[954, 878], [1172, 876], [1184, 952], [950, 952]], [[1572, 878], [1790, 876], [1806, 952], [1564, 952]]]


def inside(p: np.ndarray, boxes: Boxes) -> np.ndarray:
    return np.any([(p[:, 0] > a) & (p[:, 0] < c) & (p[:, 1] > b) & (p[:, 1] < d) for a, b, c, d in boxes], axis=0)


def laid(second: np.ndarray, first: np.ndarray) -> np.ndarray:
    """The second picture, moved a few pixels here and there until the still things match the first."""
    sift = cv2.SIFT_create(9000)
    (ka, da), (kb, db) = (sift.detectAndCompute(cv2.cvtColor(p, cv2.COLOR_BGR2GRAY), None) for p in (first, second))
    good = [m for m, n in cv2.BFMatcher().knnMatch(da, db, k=2) if m.distance < 0.72 * n.distance]
    to, at = np.float32([ka[m.queryIdx].pt for m in good]), np.float32([kb[m.trainIdx].pt for m in good])
    near = (np.hypot(*(at - to).T) < 30) & inside(to, STILL)
    to, by = to[near], (at - to)[near]
    kept = [i for i in range(len(to)) if np.hypot(*(by[i] - np.median(by[np.hypot(*(to - to[i]).T) < 90], axis=0))) < 3]
    to, by = to[kept], by[kept]
    gy, gx = np.mgrid[0 : base.H : 16, 0 : base.W : 16].astype(np.float32)
    d2 = (gx[..., None] - to[:, 0]) ** 2 + (gy[..., None] - to[:, 1]) ** 2
    w = np.exp(-d2 / (2 * 45**2)) + 1e-3 * np.exp(-d2 / (2 * 200**2)) + 1e-9
    move = np.stack([(w * by[:, i]).sum(axis=2) / w.sum(axis=2) for i in (0, 1)], axis=2).astype(np.float32)
    move = cv2.GaussianBlur(cv2.resize(move, (base.W, base.H), interpolation=cv2.INTER_CUBIC), (0, 0), 12)
    y, x = np.mgrid[0 : base.H, 0 : base.W].astype(np.float32)
    return cv2.remap(second, x + move[..., 0], y + move[..., 1], cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def pose(name: str, first: np.ndarray) -> dict:
    img = laid(base.read(base.HERE / f"art/office-windows-{name}.webp"), first)
    room.LETTERS, room.BOARDS = LETTERS[name], []
    img = room.cleared(img)
    out = base.OUT / "windows"
    masks = {key: base.cut(img, line) for key, line in OUTLINES[name].items()}
    holes = cv2.dilate(np.maximum(*masks.values()), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15)))
    size = (base.W // 2, base.H // 2)
    small = cv2.inpaint(cv2.resize(img, size, interpolation=cv2.INTER_AREA), cv2.resize(holes, size, interpolation=cv2.INTER_NEAREST), 6, cv2.INPAINT_TELEA)
    empty = base.over(img, cv2.resize(small, (base.W, base.H), interpolation=cv2.INTER_CUBIC), base.soft(holes, 1.5))
    part = base.soft(base.poly(DESK), 5)
    for kept in KEPT:
        part = np.minimum(part, 255 - base.soft(base.poly(kept, 3), 1.5))
    made = {"desk": base.save(empty, part, out / f"{name}-desk.webp"), **EYES[name]}
    for key, seat in SEATS.items():
        made[key] = {"seat": seat, "body": base.save(img, base.soft(masks[key], 0.8), out / f"{name}-{key}.webp")}
    return made


def wall(first: np.ndarray) -> None:
    """The strip under the wall's screens that the first picture's heads hid, as the second shows it."""
    scene = base.OUT / "windows/scene.webp"
    front = laid(base.read(base.HERE / "art/office-windows-front.webp"), first)
    hidden, heads = np.zeros((base.H, base.W), np.uint8), np.zeros((base.H, base.W), np.uint8)
    for key in SEATS:
        hidden = np.maximum(hidden, base.poly(room.OUTLINES[key], 26))
        heads = np.maximum(heads, base.poly(OUTLINES["front"][key], 9))
    hidden[:472] = hidden[520:] = 0
    hidden[heads > 0] = 0
    Image.fromarray(base.over(base.read(scene), front, base.soft(hidden, 2))[..., ::-1]).save(scene, quality=92, method=6)


def main() -> None:
    first = base.read(base.HERE / "art/office-windows-new.webp")
    wall(first)
    seats = base.ROOT / "src/pages/office/seats.json"
    every = json.loads(seats.read_text(encoding="utf-8"))
    every["poses"] = {name: pose(name, first) for name in OUTLINES}
    every.pop("front", None)
    seats.write_text(json.dumps(every) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
