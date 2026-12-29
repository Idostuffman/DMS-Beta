"""Templates for the game's pictures, like a printer's: one white page with a field for every picture, thin coloured lines and a legend."""

from __future__ import annotations

import math
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Callable, NamedTuple

import numpy as np
from PIL import Image, ImageDraw, ImageFont

VERSION = 1
PAGE, INK, TEXT, NAME = (255, 255, 255), (40, 42, 48), (105, 108, 115), (150, 152, 158)
CUT, SPILL, SHAPE, REACH, MIDDLE = (236, 64, 160), (92, 176, 240), (70, 185, 100), (245, 150, 50), (165, 165, 165)
EDGE, TOP, GAP, NOTES, LEGEND, OVER = 150, 270, 140, 360, 690, 24
CELL, STRIP = 12, (24, 24)
FAINT = 130
HERO = 15
CROPPED = "This template was cropped or its strip was changed, so its fields can't be found.\nUndo that in the paint program and save the whole page."


class Kind(NamedTuple):
    name: str
    scale: int
    shape: tuple[tuple[float, float, float], ...]
    reach: tuple[float, float, float, float]
    notes: tuple[str, ...]


_BUST = ((.44, .60, .13), (.30, .72, .21), (.25, .79, .29), (.23, .81, .37), (.23, .81, .45), (.26, .77, .53), (.28, .75, .61), (.25, .75, .69), (.20, .79, .77),
         (.12, .86, .85), (.06, .94, .92), (0, 1, 1))
_HEAD = ((.40, .60, .07), (.28, .76, .15), (.22, .82, .23), (.16, .86, .31), (.14, .87, .39), (.14, .87, .47), (.17, .85, .55), (.18, .83, .63), (.22, .81, .71),
         (.26, .77, .79), (.34, .69, .87), (.43, .55, .95))
_CARD = ("See-through background, no outline", "Head and shoulders, down to the lower edge")


KINDS = {
    0: Kind("Picture", 0, (), (0, 0, 1, 1), ()),
    1: Kind("Hero card", 4, _BUST, (0, 23 / 380, 1, 1), _CARD),
    2: Kind("Hero card, low health", 4, _BUST, (0, 25 / 380, 1, 1), (*_CARD, "The same hero, hurt")),
    3: Kind("Hero card, winning", 4, _BUST, (0, 16 / 380, 1, 1), (*_CARD, "The same hero, triumphant")),
    4: Kind("Minimap icon", 16, _HEAD, (2 / 50, 0, 48 / 50, 1), ("See-through background", "Black outline, about 2 pixels in the game", "Only the head, few and large shapes")),
    5: Kind("Small icon", 8, _HEAD, (8 / 128, 1 / 128, 120 / 128, 127 / 128), ("See-through background", "Black outline, about 4 pixels in the game", "Only the head, maybe a collar")),
    6: Kind("Tall portrait", 6, ((.45, .62, .06), (.25, .80, .15), (.16, .88, .24), (.15, .86, .33), (.18, .86, .42), (.22, .82, .50), (.19, .82, .58), (.12, .80, .66),
                                 (.03, .90, .75), (0, 1, .83), (0, 1, 1)), (0, 0, 1, 1), ("Background painted or see-through", "Close to the face, up to all four edges")),
    7: Kind("Weapon picture", 3, ((.24, .42, .21), (.16, .58, .27), (.15, .66, .33), (.15, .71, .38), (.17, .75, .43), (.25, .78, .49), (.37, .83, .54), (.42, .87, .59),
                                  (.47, .89, .65), (.53, .90, .70), (.68, .91, .75), (.80, .89, .80)), (35 / 600, 25 / 300, 1, 1),
            ("See-through background, no outline", "From the side, barrel to the left")),
}
_ENDINGS = {"card_critical": 2, "card_gloat": 3, "card": 1, "vertical": 6, "mm": 4, "sm": 5, "gun": 7}


def kind_of(path: str) -> int:
    """Which kind of hero picture a file of the game is; 0 for all others."""
    if not path.startswith("panorama/images/heroes/"):
        return 0
    stem = re.sub(r"_(psd|png|tga|svg|jpg)$", "", path.rsplit("/", 1)[1].split(".")[0])
    return 7 if "/heroes/guns/" in path else next((n for end, n in _ENDINGS.items() if stem.endswith("_" + end)), 0)


