"""Builds the office picture and the moving team from the owner's painted scene.

    python scripts/office_scene.py

Reads office-scene-v2.webp (never changed) and writes, beside it: office-scene-v3.webp, the depth
layers cut from it, and `people/<key>-body.webp`, `<key>-head.webp` per person, with their places in
src/pages/office/figures.json. The old Meeting Room becomes the growth officer's cabin and the
personal assistant's; the owner keeps his own. Behind each person the wall is filled in, so they can
breathe and turn without a second outline showing.
"""

# ruff: noqa: E501, PLR0913, PLR0915, PLR0917, PLR2004 - a drawing: every number is a place on the picture

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1] / "frontend"
ART = ROOT / "public/assets/studio/design"
OUT = ART / "people"
W, H = 1672, 941

BODY = {
    "engineer": [
        (270, 318),
        (312, 320),
        (326, 345),
        (318, 375),
        (308, 405),
        (312, 425),
        (322, 445),
        (345, 478),
        (400, 486),
        (416, 500),
        (412, 508),
        (345, 511),
        (255, 512),
        (225, 495),
        (203, 460),
        (205, 430),
        (225, 408),
        (244, 398),
        (243, 372),
        (244, 340),
    ],
    "qa": [
        (1365, 326),
        (1395, 324),
        (1402, 345),
        (1398, 375),
        (1400, 398),
        (1425, 412),
        (1445, 440),
        (1455, 512),
        (1325, 512),
        (1278, 505),
        (1285, 490),
        (1315, 490),
        (1310, 470),
        (1335, 440),
        (1345, 412),
        (1335, 392),
        (1338, 365),
        (1345, 340),
    ],
    "manager": [
        (285, 583),
        (315, 583),
        (340, 610),
        (352, 660),
        (350, 720),
        (352, 750),
        (385, 768),
        (390, 782),
        (345, 790),
        (250, 792),
        (230, 765),
        (220, 730),
        (215, 700),
        (228, 680),
        (245, 640),
        (262, 605),
    ],
    "producer": [
        (1465, 594),
        (1492, 594),
        (1499, 625),
        (1496, 660),
        (1480, 680),
        (1510, 700),
        (1519, 745),
        (1512, 790),
        (1430, 792),
        (1392, 782),
        (1336, 772),
        (1342, 758),
        (1400, 745),
        (1418, 715),
        (1428, 690),
        (1428, 660),
        (1430, 625),
        (1445, 602),
    ],
    "owner": [
        (435, 116),
        (465, 114),
        (477, 130),
        (476, 158),
        (490, 163),
        (500, 185),
        (512, 192),
        (508, 200),
        (492, 196),
        (482, 248),
        (430, 250),
        (375, 248),
        (374, 232),
        (385, 195),
        (400, 178),
        (428, 170),
        (426, 140),
    ],
    "assistant": [
        (225, 117),
        (245, 117),
        (262, 130),
        (272, 160),
        (275, 195),
        (285, 213),
        (322, 216),
        (312, 250),
        (295, 268),
        (240, 268),
        (180, 266),
        (174, 245),
        (180, 200),
        (190, 180),
        (205, 165),
        (215, 135),
    ],
}
HEAD = {
    "engineer": [
        (268, 316),
        (314, 317),
        (328, 345),
        (320, 378),
        (306, 404),
        (290, 408),
        (262, 398),
        (246, 385),
        (241, 345),
    ],
    "qa": [
        (1360, 325),
        (1397, 322),
        (1404, 350),
        (1396, 395),
        (1385, 408),
        (1365, 408),
        (1342, 392),
        (1334, 365),
        (1342, 338),
    ],
    "manager": [
        (285, 582),
        (318, 582),
        (342, 612),
        (352, 660),
        (335, 668),
        (320, 672),
        (290, 672),
        (262, 668),
        (235, 672),
        (245, 635),
        (262, 603),
    ],
    "producer": [
        (1465, 592),
        (1495, 592),
        (1501, 630),
        (1492, 668),
        (1470, 682),
        (1445, 682),
        (1427, 665),
        (1426, 625),
        (1443, 600),
    ],
    "owner": [
        (434, 114),
        (467, 112),
        (479, 130),
        (476, 165),
        (463, 184),
        (443, 184),
        (430, 165),
        (425, 138),
    ],
    "assistant": [
        (224, 115),
        (247, 115),
        (266, 132),
        (273, 165),
        (262, 183),
        (240, 184),
        (212, 182),
        (205, 165),
        (214, 135),
    ],
}
NECK = {
    "engineer": (285, 402),
    "qa": (1385, 405),
    "manager": (305, 672),
    "producer": (1465, 680),
    "owner": (453, 184),
    "assistant": (243, 183),
}
SEAT = {
    "engineer": (300, 512),
    "qa": (1390, 512),
    "manager": (300, 790),
    "producer": (1450, 790),
    "owner": (432, 250),
    "assistant": (240, 268),
}


