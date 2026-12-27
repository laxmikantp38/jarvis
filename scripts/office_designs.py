"""Builds both offices from the owner's two designs: the picture without people, and the people.

    python scripts/office_designs.py

Reads scripts/art/office-{windows,mac}-design.webp and the outlines in scripts/office_people.json,
and writes frontend/public/assets/studio/offices/{windows,mac}/: scene.webp and <key>-{body,head}.webp,
with every place in frontend/src/pages/office/seats.json. The company's name and the people's
labels are taken out of the pictures: the app writes them live. The designs have nobody for the
engineer and the growth officer, so they come from their own portraits.
"""

# ruff: noqa: E501, PLR0913, PLR0914, PLR2004 - a drawing: every number is a place on the picture

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent / "frontend"
OLD = ROOT / "public/assets/studio/design"
OUT = ROOT / "public/assets/studio/offices"
W, H = 2048, 1152
Points = list[list[int]]

# Boxes (x0, y0, x1, y1) whose lettering is lifted off the glass, and panels filled in whole.
LETTERS = {
    "windows": [(1002, 300, 1128, 348), (72, 525, 119, 578), (597, 498, 652, 545), (336, 775, 414, 848), (1456, 690, 1542, 745), (580, 862, 611, 898)],
    "mac": [(576, 238, 666, 272), (626, 580, 742, 632), (1303, 642, 1360, 664), (1688, 608, 1782, 656), (436, 444, 470, 482), (536, 150, 572, 184), (1044, 150, 1078, 184), (1548, 150, 1582, 184), (800, 558, 818, 586)],
}
PANELS = {"windows": [(570, 200, 890, 322)], "mac": [(386, 146, 508, 294), (28, 148, 148, 184)]}


def poly(points: Points, grow: int = 0) -> np.ndarray:
    m = np.zeros((H, W), np.uint8)
    cv2.fillPoly(m, [np.array(points, np.int32)], 255)
    return cv2.dilate(m, np.ones((2 * grow + 1,) * 2, np.uint8)) if grow else m