class Tag(NamedTuple):
    kind: int
    w: int
    h: int
    scale: int


class Field(NamedTuple):
    kind: int
    w: int
    h: int
    scale: int
    x: int
    y: int

    @property
    def size(self) -> tuple[int, int]:
        return self.w * self.scale, self.h * self.scale

    @property
    def box(self) -> tuple[int, int, int, int]:
        return self.x, self.y, self.x + self.size[0], self.y + self.size[1]


ALL = Tag(HERO, 1, 1, 1)
_ROWS = (((1, 280, 380, 3), (2, 280, 380, 3), (3, 280, 380, 3), (6, 120, 200, 5)), ((7, 600, 300, 2), (5, 128, 128, 6), (4, 50, 50, 12)))


def tag_for(kind: int, w: int, h: int) -> Tag:
    return Tag(kind, w, h, KINDS[kind].scale or max(1, min(16, round(1200 / max(w, h)))))


def fields(tag: Tag) -> list[Field]:
    if tag.kind != HERO:
        return [Field(*tag, EDGE, TOP)]
    out, y = [], TOP
    for line in _ROWS:
        x = EDGE
        for kind, w, h, scale in line:
            out.append(Field(kind, w, h, scale, x, y))
            x += w * scale + GAP
        y += max(h * scale for _k, _w, h, scale in line) + NOTES
    return out


def _legend_at(tag: Tag) -> tuple[int, int]:
    f = fields(tag)[-1]
    return f.x + max(f.size[0], 480) + GAP - 20, f.y


def sheet_size(tag: Tag) -> tuple[int, int]:
    all_, (x, y) = fields(tag), _legend_at(tag)
    return max(x + LEGEND, *(f.box[2] for f in all_)) + EDGE - 60, max(y + 960, *(f.box[3] + NOTES for f in all_)) + 30


def _bits(tag: Tag) -> list[int]:
    n = 0
    for value, size in ((0b1011, 4), (VERSION, 3), (tag.kind, 4), (tag.w, 13), (tag.h, 13), (tag.scale, 5)):
        n = n << size | value
    return [int(b) for b in f"{n:042b}{n % 251:08b}"]


CELLS = 50


def _tag(im: Image.Image, k: float) -> Tag | None:
    """What the strip says on a sheet that was saved `k` times as large as it was made."""
    half = max(1, round(CELL * k / 5))
    at = [(int((STRIP[0] + (i + .5) * CELL) * k), int((STRIP[1] + CELL) * k)) for i in range(CELLS)]
    if at[-1][0] + half >= im.width or at[0][1] + half >= im.height:
        return None
    a = np.asarray(im.crop((0, 0, at[-1][0] + half + 1, at[0][1] + half + 1)).convert("L"), np.float32)
    v = [a[y - half:y + half + 1, x - half:x + half + 1].mean() for x, y in at]
    if any(70 < x < 185 for x in v):
        return None
    n = int("".join("1" if x > 127 else "0" for x in v), 2)
    n, check = n >> 8, n & 255
    if n % 251 != check or n >> 38 != 0b1011 or n >> 35 & 7 != VERSION:
        return None
    tag = Tag(n >> 31 & 15, n >> 18 & 8191, n >> 5 & 8191, n & 31)
    if tag.kind not in (*KINDS, HERO) or not (tag.w and tag.h and tag.scale):
        return None
    return tag


def _fits(im: Image.Image, tag: Tag, k: float) -> bool:
    """The page is whole: nothing was cut off or added."""
    w, h = sheet_size(tag)
    if k == 1:
        return im.size == (w, h)
    return abs(im.width / w / k - 1) <= .012 and abs(im.height - h * im.width / w) <= 1.5


def _strip(im: Image.Image, whole: bool = False) -> Tag | None:
    if im.width < CELLS * 4 or im.height < 60:
        return None
    if (tag := _tag(im, 1)) and (not whole or _fits(im, tag, 1)):
        return tag
    corner = np.asarray(im.crop((0, 0, 6, 6)).convert("RGB"), np.int16)
    if np.abs(corner - PAGE).max() > 24:
        return None
    return next((t for k in map(float, np.geomspace(.3, 3, 500)) if (t := _tag(im, k)) and (not whole or _fits(im, t, k))), None)


