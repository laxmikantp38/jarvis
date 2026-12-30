"""The assistant at her desk, lifted from her own picture and set into the Windows office's design.

`scripts/art/assistant-desk.webp` is that picture with only what goes into the office left in it: her,
the chair, the laptop, the mug and the phone (`python scripts/office_assistant.py <picture>` makes it).
`scripts/office_designs.py` puts it where the design has somebody else, then cuts everybody out as usual.
"""

# ruff: noqa: E501, PLR2004 - a drawing: every number is a place on the picture

from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

LAYER = Path(__file__).resolve().parent / "art/assistant-desk.webp"
DESIGN = Path(__file__).resolve().parent.parent / "frontend/public/assets/studio/design"
PORTRAITS = {"team": ((192, 22, 500, 251), (315, 234)), "meet": ((254, 24, 454, 247), (156, 174)), "office": ((246, 24, 456, 234), (160, 160))}
"""Her face on the other pages: the part of the picture, and the size each page uses."""
SCALE, LEFT, TOP = 0.6, 119, 331
"""Where the picture's corner falls in the design (2048 x 1152), and how large it is there."""

# Outlines in the picture's own pixels.
PERSON = [[345, 37], [385, 45], [410, 65], [430, 95], [445, 130], [453, 160], [445, 195], [462, 225], [471, 250], [478, 290], [492, 330], [500, 366], [484, 372], [492, 400], [505, 420], [535, 435], [560, 432], [578, 424], [584, 432], [576, 470], [560, 482], [520, 482], [440, 488], [280, 486], [262, 450], [240, 440], [222, 415], [198, 360], [187, 330], [190, 290], [200, 255], [215, 242], [235, 238], [250, 210], [258, 180], [262, 140], [275, 100], [295, 70], [320, 45]]
CHAIR = [[262, 164], [150, 166], [132, 180], [125, 215], [127, 255], [142, 272], [135, 288], [104, 298], [92, 320], [96, 370], [101, 408], [160, 412], [166, 482], [280, 486], [262, 450], [198, 360], [187, 330], [200, 255], [235, 238]]
SCREEN = [[623, 319], [634, 316], [806, 308], [814, 312], [812, 322], [758, 478], [752, 488], [568, 513], [566, 508], [620, 326]]
BASE = [[427, 485], [432, 481], [520, 474], [580, 470], [600, 480], [580, 512], [566, 513], [530, 508], [428, 490]]
MUG = [[226, 446], [240, 443], [268, 443], [281, 446], [281, 508], [276, 514], [232, 514], [226, 508], [225, 502], [212, 498], [204, 484], [204, 468], [210, 458], [225, 455]]
PHONE = [[305, 496], [350, 490], [406, 502], [406, 510], [362, 515], [305, 500]]
HEAD = [[345, 28], [400, 40], [452, 105], [464, 165], [444, 206], [400, 213], [352, 217], [300, 208], [250, 200], [258, 140], [288, 66]]
NECK, SEAT, EYES = (345, 218), (345, 490), ((341, 138.5), (386, 146))
MUG_MARK = (234, 463, 275, 498)
NECKLINE = [[311, 296], [330, 300], [352, 303], [375, 303], [395, 299], [408, 294]]
"""The top closes here; below it is cloth."""
OPEN_BELOW = [[440, 325], [440, 345], [425, 368], [404, 392], [392, 382], [372, 352], [345, 332], [311, 312]]


def shape(size: tuple[int, int], points: list[list[int]]) -> np.ndarray:
    big = np.zeros((size[0] * 4, size[1] * 4), np.uint8)
    cv2.fillPoly(big, [np.array(points, np.int32) * 4], 255)
    return cv2.resize(big, (size[1], size[0]), interpolation=cv2.INTER_AREA)


def dressed(img: np.ndarray) -> np.ndarray:
    """The black top, closed up to the necklace: cloth in its own colour, with its own soft light."""
    h, w = img.shape[:2]
    where = shape((h, w), [*NECKLINE, *OPEN_BELOW])
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    skin = ((hsv[..., 2] > 62) & ((hsv[..., 0] < 25) | (hsv[..., 0] > 165))).astype(np.uint8) * 255
    skin = cv2.dilate(skin, np.ones((5, 5), np.uint8))  # the hair in front stays in front
    alpha = cv2.GaussianBlur(cv2.min(where, skin), (0, 0), 0.8)
    rows, cols = np.mgrid[0:h, 0:w].astype(np.float32)
    light = 9 * np.exp(-(((cols - 350) / 34) ** 2 + ((rows - 345) / 40) ** 2)) + 6 * np.exp(-(((cols - 418) / 20) ** 2 + ((rows - 345) / 34) ** 2))
    fold = 2.2 * np.sin((cols * 0.35 + rows) / 9)
    grain = cv2.GaussianBlur(np.random.default_rng(5).normal(0, 3, (h, w)).astype(np.float32), (0, 0), 0.7)
    cloth = np.array([24, 20, 21], np.float32) + (light + fold + grain)[..., None]
    a = alpha[..., None].astype(np.float32) / 255
    out = img * (1 - a) + cloth * a
    edge = np.zeros((h, w), np.uint8)
    cv2.polylines(edge, [np.array(NECKLINE, np.int32)], False, 255, 1, cv2.LINE_AA)
    hem = cv2.GaussianBlur(cv2.min(edge, skin), (0, 0), 0.6)[..., None].astype(np.float32) / 255
    return np.clip(out + hem * 26, 0, 255).astype(np.uint8)