def cut(img: np.ndarray, points: Points) -> np.ndarray:
    """The person inside a rough outline: GrabCut, started from the outline."""
    h, w = img.shape[:2]
    m = np.zeros((h, w), np.uint8)
    cv2.fillPoly(m, [np.array(points, np.int32)], 255)
    x, y, bw, bh = cv2.boundingRect(cv2.dilate(m, np.ones((101, 101), np.uint8)))
    mask = np.zeros((h, w), np.uint8)
    mask[cv2.dilate(m, np.ones((29, 29), np.uint8)) > 0] = cv2.GC_PR_BGD
    mask[m > 0] = cv2.GC_PR_FGD
    mask[cv2.erode(m, np.ones((17, 17), np.uint8)) > 0] = cv2.GC_FGD
    part = mask[y : y + bh, x : x + bw].copy()
    cv2.grabCut(img[y : y + bh, x : x + bw], part, None, np.zeros((1, 65)), np.zeros((1, 65)), 5, cv2.GC_INIT_WITH_MASK)
    out = np.zeros((h, w), np.uint8)
    out[y : y + bh, x : x + bw] = np.where((part == 1) | (part == 3), 255, 0)
    out = cv2.morphologyEx(out, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    out = cv2.morphologyEx(out, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(out)
    return np.where(labels == 1 + int(np.argmax(stats[1:, 4])), 255, 0).astype(np.uint8) if count > 1 else out


def soft(mask: np.ndarray, by: float) -> np.ndarray:
    return cv2.GaussianBlur(mask, (0, 0), by)


def over(base: np.ndarray, top: np.ndarray, alpha: np.ndarray) -> np.ndarray:
    a = (alpha.astype(np.float32) / 255)[..., None]
    return (top * a + base * (1 - a)).astype(np.uint8)


def unlettered(img: np.ndarray, system: str) -> np.ndarray:
    out = img.copy()
    mask = np.zeros((H, W), np.uint8)
    for x0, y0, x1, y1 in LETTERS[system]:
        part = cv2.cvtColor(img[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY).astype(int)
        behind = cv2.medianBlur(part.astype(np.uint8), 31).astype(int)
        mask[y0:y1, x0:x1] = np.where(np.abs(part - behind) > 9, 255, 0)
    out = cv2.inpaint(out, cv2.dilate(mask, np.ones((5, 5), np.uint8)), 5, cv2.INPAINT_TELEA)
    for x0, y0, x1, y1 in PANELS[system]:
        # a plain board: each edge's colour carried across
        ramp = np.linspace(0, 1, x1 - x0)[None, :, None]
        left, right = (np.median(out[y0:y1, x : x + 4], axis=1, keepdims=True) for x in (x0, x1 - 4))
        fill = cv2.GaussianBlur((left * (1 - ramp) + right * ramp).astype(np.float32), (0, 0), 9)
        fill += np.random.default_rng(3).normal(0, 1.4, fill.shape)
        edge = np.zeros((H, W), np.uint8)
        edge[y0 + 3 : y1 - 3, x0 + 3 : x1 - 3] = 255
        layer = out.copy()
        layer[y0:y1, x0:x1] = np.clip(fill, 0, 255)
        out = over(out, layer, soft(edge, 2))
    return out


def placed(img: np.ndarray, alpha: np.ndarray, scale: float, x: float, y: float) -> tuple[np.ndarray, np.ndarray]:
    """A picture on the scene's canvas, its top left at x, y."""
    m = np.float32([[scale, 0, x], [0, scale, y]])
    how = cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC
    small = cv2.warpAffine(img, m, (W, H), flags=how, borderMode=cv2.BORDER_REPLICATE)
    return small, cv2.warpAffine(alpha, m, (W, H), flags=cv2.INTER_LINEAR)


def read(path: Path) -> np.ndarray:
    return cv2.cvtColor(np.array(Image.open(path).convert("RGB")), cv2.COLOR_RGB2BGR)


def growth_bust() -> tuple[np.ndarray, np.ndarray]:
    img = read(OLD / "meet-growth.webp")
    # the wall behind him is grey like his jacket, so his outline is drawn, and only the hair is searched for
    m = cut(img, [[82, 60], [110, 36], [150, 26], [205, 30], [240, 55], [256, 95], [245, 135], [228, 165], [222, 200], [205, 225], [200, 250], [200, 345], [112, 345], [100, 250], [98, 205], [80, 170], [70, 120]])
    m[195:] = 0
    drawn = [[96, 190], [222, 190], [206, 222], [204, 232], [246, 248], [290, 262], [308, 290], [311, 347], [1, 347], [5, 292], [22, 262], [66, 240], [94, 212]]
    cv2.fillPoly(m, [np.array(drawn, np.int32)], 255)
    m = cv2.erode(m, np.ones((3, 3), np.uint8))
    return img, m


def engineer_bust() -> tuple[np.ndarray, np.ndarray]:
    img = cv2.resize(read(OLD / "team-engineer.webp"), (630, 468), interpolation=cv2.INTER_CUBIC)
    m = cut(img, [[0, 335], [80, 300], [165, 290], [195, 250], [212, 200], [200, 150], [208, 90], [255, 32], [330, 10], [420, 40], [458, 110], [436, 180], [410, 260], [390, 305], [460, 345], [520, 420], [560, 467], [0, 467]])
    return img, cv2.erode(m, np.ones((3, 3), np.uint8))


def engineer_seated() -> tuple[np.ndarray, np.ndarray]:
    img = read(HERE / "art/engineer-source.webp")
    rough = [(340, 40), (390, 45), (420, 90), (415, 130), (390, 150), (385, 215), (390, 250), (420, 330), (470, 365), (520, 378), (600, 385), (612, 415), (540, 432), (470, 436), (230, 430), (190, 380), (175, 330), (200, 250), (255, 200), (262, 180), (290, 180), (275, 130), (265, 80)]
    return img, cut(img, [[290 + x // 2, 370 + y // 2] for x, y in rough])


def fade_below(alpha: np.ndarray, y: float, over_px: int) -> np.ndarray:
    k = np.clip((y - np.arange(H)) / over_px, 0, 1)[:, None]
    return (alpha * k).astype(np.uint8)


def cooled(img: np.ndarray, mask: np.ndarray, dark: float) -> np.ndarray:
    """The clothes inside `mask` as black cloth, skin left alone."""
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    cloth = (hsv[..., 1] > 165) & (hsv[..., 0] < 14) & (mask > 0)
    cloth &= poly([[1722, 441], [1812, 436], [1812, 475], [1722, 475]]) == 0  # his hands
    m = soft(cv2.morphologyEx(np.where(cloth, 255, 0).astype(np.uint8), cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8)), 1.2)
    grey = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)[..., None] * dark
    return over(img, np.clip(grey * np.array([1.05, 1.0, 1.0]), 0, 255).astype(np.uint8), m)


def seated(system: str, key: str, img: np.ndarray, empty: np.ndarray, person: np.ndarray) -> tuple[np.ndarray, np.ndarray, dict]:
    """The two the designs have no picture of: their colour layer, its alpha and where they turn."""
    if (system, key) == ("windows", "engineer"):
        src, m = engineer_seated()
        k = 0.98
        x, y = 1262 - 462 * k, 352 - 391 * k
        layer, alpha = placed(src, m, k, x, y)
        # his hands go behind the monitor and end at the desk's edge
        alpha[poly([[1321, 433], [1460, 418], [1460, 560], [1319, 560]]) > 0] = 0
        head = [[430, 385], [510, 385], [512, 440], [490, 472], [470, 480], [440, 474], [425, 440]]
        return layer, alpha, {"head": [[int(a * k + x), int(b * k + y)] for a, b in head], "neck": [int(456 * k + x), int(470 * k + y)], "seat": [1250, 545], "eyes": []}
    if key == "growth":
        src, m = growth_bust()
        k, x, y, low, seat = (0.36, 1571, 361, 488, [1625, 533]) if system == "windows" else (0.63, 690, 178, 396, [810, 455])
        kept = [[1560, 470], [1700, 470], [1700, 540], [1560, 540]] if system == "windows" else [[690, 335], [900, 335], [900, 470], [690, 470]]
        layer, alpha = placed(src, m, k, x, y)
        alpha = fade_below(alpha, low, 14 if system == "windows" else 44)
        head = [[70, 26], [255, 26], [262, 130], [235, 205], [205, 226], [135, 226], [95, 205], [62, 130]]
        body = cv2.bitwise_and(person, poly(kept))
        neck = [int(165 * k + x), int(220 * k + y)]
        eyes = ((143, 126), (197, 126))
    else:
        src, m = engineer_bust()
        k, x, y, low, seat = 0.43, 1660, 186, 386, [1775, 460]
        layer, alpha = placed(src, m, k, x, y)
        alpha = fade_below(alpha, low, 12)
        img = cooled(img, person, 0.62)
        body = cv2.bitwise_and(person, poly([[1640, 330], [1900, 330], [1900, 470], [1640, 470]]))
        head = [[195, 10], [330, 5], [465, 50], [462, 180], [420, 275], [360, 300], [290, 290], [215, 250], [195, 150]]
        neck = [int(290 * k + x), int(285 * k + y)]
        eyes = ()  # no blink behind his glasses
    whole = over(over(empty, img, soft(body, 0.8)), layer, soft(alpha, 0.7))
    return whole, np.maximum(body, alpha), {"head": [[int(a * k + x), int(b * k + y)] for a, b in head], "neck": neck, "seat": seat, "eyes": [[a * k + x, b * k + y] for a, b in eyes]}


def save(rgb: np.ndarray, alpha: np.ndarray, path: Path) -> list[int]:
    ys, xs = np.nonzero(alpha > 2)
    x0, x1, y0, y1 = max(0, xs.min() - 1), xs.max() + 2, max(0, ys.min() - 1), ys.max() + 2
    Image.fromarray(np.dstack([rgb[y0:y1, x0:x1, ::-1], alpha[y0:y1, x0:x1]]), "RGBA").save(path, quality=92, method=6)
    return [int(x0), int(y0), int(x1 - x0), int(y1 - y0)]


def build(system: str, people: dict[str, dict]) -> dict[str, dict]:
    out = OUT / system
    out.mkdir(parents=True, exist_ok=True)
    img = unlettered(read(HERE / f"art/office-{system}-design.webp"), system)
    masks = {key: cut(img, spec["body"]) for key, spec in people.items()}
    holes = np.zeros((H, W), np.uint8)
    for m in masks.values():
        holes = np.maximum(holes, cv2.dilate(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15))))
    small = cv2.inpaint(cv2.resize(img, (W // 2, H // 2), interpolation=cv2.INTER_AREA), cv2.resize(holes, (W // 2, H // 2), interpolation=cv2.INTER_NEAREST), 6, cv2.INPAINT_TELEA)
    empty = over(img, cv2.resize(small, (W, H), interpolation=cv2.INTER_CUBIC), soft(holes, 1.5))
    figures, seen = {}, empty.copy()
    for key, spec in people.items():
        rgb, whole, turn = (img, masks[key], spec) if "head" in spec else seated(system, key, img, empty, masks[key])
        whole = soft(whole, 0.8)
        nx, ny = turn["neck"]
        reach = max(10, round((ny - min(p[1] for p in turn["head"])) * 0.16))
        rows = np.arange(H)
        inside = soft(cv2.bitwise_and(cv2.dilate(whole, np.ones((3, 3), np.uint8)), poly(turn["head"], 3)), 0.9)
        head = (inside * np.clip((ny + reach * 0.4 - rows) / reach, 0, 1)[:, None]).astype(np.uint8)
        kept = np.clip((rows - (ny - reach * 1.5)) / (reach * 0.6), 0, 1)[:, None]
        body = (whole * (1 - soft(poly(turn["head"], 7), 1.0) / 255 * (1 - kept))).astype(np.uint8)
        eyes = turn["eyes"]
        size = eyes[1][0] - eyes[0][0] if eyes else 0.0
        skin = [np.median(rgb[int(b + size * 0.28) : int(b + size * 0.42), int(a - 3) : int(a + 4)].reshape(-1, 3), axis=0) for a, b in eyes]
        blue, green, red = (np.mean(skin, axis=0) * 0.88).astype(int) if skin else (0, 0, 0)
        figures[key] = {"body": save(rgb, body, out / f"{key}-body.webp"), "head": save(rgb, head, out / f"{key}-head.webp"), "neck": [nx, ny], "seat": turn["seat"], "eyes": [[round(a, 1), round(b, 1)] for a, b in eyes], "lid": [round(size * 0.46, 1), round(size * 0.21, 1)], "skin": [int(red), int(green), int(blue)]}
        seen = over(over(seen, rgb, body), rgb, head)
        for a, b in eyes:
            cv2.circle(seen, (round(a), round(b)), 2, (0, 255, 0), -1)
    Image.fromarray(empty[..., ::-1]).save(out / "scene.webp", quality=90, method=6)
    check = Path(tempfile.gettempdir())
    cv2.imwrite(str(check / f"office-{system}.png"), seen)
    cv2.imwrite(str(check / f"office-{system}-empty.png"), empty)
    return figures


def mark(system: str, box: tuple[int, int, int, int]) -> None:
    """The company's mark lifted off its board: bright on dark, so its light is its outline."""
    x0, y0, x1, y1 = box
    part = read(HERE / f"art/office-{system}-design.webp")[y0:y1, x0:x1].astype(np.float32)
    dark = np.median(np.concatenate([part[0], part[-1]]), axis=0)
    light = np.clip((np.abs(part - dark).max(axis=2) - 22) / 70, 0, 1)
    folder = ROOT / "public/assets/studio/company"
    folder.mkdir(exist_ok=True)
    rgba = np.dstack([part[..., ::-1], light * 255]).astype(np.uint8)
    Image.fromarray(rgba, "RGBA").save(folder / f"naxova-{system}.webp", quality=95, method=6)


def main() -> None:
    mark("windows", (582, 210, 668, 306))
    mark("mac", (396, 146, 494, 258))
    people = json.loads((HERE / "office_people.json").read_text(encoding="utf-8"))
    figures = {system: build(system, spec) for system, spec in people.items()}
    (ROOT / "src/pages/office/seats.json").write_text(json.dumps(figures) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