def read(im: Image.Image) -> Tag | None:
    """What this picture is a template for; None for any other picture."""
    return _strip(im, whole=True)


def is_one(file: str | Path) -> bool:
    """A template, also one that was cropped or lost its strip."""
    try:
        with Image.open(file) as im:
            im = im.convert("RGBA")
            return read(im) is not None or bool(trouble(im))
    except (OSError, ValueError, SyntaxError):
        return False


def _outline(kind: Kind, w: int, h: int) -> list[tuple[float, float]]:
    pts = [(r[0] * w, r[2] * h) for r in reversed(kind.shape)] + [(r[1] * w, r[2] * h) for r in kind.shape]
    for _ in range(3):
        pts = [p for a, b in zip(pts, [*pts[1:], pts[0]]) for p in ((a[0] * .75 + b[0] * .25, a[1] * .75 + b[1] * .25), (a[0] * .25 + b[0] * .75, a[1] * .25 + b[1] * .75))]
    return pts


def _dashed(d: ImageDraw.ImageDraw, x0: float, y0: float, x1: float, y1: float, color: tuple[int, ...], step: int, wide: int) -> None:
    n = max(1, int(math.hypot(x1 - x0, y1 - y0) / step))
    for i in range(0, n, 2):
        a, b = i / n, min(1, (i + 1) / n)
        d.line((round(x0 + (x1 - x0) * a), round(y0 + (y1 - y0) * a), round(x0 + (x1 - x0) * b), round(y0 + (y1 - y0) * b)), color, wide)


