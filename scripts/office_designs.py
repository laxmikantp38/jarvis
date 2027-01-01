"""Builds both offices from the owner's two designs: the picture without people, and the people.

    python scripts/office_designs.py [windows] [mac]     (both when none is named)

Reads scripts/art/office-{windows,mac}-design.webp and the outlines in scripts/office_people.json,
and writes frontend/public/assets/studio/offices/{windows,mac}/: scene.webp and <key>-{body,head}.webp,
with every place in frontend/src/pages/office/seats.json. The company's name and the people's
labels are taken out of the pictures: the app writes them live. The portraits of the engineer and
the growth officer on the other pages are cut from the Mac design too.
"""

# ruff: noqa: E501, PLR2004 - a drawing: every number is a place on the picture

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent / "frontend"
PORTRAITS = ROOT / "public/assets/studio/design"
OUT = ROOT / "public/assets/studio/offices"
W, H = 2048, 1152
Points = list[list[int]]

# The Mac's lower row moves left into line with the upper one; the globe takes the place that leaves.
LOWER = {"rows": (537, 943), "by": 243, "people": ("manager", "qa", "producer")}

# Boxes (x0, y0, x1, y1) whose lettering is lifted off the glass, and panels filled in whole.
LETTERS = {
    "windows": [(1002, 300, 1128, 348), (72, 525, 119, 578), (597, 498, 652, 545), (336, 775, 414, 848), (1456, 690, 1542, 745), (580, 862, 611, 898), (1258, 296, 1478, 338)],
    "mac": [(410, 476, 508, 524), (576, 238, 666, 272), (626, 580, 742, 632), (1303, 642, 1360, 664), (1688, 608, 1782, 656), (436, 444, 470, 482), (536, 150, 572, 184), (1044, 150, 1078, 184), (1548, 150, 1582, 184), (800, 558, 818, 586)],
}
PANELS = {"windows": [(570, 200, 890, 322)], "mac": [(386, 146, 508, 294), (28, 148, 148, 184)]}


# The painted buttons, filled in: the live ones float in front while the room leans behind them.
BAR = {"windows": (744, 964, 1304, 1058), "mac": (722, 940, 1322, 1032)}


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
    mask[cv2.dilate(m, np.ones((13, 13), np.uint8)) > 0] = cv2.GC_PR_BGD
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
    x0, y0, x1, y1 = BAR[system]
    mask[y0:y1, x0:x1] = 255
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


def read(path: Path) -> np.ndarray:
    return cv2.cvtColor(np.array(Image.open(path).convert("RGB")), cv2.COLOR_RGB2BGR)


def save(rgb: np.ndarray, alpha: np.ndarray, path: Path) -> list[int]:
    ys, xs = np.nonzero(alpha > 2)
    x0, x1, y0, y1 = max(0, xs.min() - 1), xs.max() + 2, max(0, ys.min() - 1), ys.max() + 2
    Image.fromarray(np.dstack([rgb[y0:y1, x0:x1, ::-1], alpha[y0:y1, x0:x1]]), "RGBA").save(path, quality=92, method=6)
    return [int(x0), int(y0), int(x1 - x0), int(y1 - y0)]


def build(system: str, people: dict[str, dict]) -> dict[str, dict]:
    img = unlettered(read(HERE / f"art/office-{system}-design.webp"), system)
    return figures_of(system, img, {key: cut(img, spec["body"]) for key, spec in people.items()}, people)