def person(img: np.ndarray) -> np.ndarray:
    """Her outline: GrabCut from the drawn one, so the hair keeps its own edge."""
    rough = np.zeros(img.shape[:2], np.uint8)
    cv2.fillPoly(rough, [np.array(PERSON, np.int32)], 255)
    mask = np.full(img.shape[:2], cv2.GC_BGD, np.uint8)
    mask[cv2.dilate(rough, np.ones((15, 15), np.uint8)) > 0] = cv2.GC_PR_BGD
    mask[rough > 0] = cv2.GC_PR_FGD
    mask[cv2.erode(rough, np.ones((15, 15), np.uint8)) > 0] = cv2.GC_FGD
    cv2.grabCut(img, mask, None, np.zeros((1, 65)), np.zeros((1, 65)), 6, cv2.GC_INIT_WITH_MASK)
    found = np.where((mask == 1) | (mask == 3), 255, 0).astype(np.uint8)
    found = cv2.morphologyEx(found, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    return cv2.GaussianBlur(found, (0, 0), 0.8)


def lift(picture: Path) -> None:
    img = cv2.cvtColor(np.array(Image.open(picture).convert("RGB")), cv2.COLOR_RGB2BGR)
    size = img.shape[:2]
    whole = person(img)
    for part in (CHAIR, SCREEN, BASE, MUG, PHONE):
        whole = cv2.max(whole, shape(size, part))
    out = dressed(img)
    x0, y0, x1, y1 = MUG_MARK  # a plain mug: the company's name is never in a picture
    mark = np.zeros(size, np.uint8)
    mark[y0:y1, x0:x1] = 255
    out = cv2.inpaint(out, mark, 5, cv2.INPAINT_TELEA)
    face = Image.fromarray(out[..., ::-1])
    for kind, (box, size) in PORTRAITS.items():
        face.resize(size, Image.Resampling.LANCZOS, box=box).save(DESIGN / f"{kind}-assistant.webp", quality=92, method=6)
    LAYER.parent.mkdir(exist_ok=True)
    Image.fromarray(np.dstack([out[..., ::-1], whole]), "RGBA").save(LAYER, quality=95, method=6)


def placed_at(x: float, y: float) -> tuple[float, float]:
    return x * SCALE + LEFT, y * SCALE + TOP


def spec() -> dict[str, list]:
    """Her places in the design, as scripts/office_people.json gives everybody else's."""
    whole = [[round(v) for v in placed_at(*p)] for p in HEAD]
    return {"head": whole, "neck": [round(v) for v in placed_at(*NECK)], "seat": [round(v) for v in placed_at(*SEAT)], "eyes": [list(placed_at(*e)) for e in EYES]}


def outline() -> np.ndarray:
    """Only her, as she moves: the laptop's screen and the mug stand in front and stay in the room."""
    layer = np.array(Image.open(LAYER).convert("RGBA"))
    size = layer.shape[:2]
    alpha = cv2.min(person(layer[..., 2::-1].copy()), layer[..., 3])
    for part in (SCREEN, MUG):
        alpha = cv2.min(alpha, 255 - cv2.dilate(shape(size, part), np.ones((3, 3), np.uint8)))
    move = np.array([[SCALE, 0, LEFT], [0, SCALE, TOP]], np.float32)
    small = cv2.warpAffine(cv2.GaussianBlur(alpha, (0, 0), 0.45), move, (2048, 1152), flags=cv2.INTER_LINEAR)
    return np.where(small > 110, 255, 0).astype(np.uint8)


def seated(design: np.ndarray, before: np.ndarray) -> np.ndarray:
    """The design with her in it; `before` is the mask of whoever sat there."""
    layer = np.array(Image.open(LAYER).convert("RGBA")).astype(np.float32)
    move = np.array([[SCALE, 0, LEFT], [0, SCALE, TOP]], np.float32)
    h, w = design.shape[:2]
    a = layer[..., 3:] / 255
    small = cv2.GaussianBlur(np.dstack([layer[..., 2::-1] * a, a]), (0, 0), 0.45)
    placed = cv2.warpAffine(small, move, (w, h), flags=cv2.INTER_LINEAR)
    hole = cv2.dilate(before, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15)))
    empty = cv2.inpaint(design, hole, 6, cv2.INPAINT_TELEA)
    return np.clip(placed[..., :3] + empty * (1 - placed[..., 3:]), 0, 255).astype(np.uint8)


if __name__ == "__main__":
    lift(Path(sys.argv[1]))