# Where the eyes are, for a blink, and the hands that type.
EYES = {
    "engineer": [(284, 367), (303, 371)],
    "qa": [(1347, 382), (1365, 378)],
    "manager": [(297, 628), (321, 628)],
    "producer": [(1435, 643), (1455, 643)],
    "owner": [(445, 148), (463, 147)],
    "assistant": [(1431, 147), (1413, 147)],
    "growth": [(1202, 162), (1224, 162)],
}
HANDS = {
    "engineer": (345, 482, 72, 30),
    "qa": (1276, 488, 48, 24),
    "manager": (318, 760, 74, 32),
    "producer": (1335, 756, 70, 30),
    "owner": (425, 232, 45, 20),
}


def poly(points: list[tuple[int, int]], grow: int = 0) -> np.ndarray:
    m = np.zeros((H, W), np.uint8)
    cv2.fillPoly(m, [np.array(points, np.int32)], 255)
    return cv2.dilate(m, np.ones((2 * grow + 1,) * 2, np.uint8)) if grow else m


def cut(img: np.ndarray, points: list[tuple[int, int]]) -> np.ndarray:
    """The person inside a rough outline: GrabCut, started from the outline."""
    near, sure = poly(points, 7), cv2.erode(poly(points), np.ones((13, 13), np.uint8))
    x, y, w, h = cv2.boundingRect(poly(points, 30))
    mask = np.full((H, W), cv2.GC_BGD, np.uint8)
    mask[near > 0] = cv2.GC_PR_BGD
    mask[poly(points) > 0] = cv2.GC_PR_FGD
    mask[sure > 0] = cv2.GC_FGD
    part = mask[y : y + h, x : x + w].copy()
    cv2.grabCut(
        img[y : y + h, x : x + w],
        part,
        None,
        np.zeros((1, 65)),
        np.zeros((1, 65)),
        5,
        cv2.GC_INIT_WITH_MASK,
    )
    out = np.zeros((H, W), np.uint8)
    out[y : y + h, x : x + w] = np.where((part == 1) | (part == 3), 255, 0)
    out = cv2.morphologyEx(out, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    return cv2.morphologyEx(out, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))


def paste(base: np.ndarray, top: np.ndarray, alpha: np.ndarray, x: int = 0, y: int = 0) -> None:
    h, w = top.shape[:2]
    a = (alpha.astype(np.float32) / 255)[..., None]
    base[y : y + h, x : x + w] = (top * a + base[y : y + h, x : x + w] * (1 - a)).astype(np.uint8)


def down(
    img: np.ndarray, x0: int, x1: int, y_from: tuple[int, int], y0: int, y1: int, dark: float = 0.75
) -> None:
    """Continue a panelled wall downwards: each column keeps its own colour, a little darker."""
    column = np.median(img[y_from[0] : y_from[1], x0:x1].astype(np.float32), axis=0)
    column = 0.6 * column + 0.4 * cv2.GaussianBlur(column[None], (0, 0), 9)[0]
    for y in range(y0, y1):
        k = (y - y0) / max(1, y1 - y0)
        img[y, x0:x1] = np.clip(column * (1 - (1 - dark) * k), 0, 255)
    noise = np.random.default_rng(3).normal(0, 1.6, (y1 - y0, x1 - x0, 1))
    img[y0:y1, x0:x1] = np.clip(img[y0:y1, x0:x1] + noise, 0, 255).astype(np.uint8)