def figures_of(system: str, img: np.ndarray, masks: dict[str, np.ndarray], people: dict[str, dict]) -> dict[str, dict]:
    """The room without its people, and each person's pictures; "calm" is somebody in one piece."""
    out = OUT / system
    out.mkdir(parents=True, exist_ok=True)
    holes = np.zeros((H, W), np.uint8)
    for m in masks.values():
        holes = np.maximum(holes, cv2.dilate(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15))))
    small = cv2.inpaint(cv2.resize(img, (W // 2, H // 2), interpolation=cv2.INTER_AREA), cv2.resize(holes, (W // 2, H // 2), interpolation=cv2.INTER_NEAREST), 6, cv2.INPAINT_TELEA)
    empty = over(img, cv2.resize(small, (W, H), interpolation=cv2.INTER_CUBIC), soft(holes, 1.5))
    figures, seen = {}, empty.copy()
    for key, spec in people.items():
        rgb, whole, turn = img, masks[key], spec
        whole = soft(whole, 0.8)
        if turn.get("calm"):
            figures[key] = {"body": save(rgb, whole, out / f"{key}-body.webp"), **{k: turn[k] for k in ("head", "neck", "seat", "eyes", "lid", "skin", "calm")}}
            seen = over(seen, rgb, whole)
            continue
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


def in_line(path: Path, figures: dict[str, dict]) -> None:
    """The Mac's lower cabins, moved left as one, with their people."""
    (y0, y1), by = LOWER["rows"], LOWER["by"]
    img = read(path)
    row = img[y0:y1].copy()
    img[y0:y1, : W - by] = row[:, by:]
    Image.fromarray(img[..., ::-1]).save(path, quality=90, method=6)
    for key in LOWER["people"]:
        f = figures[key]
        for place in (f["body"], f["head"], f["neck"], f["seat"], *f["eyes"]):
            place[0] = round(place[0] - by, 1)


def globe() -> None:
    """The assistant's globe on its platform, lifted out of the first office: its light is its outline."""
    x0, y0, w, h = 600, 230, 490, 500
    part = read(PORTRAITS / "office-scene-v2.webp")[y0 : y0 + h, x0 : x0 + w].astype(np.float32)
    shape = np.zeros((h, w), np.uint8)
    cv2.circle(shape, (243, 204), 170, 255, -1)
    glass = soft(shape, 3) / 255
    cv2.ellipse(shape, (245, 425), (212, 62), 0, 0, 360, 255, -1)
    cv2.fillPoly(shape, [np.array([(150, 340), (336, 340), (375, 420), (110, 420)], np.int32)], 255)
    light = np.clip(part.max(axis=2) / 150, 0, 1)
    alpha = soft(shape, 5) / 255 * np.maximum(light, 0.62 * glass) * 255
    Image.fromarray(np.dstack([part[..., ::-1], alpha]).astype(np.uint8), "RGBA").save(OUT / "globe.webp", quality=92, method=6)


def mark(system: str, art: str, box: tuple[int, int, int, int]) -> None:
    """The company's mark lifted off its board: bright on dark, so its light is its outline."""
    x0, y0, x1, y1 = box
    part = read(HERE / f"art/{art}.webp")[y0:y1, x0:x1].astype(np.float32)
    dark = np.median(np.concatenate([part[0], part[-1]]), axis=0)
    light = np.clip((np.abs(part - dark).max(axis=2) - 22) / 70, 0, 1)
    folder = ROOT / "public/assets/studio/company"
    folder.mkdir(exist_ok=True)
    rgba = np.dstack([part[..., ::-1], light * 255]).astype(np.uint8)
    Image.fromarray(rgba, "RGBA").save(folder / f"naxova-{system}.webp", quality=95, method=6)


def portraits() -> None:
    """The three sizes the other pages show, from the member's cabin in the Mac design."""
    img = Image.open(HERE / "art/office-mac-design.webp").convert("RGB")
    for key, x in (("engineer", 1270), ("growth", 1780)):
        for kind, box, size in (
            ("team", (x - 180, 166, x + 180, 433), (630, 468)),
            ("meet", (x - 95, 172, x + 95, 384), (312, 348)),
            ("office", (x - 80, 176, x + 80, 336), (320, 320)),
        ):
            img.resize(size, Image.Resampling.LANCZOS, box=box).save(PORTRAITS / f"{kind}-{key}.webp", quality=90, method=6)


def main() -> None:
    mark("windows", "office-windows-new", (48, 5, 122, 81))
    mark("mac", "office-mac-design", (396, 146, 494, 258))
    portraits()
    people = json.loads((HERE / "office_people.json").read_text(encoding="utf-8"))
    seats = ROOT / "src/pages/office/seats.json"
    wanted = sys.argv[1:] or list(people)
    if "windows" in wanted:
        import office_windows  # noqa: PLC0415 - it builds on this file

        office_windows.main()
        wanted.remove("windows")
    figures = {**json.loads(seats.read_text(encoding="utf-8")), **{system: build(system, people[system]) for system in wanted}}
    if "mac" in wanted:
        in_line(OUT / "mac/scene.webp", figures["mac"])
    globe()
    seats.write_text(json.dumps(figures) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
