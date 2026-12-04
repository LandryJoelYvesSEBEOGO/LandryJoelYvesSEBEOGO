"""Text -> SVG outlines.

GitHub serves README images through a proxy as <img>: web fonts never load and system
fonts differ per visitor. Turning every string into a path makes the render identical
everywhere. Fonts: Space Grotesk (display) and JetBrains Mono (mono), both SIL OFL.
"""
import os
import tempfile

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = {"display": "SpaceGrotesk.ttf", "mono": "JetBrainsMono.ttf"}
_loaded = {}


def _font(family, weight):
    key = (family, weight)
    if key in _loaded:
        return _loaded[key]
    src = os.path.join(HERE, "fonts", FILES[family])
    out = os.path.join(tempfile.gettempdir(), f"ghprofile-{family}-{weight}-{os.path.getsize(src)}.ttf")
    if not os.path.exists(out):
        f = TTFont(src)
        if "fvar" in f:
            lo, hi = next((a.minValue, a.maxValue) for a in f["fvar"].axes if a.axisTag == "wght")
            instancer.instantiateVariableFont(f, {"wght": max(lo, min(hi, weight))}, inplace=True)
        f.save(out)
    f = TTFont(out)
    data = dict(cmap=f.getBestCmap(), gs=f.getGlyphSet(), hmtx=f["hmtx"], upm=f["head"].unitsPerEm)
    _loaded[key] = data
    return data


def _glyph(f, ch):
    return f["cmap"].get(ord(ch)) or f["cmap"].get(ord("?"))


def _num(v):
    return f"{v:.1f}".rstrip("0").rstrip(".")


def width(s, size, family="display", weight=400, tracking=0.0):
    f = _font(family, weight)
    adv = sum(f["hmtx"][_glyph(f, c)][0] for c in s)
    return adv * size / f["upm"] + tracking * size * max(len(s) - 1, 0)


def outline(s, x, y, size, family="display", weight=400, tracking=0.0, anchor="start"):
    """Returns (path data, total width). tracking is a fraction of the font size."""
    f = _font(family, weight)
    k = size / f["upm"]
    total = width(s, size, family, weight, tracking)
    if anchor == "middle":
        x -= total / 2
    elif anchor == "end":
        x -= total
    pen = SVGPathPen(f["gs"], ntos=_num)
    cx = x
    for ch in s:
        g = _glyph(f, ch)
        f["gs"][g].draw(TransformPen(pen, (k, 0, 0, -k, cx, y)))
        cx += f["hmtx"][g][0] * k + tracking * size
    return pen.getCommands(), total


def text(s, x, y, size, fill, family="display", weight=400, tracking=0.0, anchor="start", opacity=None):
    d, _ = outline(s, x, y, size, family, weight, tracking, anchor)
    op = f' fill-opacity="{opacity}"' if opacity is not None else ""
    return f'<path d="{d}" fill="{fill}"{op}/>' if d else ""


def wrap(s, size, max_width, family="display", weight=400, max_lines=None):
    lines, cur = [], ""
    for word in s.split():
        trial = f"{cur} {word}".strip()
        if cur and width(trial, size, family, weight) > max_width:
            lines.append(cur)
            cur = word
        else:
            cur = trial
    if cur:
        lines.append(cur)
    if max_lines and len(lines) > max_lines:
        lines = lines[:max_lines]
        while lines[-1] and width(lines[-1] + "…", size, family, weight) > max_width:
            lines[-1] = lines[-1].rsplit(" ", 1)[0]
        lines[-1] += "…"
    return lines