def rebuilt(old: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The scene with its rooms changed, and the growth officer's cut-out alpha."""
    new = old.copy()
    # --- the owner's cabin: his alone
    mona = cv2.dilate(cut(old, BODY["assistant"]), np.ones((9, 9), np.uint8))
    room = old.copy()
    down(room, 160, 330, (76, 108), 108, 200)
    room[198:216, 160:276] = cv2.resize(old[198:216, 276:300], (116, 18))
    # a low cabinet under the lit shelf: warm at the top, dark at the floor, in door panels
    fall = np.linspace(1.0, 0.0, 59)[:, None, None] ** 1.6
    room[216:275, 150:330] = (np.array([30, 26, 26]) + np.array([14, 32, 62]) * fall).astype(
        np.uint8
    )
    for seam in range(176, 330, 37):
        room[219:272, seam : seam + 2] = (room[219:272, seam : seam + 2] * 0.5).astype(np.uint8)
        room[219:272, seam + 2] = np.clip(room[219:272, seam + 2] * 1.35, 0, 255).astype(np.uint8)
    hole = cv2.dilate(mona, np.ones((5, 5), np.uint8))
    hole[:, :166] = 0
    chair = poly([(150, 175), (196, 170), (200, 270), (148, 270)])  # her chair goes too
    hole = np.maximum(
        hole, np.maximum(chair, poly([(176, 214), (322, 214), (312, 263), (176, 261)]))
    )
    hole[263:] = 0  # the balcony's edge stays as painted
    hole[:, 168:172] = 0
    paste(new, room, cv2.GaussianBlur(hole, (0, 0), 1.5))
    plant = old[130:290, 622:716]
    pm = cut(
        old,
        [
            (640, 140),
            (700, 140),
            (712, 180),
            (690, 232),
            (684, 290),
            (648, 290),
            (645, 232),
            (624, 180),
        ],
    )[130:290, 622:716]
    leaf = plant.astype(int)
    green = (leaf[..., 1] > leaf[..., 0] * 1.05) | (np.arange(160)[:, None] > 100)
    pm = np.where(green, pm, 0).astype(np.uint8)
    s = 0.86
    size = (int(94 * s), int(160 * s))
    shade = np.zeros((H, W), np.uint8)
    cv2.ellipse(shade, (249, 261), (26, 3), 0, 0, 360, 170, -1)
    paste(new, np.zeros_like(new), cv2.GaussianBlur(shade, (0, 0), 2))
    paste(
        new,
        cv2.resize(plant, size, interpolation=cv2.INTER_AREA),
        cv2.GaussianBlur(cv2.resize(pm, size), (0, 0), 0.7),
        208,
        262 - size[1],
    )

    # --- the personal assistant's cabin: her corner of the old one, mirrored into the right half
    flip = old[:, ::-1].copy()
    tag = (1672 - 239, 206, 28, 15)
    x, y, w, h = tag
    flip[y : y + h, x : x + w] = flip[y : y + h, x : x + w][:, ::-1]
    side = np.zeros((H, W), np.uint8)
    cv2.fillPoly(
        side,
        [
            np.array(
                [
                    (1345, 82),
                    (1420, 56),
                    (1500, 34),
                    (1560, 40),
                    (1590, 70),
                    (1592, 262),
                    (1345, 277),
                ],
                np.int32,
            )
        ],
        255,
    )
    paste(new, flip, cv2.GaussianBlur(side, (0, 0), 1.2))

    # --- the growth officer's cabin: the meeting room's left half, cleared
    clear = old.copy()
    down(clear, 1160, 1346, (150, 172), 170, 290, 0.6)
    wall = np.zeros((H, W), np.uint8)
    wall[172:286, 1166:1343] = 255
    wall[84:176, 1336:1346] = 0
    paste(new, clear, cv2.GaussianBlur(wall, (0, 0), 2))
    screen = cv2.resize(old[93:181, 1343:1485], (84, 54), interpolation=cv2.INTER_AREA)
    cv2.rectangle(new, (1251, 105), (1336, 160), (24, 14, 10), -1)
    new[106:160, 1252:1336] = screen
    kabir = cv2.imread(str(ART / "meet-growth.webp"), cv2.IMREAD_COLOR)

    big = cv2.copyMakeBorder(kabir, 0, 90, 0, 0, cv2.BORDER_REPLICATE)
    gm = np.full(big.shape[:2], cv2.GC_PR_BGD, np.uint8)
    cv2.fillPoly(
        gm,
        [
            np.array(
                [
                    (95, 60),
                    (130, 30),
                    (185, 26),
                    (235, 50),
                    (255, 110),
                    (235, 190),
                    (312, 245),
                    (312, 438),
                    (0, 438),
                    (0, 262),
                    (90, 205),
                    (70, 130),
                ],
                np.int32,
            )
        ],
        cv2.GC_PR_FGD,
    )
    cv2.fillPoly(
        gm,
        [
            np.array(
                [
                    (115, 75),
                    (210, 60),
                    (225, 110),
                    (205, 190),
                    (215, 240),
                    (290, 260),
                    (300, 430),
                    (12, 430),
                    (12, 280),
                    (110, 240),
                    (95, 130),
                ],
                np.int32,
            )
        ],
        cv2.GC_FGD,
    )
    gm[:200, :55] = gm[:200, 275:] = cv2.GC_BGD
    cv2.grabCut(big, gm, None, np.zeros((1, 65)), np.zeros((1, 65)), 6, cv2.GC_INIT_WITH_MASK)
    ka = np.where((gm == 1) | (gm == 3), 255, 0).astype(np.uint8)
    ka = cv2.GaussianBlur(
        cv2.erode(
            cv2.morphologyEx(ka, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8)),
            np.ones((3, 3), np.uint8),
        ),
        (0, 0),
        1.6,
    )
    k = 0.365
    size = (round(big.shape[1] * k), round(big.shape[0] * k))
    kabir_s, ka_s = (
        cv2.resize(big, size, interpolation=cv2.INTER_AREA),
        cv2.resize(ka, size, interpolation=cv2.INTER_AREA),
    )
    kabir_s = np.clip(kabir_s * np.array([1.0, 0.94, 0.98]) * 0.97, 0, 255).astype(np.uint8)
    kx, ky = 1150, 116
    layer, alpha = np.zeros_like(new), np.zeros((H, W), np.uint8)
    layer[ky : ky + size[1], kx : kx + size[0]], alpha[ky : ky + size[1], kx : kx + size[0]] = (
        kabir_s,
        ka_s,
    )

    # desk, laptop and mug in front of him
    front, fa = np.zeros_like(new), np.zeros((H, W), np.uint8)
    front[246:290, 1140:1344], fa[246:290, 1140:1344] = (
        flip[246:290, 1140:1344],
        poly([(1140, 253), (1344, 247), (1344, 282), (1140, 290)])[246:290, 1140:1344],
    )
    lap = poly([(492, 195), (561, 199), (547, 257), (475, 253)])
    for name_mask, dx, dy in (
        (lap, 772, 0),
        (poly([(571, 232), (594, 232), (593, 259), (572, 259)]), 572, 2),
    ):
        ys, xs = np.nonzero(name_mask)
        front[ys + dy, xs + dx], fa[ys + dy, xs + dx] = old[ys, xs], 255
    fa = cv2.GaussianBlur(fa, (0, 0), 0.7)
    # the glass wall between the two cabins
    for i, c in enumerate(
        [(70, 40, 18), (150, 95, 45), (235, 200, 150), (120, 70, 34), (60, 32, 16), (34, 20, 12)]
    ):
        front[80:273, 1340 + i], fa[80:273, 1340 + i] = c, 255
    return new, np.dstack([layer, alpha]), np.dstack([front, fa])