@lru_cache(maxsize=24)
def _inside(kind: int, gw: int, gh: int, w: int, h: int, words: bool = True) -> Image.Image:
    """What is printed inside a field. `cut` compares with exactly this picture, so its letters are Pillow's own and not a font of this PC."""
    k, im = KINDS[kind], Image.new("RGBA", (w, h))
    d = ImageDraw.Draw(im)
    _dashed(d, w / 2, 0, w / 2, h, (*MIDDLE, FAINT), 10, 2)
    _dashed(d, 0, h / 2, w, h / 2, (*MIDDLE, FAINT), 10, 2)
    for x in {k.reach[0], k.reach[2]} - {0, 1}:
        _dashed(d, x * w, 0, x * w, h, (*REACH, FAINT), 20, 2)
    for y in {k.reach[1], k.reach[3]} - {0, 1}:
        _dashed(d, 0, y * h, w, y * h, (*REACH, FAINT), 20, 2)
    if k.shape:
        pts = [(round(x), round(y)) for x, y in _outline(k, w, h)]
        d.line([*pts, pts[0]], (*SHAPE, FAINT), 3)
    if words and w >= 300 and h >= 160:
        big, small = ImageFont.load_default(min(54, max(22, w // 17))), ImageFont.load_default(min(36, max(18, w // 26)))
        y = h * .5 + 24
        for line, font in [*((x.strip().upper(), big) for x in k.name.split(",")), (f"{gw} x {gh} PIXELS", small)]:
            d.text((w / 2, y), line, (*NAME, FAINT + 60), font, anchor="ma")
            y += font.size * 1.25
    return im


def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    folder = Path(os.environ.get("SystemRoot", "C:/Windows")) / "Fonts"
    for name in ("segoeuib.ttf", "arialbd.ttf") if bold else ("segoeui.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(str(folder / name), size)
        except OSError:
            pass
    return ImageFont.load_default(size)


def _wrapped(d: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, width: int) -> list[str]:
    lines = [""]
    for word in text.split():
        more = f"{lines[-1]} {word}".strip()
        if not lines[-1] or d.textlength(more, font) <= width:
            lines[-1] = more
        else:
            lines.append(word)
    return lines


def _notes(f: Field, real: tuple[int, int]) -> list[str]:
    k, s = KINDS[f.kind], f.scale
    out = [f"Paint at {f.size[0]} × {f.size[1]} pixels" + (f" ({s} × game size)" if s > 1 else "")]
    if real != (f.w, f.h):
        out.append(f"This one is {real[0]} × {real[1]} in the game and gets fitted")
    out += k.notes
    if 0 < k.reach[1] < 1 and (y := round(k.reach[1] * f.h)) > 1:
        out.append(f"Highest point usually {y} pixels below the top ({y * s} here)")
    return out


def _field(im: Image.Image, d: ImageDraw.ImageDraw, f: Field, old: Image.Image | None) -> None:
    x0, y0, x1, y1 = f.box
    d.rectangle((x0 - OVER, y0 - OVER, x1 + OVER - 1, y1 + OVER - 1), outline=SPILL, width=2)
    d.rectangle((x0 - 3, y0 - 3, x1 + 2, y1 + 2), outline=CUT, width=3)
    for x, dx in ((x0 - 1, -1), (x1, 1)):
        for y, dy in ((y0 - 1, -1), (y1, 1)):
            d.line((x + dx * (OVER + 6), y, x + dx * (OVER + 34), y), TEXT, 2)
            d.line((x, y + dy * (OVER + 6), x, y + dy * (OVER + 34)), TEXT, 2)
    text = _font(24)
    wide, high = (f"{f.w} pixels wide", f"{f.h} pixels high") if min(f.size) >= 260 else (str(f.w), str(f.h))
    d.text(((x0 + x1) // 2, y0 - OVER - 14), wide, TEXT, text, anchor="ms")
    side = Image.new("RGBA", (260, 34), (*PAGE, 255))
    ImageDraw.Draw(side).text((130, 17), high, TEXT, text, anchor="mm")
    side = side.crop((130 - (n := int(d.textlength(high, text)) // 2 + 4), 0, 130 + n, 34)).rotate(90, expand=True)
    im.paste(side, (x0 - OVER - 44, (y0 + y1 - side.height) // 2))
    im.paste(_inside(f.kind, f.w, f.h, *f.size), (x0, y0))
    x, y = x0, y1 + OVER + 46
    if old is not None:
        k = min(200 / old.width, 150 / old.height)
        small = old.convert("RGBA").resize((max(1, round(old.width * k)), max(1, round(old.height * k))), Image.Resampling.LANCZOS)
        back = Image.new("RGBA", small.size, (226, 228, 232, 255))
        back.alpha_composite(small)
        im.paste(back, (x, y))
        d.text((x, y + small.height + 4), "In the game now", TEXT, _font(18))
        x += max(small.width, 140) + 22
    for note in _notes(f, old.size if old is not None else (f.w, f.h)):
        for line in _wrapped(d, note, text, max(f.size[0], 480) - (x - x0)):
            d.text((x, y), line, TEXT, text)
            y += 29
        y += 3


def sheet(tag: Tag, of: str = "", old: Callable[[int], Image.Image | None] = lambda _kind: None, name: str = "") -> Image.Image:
    """The template. `of`: whose pictures; `old` gives the game's own picture of a kind."""
    im = Image.new("RGBA", sheet_size(tag), (*PAGE, 255))
    d = ImageDraw.Draw(im)
    for i, b in enumerate(_bits(tag)):
        x = STRIP[0] + i * CELL
        d.rectangle((x, STRIP[1], x + CELL - 1, STRIP[1] + 2 * CELL - 1), PAGE if b else (0, 0, 0))
    d.rectangle((STRIP[0] - 2, STRIP[1] - 2, STRIP[0] + CELLS * CELL + 1, STRIP[1] + 2 * CELL + 1), outline=(0, 0, 0), width=2)
    d.text((STRIP[0] + CELLS * CELL + 16, STRIP[1] - 1), "Leave this strip as it is", TEXT, _font(18))
    title = "all pictures" if tag.kind == HERO else (name or KINDS[tag.kind].name)
    title, high = f"{of}: {title}" if of else title, 60
    while high > 16 and d.textlength(title, _font(high, True)) > im.width - 2 * EDGE:
        high -= 2
    d.text((EDGE, 78), title, INK, _font(high, True))
    for f in fields(tag):
        _field(im, d, f, old(f.kind))

    x, y = _legend_at(tag)
    wide, text, strong = LEGEND - 60, _font(25), _font(25, True)
    left, top = x, y
    x, y = x + 28, y + 22
    d.text((x + wide // 2, y), "LEGEND", INK, _font(30, True), anchor="ma")
    y += 58
    kinds = [KINDS[f.kind] for f in fields(tag)]
    rows = [(CUT, False, "Cut line. The picture ends here, this is its largest size."), (SPILL, False, "You may paint over the cut line up to here. It is cut off cleanly.")]
    rows += [(SHAPE, False, "What most of the game's pictures fill. Keep the face in it.")] if any(k.shape for k in kinds) else []
    rows += [(REACH, True, "How far a typical one reaches, for example hair and horns.")] if any(0 < v < 1 for k in kinds for v in k.reach) else []
    for color, dashes, words in [*rows, (MIDDLE, True, "Middle")]:
        if dashes:
            _dashed(d, x, y + 17, x + 70, y + 17, color, 10, 4)
        else:
            d.line((x, y + 17, x + 70, y + 17), color, 4)
        for line in _wrapped(d, words, text, wide - 90):
            d.text((x + 90, y), line, TEXT, text)
            y += 31
        y += 7
    y += 12
    d.line((x, y, x + wide, y), NAME, 1)
    y += 16
    steps = ["Paint inside the fields, over the lines or on a new layer above them. Leave the template's own layer visible." + (" Fields you leave empty stay as they are in the game." if tag.kind == HERO else ""),
             "Save as PNG with transparency, in the size of this whole page.",
             "In the studio, open Pictures and press Replace, or drop the file on the window. It cuts out the fields. Lines, words and all white around them are left away."]
    for i, words in enumerate(steps, 1):
        d.text((x, y), f"{i}.", INK, strong)
        for line in _wrapped(d, words, text, wide - 36):
            d.text((x + 36, y), line, TEXT, text)
            y += 31
        y += 7
    y += 5
    for line in _wrapped(d, "Lines that are thinner than one pixel in the game get lost." + (
            " In a field at 3 × game size that is 3 pixels." if tag.kind == HERO else f" That is {tag.scale} pixels here." if tag.scale > 1 else ""), text, wide):
        d.text((x, y), line, TEXT, text)
        y += 31
    d.rectangle((left, top, left + LEGEND, y + 18), outline=TEXT, width=2)
    return im


def _share(x: np.ndarray, r: int) -> np.ndarray:
    """How many of the pixels within `r` are set, for every pixel."""
    s = np.pad(x.astype(np.int32), ((r + 1, r), (r + 1, r))).cumsum(0).cumsum(1)
    n = 2 * r + 1
    return s[n:, n:] - s[:-n, n:] - s[n:, :-n] + s[:-n, :-n]


@lru_cache(maxsize=16)
def _resaved(f: Field, kx: float, ky: float) -> Image.Image:
    """`_inside` after the page was saved `kx`, `ky` times as large and brought back to its size: blurred in the same way."""
    (w, h), far = f.size, math.ceil(16 / min(kx, ky, 1))
    im = Image.new("RGBA", (w + 2 * far, h + 2 * far), (*PAGE, 255))
    ImageDraw.Draw(im).rectangle((far - 3, far - 3, far + w + 2, far + h + 2), outline=CUT, width=3)
    im.paste(_inside(f.kind, f.w, f.h, w, h), (far, far))
    x, y = f.x - far, f.y - far
    x0, y0, x1, y1 = math.ceil(x * kx), math.ceil(y * ky), math.floor((x + im.width) * kx), math.floor((y + im.height) * ky)
    im = im.resize((x1 - x0, y1 - y0), Image.Resampling.LANCZOS, (max(0, x0 / kx - x), max(0, y0 / ky - y), min(im.width, x1 / kx - x), min(im.height, y1 / ky - y)))
    return im.resize((w, h), Image.Resampling.LANCZOS, (f.x * kx - x0, f.y * ky - y0, (f.x + w) * kx - x0, (f.y + h) * ky - y0))


def _flat(im: Image.Image) -> bool:
    """The program that saved it knows no transparency and put white behind everything."""
    return "A" not in im.getbands() or im.getchannel("A").getextrema()[0] == 255


def _shows(a: np.ndarray, lines: np.ndarray) -> bool:
    """Some of the print still lies open on white in this field. If not, art covers all of it and there is nothing to remove."""
    ink, bright = lines[..., 3:] / 255.0, a[..., :3].min(-1)
    strong = lines[..., 3] > 100
    hit = strong & (np.abs(a[..., :3] - (lines[..., :3] * ink + 255 * (1 - ink))).max(-1) <= 40) & (bright < 240)
    beside = lines[..., 3] == 0
    hit &= _share(beside & (bright >= 240), 4) >= .95 * np.maximum(_share(beside, 4), 1)
    return hit.sum() >= .01 * strong.sum()


def cut(im: Image.Image, kind: int = 0, tag: Tag | None = None) -> Image.Image:
    """Only what was painted in the field for this kind of picture. Pictures that are no template come back as they are."""
    tag = tag or read(im)
    if not tag:
        return im
    size, flat = sheet_size(tag), _flat(im)
    f = next((f for f in fields(tag) if f.kind == kind), fields(tag)[0])
    same = im.size == size
    if same:
        a, lines, reach = im.crop(f.box).convert("RGBA"), _inside(f.kind, f.w, f.h, *f.size), 3 if flat else 0
    else:
        k = (im.width / size[0], im.height / size[1])
        a = im.convert("RGBA").resize(f.size, Image.Resampling.LANCZOS, (f.box[0] * k[0], f.box[1] * k[1], f.box[2] * k[0], f.box[3] * k[1]))
        lines, reach = _resaved(f, *k), max(3, round(3 / min(k)))
    a, lines = np.array(a), np.asarray(lines)
    if flat and same and not _shows(a, lines):
        return Image.fromarray(a)
    on = _share(np.asarray(_inside(f.kind, f.w, f.h, *f.size))[..., 3] > 0, reach) > 0 if reach else lines[..., 3] > 0
    c, p = a[on].astype(np.float32), lines[on].astype(np.float32)
    alpha, ink = c[:, 3:] / 255, p[:, 3:] / 255
    if flat:
        white, near = a[..., :3].min(-1) >= 240, np.zeros(on.shape, bool)
        for r in (40, 12):
            free = _share(~on, r)
            near = np.where(free > 0, _share(white & ~on, r) >= .2 * free, near)
        print_ = p[:, :3] * ink + 255 * (1 - ink)
        c[near[on] & (np.minimum(np.abs(c[:, :3] - print_).max(-1), 255 - c[:, :3].min(-1)) <= 70)] = 255
    else:
        own = np.clip((alpha - ink) / np.maximum(1 - ink, .004), 0, 1)
        color = np.clip((c[:, :3] * alpha - p[:, :3] * ink * (1 - own)) / np.maximum(own, .004), 0, 255)
        c = np.where(own < (.03 if same else .22), 0, np.hstack([color, own * 255]))
    a[on] = np.round(c).astype(np.uint8)
    if not same and min(f.size) > 4 * reach:
        a = np.pad(a[reach:-reach, reach:-reach], ((reach, reach), (reach, reach), (0, 0)), "edge")
    return Image.fromarray(a)


def _painted(a: np.ndarray, zoom: float, flat: bool) -> bool:
    exact = zoom == 1
    if exact and not flat:
        return a[..., 3].max() >= 8
    m = 0 if exact else min(8, min(a.shape[:2]) // 5)
    a = a[m:a.shape[0] - m, m:a.shape[1] - m]
    return float((a[..., :3].min(-1) < (235 if exact else 200) if flat else a[..., 3] >= 60).mean()) > (.002 if exact else .0075 if zoom > .45 else .016)


def painted(im: Image.Image) -> tuple[Tag | None, list[int]]:
    """What the page is for, and the kinds of its fields that were painted on."""
    tag = read(im)
    if not tag:
        return None, []
    zoom, flat = 1 if im.size == sheet_size(tag) else min(im.width / sheet_size(tag)[0], .99) if im.width < sheet_size(tag)[0] else 2, _flat(im)
    return tag, [f.kind for f in fields(tag) if _painted(np.asarray(cut(im, f.kind, tag)), zoom, flat)]


def trouble(im: Image.Image, *tags: Tag) -> str:
    """Why a picture that must have been a template cannot be used as one. `tags`: the templates it could be, besides the page with all pictures."""
    if read(im):
        return ""
    if im.size in {sheet_size(t) for t in (ALL, *tags)}:
        return "This has the size of a template, but the black and white strip at the top left is missing.\nMake the template's own layer visible again and save. Its lines and words are left away by themselves."
    return CROPPED if _strip(im) else ""