def soft(mask: np.ndarray, by: float) -> np.ndarray:
    return cv2.GaussianBlur(mask, (0, 0), by)


def save(rgb: np.ndarray, alpha: np.ndarray, name: str) -> list[int]:
    ys, xs = np.nonzero(alpha > 2)
    x0, x1, y0, y1 = max(0, xs.min() - 1), xs.max() + 2, max(0, ys.min() - 1), ys.max() + 2
    rgba = np.dstack([rgb[y0:y1, x0:x1, ::-1], alpha[y0:y1, x0:x1]])
    Image.fromarray(rgba, "RGBA").save(OUT / f"{name}.webp", quality=92, method=6)
    return [int(x0), int(y0), int(x1 - x0), int(y1 - y0)]


def headless(alpha: np.ndarray, head: list[tuple[int, int]], neck_y: int) -> np.ndarray:
    """The body without its head, kept a little way up the neck, so a turned head shows no second one."""
    kept = np.clip((np.arange(H) - (neck_y - 15)) / 6, 0, 1)[:, None]
    inside = soft(poly(head, 5), 1.0).astype(np.float32) / 255
    return (alpha * (1 - inside * (1 - kept))).astype(np.uint8)


def main() -> None:
    OUT.mkdir(exist_ok=True)
    old = cv2.cvtColor(
        np.array(Image.open(ART / "office-scene-v2.webp").convert("RGB")), cv2.COLOR_RGB2BGR
    )
    scene, kabir, desk = rebuilt(old)
    ma = {
        k: [(1671 - x, y) for x, y in v]
        for k, v in (("b", BODY["assistant"]), ("h", HEAD["assistant"]))
    }
    bodies = {**BODY, "assistant": ma["b"]}
    heads = {**HEAD, "assistant": ma["h"]}
    necks = {**NECK, "assistant": (1671 - 243, 183), "growth": (1150 + 60, 116 + 78)}
    seats = {**SEAT, "assistant": (1671 - 240, 268), "growth": (1207, 262)}
    heads["growth"] = [
        (1180, 112),
        (1240, 112),
        (1250, 150),
        (1236, 190),
        (1220, 199),
        (1196, 199),
        (1178, 186),
        (1172, 150),
    ]
    figures: dict[str, dict[str, list]] = {}
    source, holes = scene.copy(), np.zeros((H, W), np.uint8)
    for key, points in bodies.items():
        person = cut(source, points)
        whole = soft(person, 0.8)
        head = soft(
            cv2.bitwise_and(cv2.dilate(person, np.ones((3, 3), np.uint8)), poly(heads[key], 2)), 0.9
        )
        # the head fades into the neck, so a small turn never opens a gap
        nx, ny = necks[key]
        fade = np.clip((ny + 2 - np.arange(H)) / 9, 0, 1)[:, None]
        head = (head * fade).astype(np.uint8)
        figures[key] = {
            "body": save(source, headless(whole, heads[key], ny), f"{key}-body"),
            "head": save(source, head, f"{key}-head"),
            "neck": [nx, ny],
            "seat": list(seats[key]),
        }
        holes = np.maximum(
            holes, cv2.dilate(person, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (17, 17)))
        )
    k_alpha = kabir[..., 3]
    head = cv2.bitwise_and(k_alpha, poly(heads["growth"], 3))
    head = (head * np.clip((necks["growth"][1] + 2 - np.arange(H)) / 9, 0, 1)[:, None]).astype(
        np.uint8
    )
    figures["growth"] = {
        "body": save(
            kabir[..., :3], headless(k_alpha, heads["growth"], necks["growth"][1]), "growth-body"
        ),
        "head": save(kabir[..., :3], head, "growth-head"),
        "neck": list(necks["growth"]),
        "seat": list(seats["growth"]),
    }
    for key, eyes in EYES.items():
        img = kabir[..., :3] if key == "growth" else source
        skin = [
            np.median(img[y + 6 : y + 10, x - 3 : x + 4].reshape(-1, 3), axis=0) for x, y in eyes
        ]
        b, g, red = (np.mean(skin, axis=0) * 0.86).astype(int)
        figures[key]["eyes"] = [list(e) for e in eyes]
        figures[key]["skin"] = [int(red), int(g), int(b)]
        if key in HANDS:
            figures[key]["hands"] = list(HANDS[key])
    figures["growth"]["front"] = save(desk[..., :3], desk[..., 3], "growth-front")
    scene = cv2.inpaint(scene, holes, 4, cv2.INPAINT_TELEA)

    Image.fromarray(scene[..., ::-1]).save(ART / "office-scene-v3.webp", quality=90, method=6)
    for layer in ("core", "edge", "floor", "front", "middle", "upper"):
        alpha = np.array(Image.open(ART / f"office-depth-{layer}.webp").convert("RGBA"))[..., 3]
        Image.fromarray(np.dstack([scene[..., ::-1], alpha]), "RGBA").save(
            ART / f"office-depth-{layer}-v3.webp", quality=88, method=6
        )
    (ROOT / "src/pages/office/figures.json").write_text(
        json.dumps(figures, indent=1) + "\n", encoding="utf-8"
    )

    # a picture of the result at rest, to look at
    seen = scene.copy()
    for key, f in figures.items():
        for part in ("body", "head", "front"):
            if part in f:
                img = np.array(Image.open(OUT / f"{key}-{part}.webp").convert("RGBA"))
                paste(seen, img[..., 2::-1], img[..., 3], f[part][0], f[part][1])
    check = Path(tempfile.gettempdir())
    cv2.imwrite(str(check / "office-check.png"), seen)
    cv2.imwrite(str(check / "office-empty.png"), scene)


if __name__ == "__main__":
    main()
