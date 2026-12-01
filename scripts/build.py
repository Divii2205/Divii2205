"""Draws every image in the profile README.

    python scripts/build.py

Writes light and dark, wide (840) and compact (480, for phones) SVGs into assets/.
Hairline cards with transparent fills, so the art sits on GitHub's own page.
Fonts (Inter Tight + JetBrains Mono, SIL OFL) are subset per image and embedded
as WOFF2, so everything renders the same through GitHub's image proxy.
Motion is plain CSS and SMIL. Needs: fonttools, brotli.
"""
from __future__ import annotations

import base64
import io
import math
from collections import defaultdict
from pathlib import Path
from xml.sax.saxutils import escape

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
FONT_DIR = Path(__file__).resolve().parent / "fonts"

# ── palette: GitHub's own neutrals, one maroon accent ──────────────────────
THEMES = {
    "light": dict(ink="#1F2328", ink2="#59636E", muted="#818B98", rule="#D1D9E0", faint="#E9ECEF",
                  bg="#FFFFFF", accent="#8C1D2F", accent2="#B5485A", cell0="#EFF2F5"),
    "dark": dict(ink="#F0F6FC", ink2="#9198A1", muted="#6E7681", rule="#3D444D", faint="#21262D",
                 bg="#0D1117", accent="#B03A4E", accent2="#7A2838", cell0="#161B22"),
}
LANG = {"C++": "#F34B7D", "Java": "#B07219", "Python": "#3572A5", "JavaScript": "#F1E05A",
        "TypeScript": "#3178C6", "SQL": "#E38C00"}

# ── fonts ──────────────────────────────────────────────────────────────────
SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', 'Noto Sans', Helvetica, Arial, sans-serif"
FONTS = {
    "sans":   ("InterTight[wght].ttf", 400, SANS),
    "sans-m": ("InterTight[wght].ttf", 500, SANS),
    "sans-b": ("InterTight[wght].ttf", 600, SANS),
    "mono":   ("JetBrainsMono[wght].ttf", 400, "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"),
}
_font_cache: dict[str, TTFont] = {}
_bytes_cache: dict[str, bytes] = {}


def font(key):
    if key not in _font_cache:
        file, wght, _ = FONTS[key]
        f = instantiateVariableFont(TTFont(FONT_DIR / file), {"wght": wght}, updateFontNames=False)
        buf = io.BytesIO()
        f.save(buf)
        _bytes_cache[key] = buf.getvalue()
        _font_cache[key] = TTFont(io.BytesIO(_bytes_cache[key]))
    return _font_cache[key]


def measure(s, key, size, ls=0.0):
    """Advance width without kerning (text is drawn with kerning off so this is exact)."""
    f = font(key)
    cmap, hmtx, upem = f.getBestCmap(), f["hmtx"], f["head"].unitsPerEm
    return sum(hmtx[cmap[ord(c)]][0] if ord(c) in cmap else upem * .5 for c in s) * size / upem + ls * len(s)


def woff2_b64(key, chars):
    font(key)
    opts = subset.Options()
    opts.flavor, opts.layout_features, opts.name_IDs = "woff2", [], []
    sub = subset.Subsetter(opts)
    f = TTFont(io.BytesIO(_bytes_cache[key]))
    sub.populate(text="".join(sorted(chars | {" "})))
    sub.subset(f)
    out = io.BytesIO()
    f.flavor = "woff2"
    f.save(out)
    return base64.b64encode(out.getvalue()).decode()


def wrap(s, key, size, maxw):
    lines, cur = [], ""
    for word in s.split():
        trial = f"{cur} {word}".strip()
        if cur and measure(trial, key, size) > maxw:
            lines.append(cur)
            cur = word
        else:
            cur = trial
    return lines + [cur] if cur else lines


# ── svg builder ────────────────────────────────────────────────────────────
BASE_CSS = ("text{font-kerning:none;font-feature-settings:'kern' 0,'liga' 0,'calt' 0}"
            "path,line,rect,circle,ellipse,polyline,polygon{vector-effect:non-scaling-stroke}"
            "@keyframes up{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}"
            ".in{animation:up .7s cubic-bezier(.2,.7,.2,1) both}"
            "@keyframes blink{0%,49%{opacity:1}50%,100%{opacity:0}}.blink{animation:blink 1.05s steps(1) infinite}"
            "@keyframes nudge{0%,62%,100%{transform:none}72%,84%{transform:translate(3px,-3px)}}"
            ".nudge{animation:nudge 3.6s cubic-bezier(.3,.7,.2,1) infinite}")


class SVG:
    def __init__(self, w, theme, title, desc):
        self.w, self.h, self.theme = w, 0, theme
        self.P = THEMES[theme]
        self.title, self.desc = title, desc
        self.els, self.defs, self.css = [], [], [BASE_CSS]
        self.used = defaultdict(set)

    def c(self, t):
        return self.P.get(t, t)

    def ff(self, key):
        return f"da-{key}, {FONTS[key][2]}"

    def add(self, s):
        self.els.append(s)

    def g(self, cls="", style="", extra=""):
        c = f' class="{cls}"' if cls else ""
        st = f' style="{style}"' if style else ""
        self.add(f"<g{c}{st}{extra}>")

    def end(self):
        self.add("</g>")

    def text(self, x, y, s, key="sans", size=14, fill="ink", anchor="start", ls=0.0, extra=""):
        self.used[key].update(s)
        a = f' text-anchor="{anchor}"' if anchor != "start" else ""
        l = f' letter-spacing="{ls}"' if ls else ""
        self.add(f'<text x="{x:.1f}" y="{y:.1f}" font-family="{self.ff(key)}" font-size="{size}" '
                 f'fill="{self.c(fill)}"{a}{l}{extra}>{escape(s)}</text>')

    def rich(self, x, y, segs, size, anchor="start", ls=0.0, extra=""):
        """segs: [(text, font key, fill)]"""
        spans = []
        for t, key, fill in segs:
            self.used[key].update(t)
            spans.append(f'<tspan font-family="{self.ff(key)}" fill="{self.c(fill)}">{escape(t)}</tspan>')
        a = f' text-anchor="{anchor}"' if anchor != "start" else ""
        l = f' letter-spacing="{ls}"' if ls else ""
        self.add(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}"{a}{l} xml:space="preserve"{extra}>'
                 f'{"".join(spans)}</text>')

    def line(self, x1, y1, x2, y2, stroke="rule", width=1, extra=""):
        self.add(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{self.c(stroke)}" '
                 f'stroke-width="{width}" stroke-linecap="round"{extra}/>')

    def rect(self, x, y, w, h, fill="none", stroke=None, width=1, rx=0, extra=""):
        s = f' stroke="{self.c(stroke)}" stroke-width="{width}"' if stroke else ""
        self.add(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" '
                 f'fill="{self.c(fill)}"{s}{extra}/>')

    def circle(self, cx, cy, r, fill="none", stroke=None, width=1, extra=""):
        s = f' stroke="{self.c(stroke)}" stroke-width="{width}"' if stroke else ""
        self.add(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.2f}" fill="{self.c(fill)}"{s}{extra}/>')

    def path(self, d, stroke="ink2", width=1.15, fill="none", extra=""):
        self.add(f'<path d="{d}" fill="{self.c(fill)}" stroke="{self.c(stroke)}" stroke-width="{width}" '
                 f'stroke-linecap="round" stroke-linejoin="round"{extra}/>')

    def card(self, h, x=0.5, y=0.5, w=None):
        """Hairline card behind everything drawn so far."""
        w = w or self.w - 1
        self.els.insert(0, f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" fill="none" '
                           f'stroke="{self.P["rule"]}"/>')

    def render(self):
        faces = "".join(f"@font-face{{font-family:'da-{k}';src:url(data:font/woff2;base64,"
                        f"{woff2_b64(k, v)}) format('woff2')}}" for k, v in sorted(self.used.items()))
        w, h = self.w, round(self.h)
        return (f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
                f'width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-labelledby="t d">'
                f'<title id="t">{escape(self.title)}</title><desc id="d">{escape(self.desc)}</desc>'
                f'<style>{faces}{"".join(self.css)}</style><defs>{"".join(self.defs)}</defs>'
                + "".join(self.els) + "</svg>\n")


def write(name, svg):
    ASSETS.mkdir(exist_ok=True)
    (ASSETS / name).write_text(svg.render(), encoding="utf-8")


def delay(t):
    return f"animation-delay:{t:.2f}s"


def header(s, x, y, title, meta, compact=False):
    s.text(x, y, title, "sans-b", 21 if compact else 17, "ink", ls=-.2)
    if meta:
        s.text(s.w - x, y, meta, "mono", 13 if compact else 11, "muted", anchor="end")


def fade_mask(s, mid, x, w, edge=.08):
    s.defs.append(
        f'<linearGradient id="{mid}g" x1="0" x2="1"><stop offset="0" stop-color="#fff" stop-opacity="0"/>'
        f'<stop offset="{edge}" stop-color="#fff"/><stop offset="{1 - edge}" stop-color="#fff"/>'
        f'<stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>'
        f'<mask id="{mid}" maskUnits="userSpaceOnUse" x="{x}" y="0" width="{w}" height="3000">'
        f'<rect x="{x}" y="0" width="{w}" height="3000" fill="url(#{mid}g)"/></mask>')


ISO = "matrix(0.866 0.5 -0.866 0.5 {x:.1f} {y:.1f})"


# ── hero ───────────────────────────────────────────────────────────────────
TAG = ("Designer by heart.", "Developer in practice.")
INTRO = ("I enjoy turning ideas and real-world problems into working products. I love exploring new "
         "technologies, building across AI, software and design, and learning whatever it takes to bring "
         "an idea to life.")
HERO_DESC = ("Divijaa Arjun. Designer by heart. Developer in practice. " + INTRO +
             " Software engineering, AI engineering and UI/UX design. Beside it, an exploded stack of three "
             "layers labelled experience, product and software, floating apart and together.")


def typing(s, x, ys, size, period=9):
    cw = measure("M", "mono", size)
    n1, n2 = len(TAG[0]), len(TAG[1])
    W1, W2 = n1 * cw, n2 * cw
    for i, (y, ln) in enumerate(zip(ys, TAG)):
        s.defs.append(f'<clipPath id="ty{i}"><rect class="ty{i}" x="{x - 2:.1f}" y="{y - size * 1.05:.1f}" '
                      f'width="{len(ln) * cw + 4:.1f}" height="{size * 1.45:.1f}"/></clipPath>')
        s.text(x, y, ln, "mono", size, "ink", extra=f' clip-path="url(#ty{i})"')
    for i, y in enumerate(ys):
        s.g("blink")
        s.rect(x + 1, y - size * .78, max(2, cw * .14), size * .95, "accent", extra=f' class="cu{i}"')
        s.end()
    T, S = "transform:translateX", "animation-timing-function"
    s.css.append(
        f"@keyframes ty0{{0%{{{T}(-{W1:.1f}px);{S}:steps({n1},end)}}18%{{{T}(0)}}"
        f"88%{{{T}(0);{S}:steps({n1},end)}}97%,100%{{{T}(-{W1:.1f}px)}}}}"
        f"@keyframes ty1{{0%,24%{{{T}(-{W2:.1f}px);{S}:steps({n2},end)}}46%{{{T}(0)}}"
        f"80%{{{T}(0);{S}:steps({n2},end)}}86%,100%{{{T}(-{W2:.1f}px)}}}}"
        f"@keyframes cu0{{0%{{{T}(0);opacity:1;{S}:steps({n1},end)}}18%{{{T}({W1:.1f}px);opacity:1;{S}:step-end}}"
        f"22%{{{T}({W1:.1f}px);opacity:0;{S}:step-end}}88%{{{T}({W1:.1f}px);opacity:1;{S}:steps({n1},end)}}"
        f"97%,100%{{{T}(0);opacity:1}}}}"
        f"@keyframes cu1{{0%{{{T}(0);opacity:0;{S}:step-end}}22%{{{T}(0);opacity:1;{S}:step-end}}"
        f"24%{{{T}(0);opacity:1;{S}:steps({n2},end)}}46%{{{T}({W2:.1f}px);opacity:1;{S}:step-end}}"
        f"80%{{{T}({W2:.1f}px);opacity:1;{S}:steps({n2},end)}}86%{{{T}(0);opacity:1;{S}:step-end}}"
        f"88%,100%{{{T}(0);opacity:0}}}}"
        + "".join(f".ty{i}{{animation:ty{i} {period}s infinite}}.cu{i}{{animation:cu{i} {period}s infinite}}"
                  for i in (0, 1)))


def layers(s, cx, top, k=1.0, labels=True):
    """Three iso plates — grid, layout, code — breathing apart and together."""
    PW, PH, gap = 150 * k, 104 * k, 54 * k
    tx = cx - (PW - PH) * .866 / 2
    s.css.append("@keyframes fl0{from{transform:translateY(0)}to{transform:translateY(-10px)}}"
                 "@keyframes fl1{from{transform:translateY(0)}to{transform:translateY(-4px)}}"
                 "@keyframes fl2{from{transform:translateY(0)}to{transform:translateY(3px)}}"
                 ".fl0{animation:fl0 3.2s ease-in-out infinite alternate}"
                 ".fl1{animation:fl1 3.2s ease-in-out infinite alternate}"
                 ".fl2{animation:fl2 3.2s ease-in-out infinite alternate}")
    names = ("experience", "product", "software")
    for layer in (2, 1, 0):  # bottom plate first so upper plates occlude it
        ty = top + layer * gap
        s.g(f"fl{layer}")
        s.add(f'<g transform="{ISO.format(x=tx, y=ty)}">')
        s.rect(0, 0, PW, PH, "bg", "rule", 1, rx=7 * k)
        if layer == 2:  # dot grid
            step = 12 * k
            for gx in range(1, int(PW / step)):
                for gy in range(1, int(PH / step)):
                    s.circle(gx * step, gy * step, .9 * k, "muted", extra=' opacity="0.55"')
        elif layer == 1:  # layout wireframe
            m = 12 * k
            s.rect(m, m, PW - 2 * m, 13 * k, "none", "ink2", 1, rx=3 * k)
            s.rect(m, m + 21 * k, 64 * k, 52 * k, "none", "ink2", 1, rx=3 * k)
            s.path(f"M{m:.1f} {m + 73 * k:.1f} L{m + 22 * k:.1f} {m + 48 * k:.1f} L{m + 36 * k:.1f} "
                   f"{m + 62 * k:.1f} L{m + 46 * k:.1f} {m + 54 * k:.1f} L{m + 64 * k:.1f} {m + 73 * k:.1f}", "ink2", 1)
            for j, lw in enumerate((70, 54, 62, 40)):
                s.rect(m + 74 * k, m + (23 + j * 11) * k, lw * k, 5 * k, "none", "ink2", 1, rx=2.5 * k)
            s.rect(m, PH - m - 16 * k, 44 * k, 14 * k, "accent", rx=3 * k)
        else:  # code
            rows = [(0, 46, "accent"), (12, 70, "ink2"), (12, 54, "ink2"), (24, 62, "muted"), (24, 40, "muted"),
                    (12, 30, "ink2"), (0, 22, "accent")]
            for j, (ind, lw, col) in enumerate(rows):
                y = (16 + j * 14) * k
                s.line((14 + ind) * k, y, (14 + ind + lw) * k, y, col, 1.6)
            s.g("blink")
            s.rect(40 * k, (16 + 6 * 14 - 5) * k, 2.2 * k, 10 * k, "accent")
            s.end()
        s.add("</g>")
        if labels:
            rx_, ry_ = tx + PW * .866, ty + PW * .5
            s.line(rx_ + 8, ry_, rx_ + 24, ry_, "rule", 1)
            s.text(rx_ + 30, ry_ + 3.5, names[layer], "mono", 10.5, "muted")
        s.end()
    return top + 2 * gap + (PW + PH) * .5


def hero(theme, compact):
    if not compact:
        s = SVG(840, theme, "Divijaa Arjun — Designer by heart. Developer in practice.", HERO_DESC)
        s.css.append("@keyframes rise{from{transform:translateY(105%)}to{transform:none}}"
                     ".rise{animation:rise 1s cubic-bezier(.2,.8,.2,1) both}")
        s.defs.append('<clipPath id="nm"><rect x="0" y="6" width="480" height="70"/></clipPath>')
        s.g(extra=' clip-path="url(#nm)"')
        s.g("rise")
        s.text(-2, 62, "Divijaa Arjun", "sans-b", 54, "ink", ls=-2.2)
        s.end()
        s.end()
        typing(s, 0, (108, 132), 16)
        s.g("in", delay(.5))
        for i, ln in enumerate(wrap(INTRO, "sans", 14.5, 440)):
            s.text(0, 170 + i * 22, ln, "sans", 14.5, "ink2")
        s.end()
        s.g("in", delay(.8))
        s.text(0, 262, "SOFTWARE  ·  AI ENGINEERING  ·  UI/UX DESIGN", "mono", 11, "muted", ls=.6)
        s.end()
        layers(s, 612, 12)
        s.h = 276
    else:
        s = SVG(480, theme, "Divijaa Arjun — Designer by heart. Developer in practice.", HERO_DESC)
        s.css.append("@keyframes rise{from{transform:translateY(105%)}to{transform:none}}"
                     ".rise{animation:rise 1s cubic-bezier(.2,.8,.2,1) both}")
        s.defs.append('<clipPath id="nm"><rect x="0" y="4" width="480" height="66"/></clipPath>')
        s.g(extra=' clip-path="url(#nm)"')
        s.g("rise")
        s.text(-2, 56, "Divijaa Arjun", "sans-b", 50, "ink", ls=-2)
        s.end()
        s.end()
        typing(s, 0, (104, 132), 19)
        y = 180
        s.g("in", delay(.5))
        for ln in wrap(INTRO, "sans", 17, 470):
            s.text(0, y, ln, "sans", 17, "ink2")
            y += 26
        s.end()
        s.text(0, y + 18, "SOFTWARE · AI · UI/UX DESIGN", "mono", 13, "muted", ls=.4)
        s.h = y + 30
    return s


# ── buttons ────────────────────────────────────────────────────────────────
def button(theme, label):
    lw = measure(label, "sans-m", 13)
    w = round(14 + lw + 8 + 10 + 14)
    s = SVG(w, theme, label, f"Link: {label}")
    s.h = 32
    s.rect(.5, .5, w - 1, 31, "none", "rule", 1, rx=6)
    s.text(14, 20.5, label, "sans-m", 13, "ink")
    x = 14 + lw + 8
    s.g("nudge")
    s.path(f"M{x:.1f} 20 L{x + 8:.1f} 12 M{x + 2.5:.1f} 12 L{x + 8:.1f} 12 L{x + 8:.1f} 17.5", "ink2", 1.2)
    s.end()
    return s


# ── selected work: MonsoonVerse ────────────────────────────────────────────
INDIA = [(68.2, 23.7), (68.8, 22.3), (70.0, 20.9), (72.6, 21.2), (72.8, 19.0), (73.4, 16.0), (74.6, 13.0),
         (75.5, 11.0), (76.3, 9.5), (77.5, 8.1), (78.2, 8.9), (79.3, 10.3), (79.9, 12.0), (80.3, 13.5),
         (80.1, 15.5), (81.3, 16.4), (82.3, 17.0), (84.0, 18.3), (85.5, 19.6), (86.9, 20.8), (87.0, 21.6),
         (88.2, 21.8), (89.0, 22.0), (88.7, 23.5), (88.6, 24.3), (88.1, 24.7), (88.4, 26.0), (89.8, 25.9),
         (92.0, 25.0), (92.6, 23.6), (93.3, 23.0), (94.1, 23.8), (95.2, 26.6), (96.9, 27.6), (97.4, 28.3),
         (96.1, 29.4), (94.6, 29.3), (92.5, 27.8), (91.6, 27.8), (89.0, 27.0), (88.1, 27.9), (88.1, 26.6),
         (85.0, 26.6), (83.3, 27.4), (81.0, 28.4), (80.1, 28.8), (80.9, 30.2), (79.0, 31.2), (78.8, 32.5),
         (79.4, 32.6), (80.0, 35.0), (77.8, 35.5), (76.0, 36.0), (74.5, 37.0), (73.5, 36.5), (74.0, 34.5),
         (73.7, 33.3), (74.6, 32.7), (75.4, 32.3), (74.6, 31.0), (73.9, 30.1), (73.4, 29.0), (72.3, 28.0),
         (70.8, 27.7), (70.0, 26.4), (70.6, 25.6), (71.0, 24.4), (69.3, 24.3)]


def _inside(px, py, poly):
    hit = False
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]):
        if (y1 > py) != (y2 > py) and px < (x2 - x1) * (py - y1) / (y2 - y1) + x1:
            hit = not hit
    return hit


def _rain(lon, lat):
    g = lambda x0, y0, sx, sy, a: a * math.exp(-(((lon - x0) / sx) ** 2 + ((lat - y0) / sy) ** 2))
    v = (g(73.8, 15.5, 1.6, 4.5, 1.0) + g(91.8, 25.6, 2.6, 1.8, 1.0) + g(86.0, 21.5, 3.0, 2.6, .75)
         + g(78.5, 23.0, 5.0, 3.5, .45) + g(77.0, 10.5, 1.5, 2.0, .5) - g(72.0, 27.0, 3.5, 3.0, .35))
    return max(0.0, min(1.0, v + 0.08 * math.sin(lon * 1.3 + lat * .7)))


def field(s, x0, y0, w, cols=36, rows=32, T=5.0):
    cell = w / cols
    s.css.append("@keyframes wave{0%,100%{transform:scale(.8);opacity:.5}14%{transform:scale(1.25);opacity:1}}"
                 f".w{{transform-box:fill-box;transform-origin:center;animation:wave {T}s ease-in-out infinite}}")
    for r in range(rows):
        for c in range(cols):
            lon, lat = 66.0 + c, 37.0 - r
            cx, cy = x0 + (c + .5) * cell, y0 + (r + .5) * cell
            if _inside(lon, lat, INDIA):
                t = _rain(lon, lat)
                phase = ((lat - 8) * 0.11 + (lon - 68) * 0.025) % T
                col = "accent" if t > .45 else ("accent2" if t > .2 else "muted")
                s.circle(cx, cy, cell * (0.17 + 0.25 * t), col,
                         extra=f' class="w" style="animation-delay:{phase - T:.2f}s"')
            else:
                s.circle(cx, cy, cell * 0.07, "rule")
    return rows * cell


def pill(s, x, y, label, size=11, h=20, dot=None):
    w = measure(label, "sans", size) + 16 + (12 if dot else 0)
    s.rect(x, y - h / 2, w, h, "none", "rule", 1, rx=h / 2)
    tx = x + 8
    if dot:
        s.circle(tx + 3.5, y, 3.5, dot)
        tx += 12
    s.text(tx, y + size * .36, label, "sans", size, "ink2")
    return w


MV = dict(
    name="MonsoonVerse", repo="Divii2205/MonsoonVerse",
    hook="Ask the monsoon “what if?”",
    line=("A neural digital twin of India's daily weather. It reads three days, simulates the next thirty, "
          "and shows what a warmer Bay of Bengal would change."),
    stat="0.3M params · 0.3 s per 10-day run · 92% physics checks")
MV_DESC = (f"{MV['name']} ({MV['repo']}). {MV['hook']} {MV['line']} {MV['stat']}. Illustrated with a dot map of "
           "India on the model's 32 by 36 grid, pulsing in a wave that moves north like the monsoon.")


def monsoon(theme, compact):
    s = SVG(480 if compact else 840, theme, "MonsoonVerse", MV_DESC)
    if not compact:
        p = 28
        s.text(p, 58, MV["name"], "sans-b", 30, "ink", ls=-1)
        s.text(p, 84, MV["repo"], "mono", 11.5, "accent")
        x = p + measure(MV["repo"], "mono", 11.5) + 10
        x += pill(s, x, 80, "Public", 10.5, 18) + 10
        s.circle(x + 4, 80, 4, LANG["Python"])
        s.text(x + 13, 84, "Python", "sans", 12, "ink2")
        s.text(p, 132, MV["hook"], "sans-m", 18, "ink", ls=-.2)
        for i, ln in enumerate(wrap(MV["line"], "sans", 14, 400)):
            s.text(p, 162 + i * 22, ln, "sans", 14, "ink2")
        fw = 252
        field(s, 840 - p - fw, 30, fw)
        s.text(p, 262, MV["stat"], "mono", 11, "muted")
        s.text(840 - p, 262, "SIMULATED MONSOON ONSET", "mono", 10.5, "muted", anchor="end", ls=.6)
        s.h = 290
    else:
        p = 22
        fw = 300
        fh = field(s, (480 - fw) / 2, 22, fw)
        y = 22 + fh + 46
        s.text(p, y, MV["name"], "sans-b", 32, "ink", ls=-1)
        s.text(p, y + 30, MV["repo"], "mono", 13.5, "accent")
        x = p + measure(MV["repo"], "mono", 13.5) + 10
        pill(s, x, y + 25, "Public", 12.5, 22)
        y += 76
        s.text(p, y, MV["hook"], "sans-m", 21, "ink", ls=-.2)
        for ln in wrap(MV["line"], "sans", 17, 480 - 2 * p):
            y += 27
            s.text(p, y, ln, "sans", 17, "ink2")
        s.text(p, y + 38, "0.3 s PER RUN · 92% PHYSICS CHECKS", "mono", 13, "muted")
        s.h = y + 62
    s.card(s.h - 1)
    return s


# ── more work: index rows ──────────────────────────────────────────────────
MORE = [
    ("Google-NotebookLM-RAG", "NotebookLM RAG", "Chat with your documents. Answers stay grounded, or the app abstains.",
     "TypeScript", True),
    ("AI-Agent-CLI-Tool", "AI Agent CLI", "A Gemini-powered agent in the terminal that rebuilds websites from one prompt.",
     "JavaScript", False),
    ("Digital-Terrarium", "Digital Terrarium", "A floating 3D island with a day–night cycle, fireflies and a hidden mushroom.",
     "TypeScript", True),
]


def section_head(theme, compact, title, meta):
    s = SVG(480 if compact else 840, theme, title, f"{title}: {meta}.")
    s.text(0, 30, title, "sans-b", 21 if compact else 17, "ink", ls=-.2)
    s.text(s.w, 30, meta, "mono", 13 if compact else 11, "muted", anchor="end")
    s.h = 44
    return s


def index_head(theme, compact):
    return section_head(theme, compact, "More work", f"{len(MORE)} repositories")


def work_head(theme, compact):
    return section_head(theme, compact, "Selected work", "featured project")


def index_row(theme, compact, i):
    repo, name, line, lang, live = MORE[i]
    W = 480 if compact else 840
    s = SVG(W, theme, name, f"{i + 1:02d}. {name} ({lang}{', live demo' if live else ''}). {line}")
    s.line(0, .5, W, .5, "rule")
    if not compact:
        s.text(0, 30, f"{i + 1:02d}", "mono", 12, "muted")
        s.text(40, 31, name, "sans-b", 16.5, "ink", ls=-.2)
        nx = 40 + measure(name, "sans-b", 16.5, -.2) + 10
        if live:
            pill(s, nx, 26, "Live", 10.5, 18)
        s.text(40, 53, line, "sans", 13.5, "ink2")
        lx = W - 34 - measure(lang, "sans", 12)
        s.circle(lx - 9, 26, 4, LANG[lang])
        s.text(lx, 30, lang, "sans", 12, "ink2")
        ax, ay = W - 10, 26
        s.h = 68
    else:
        s.text(0, 34, f"{i + 1:02d}", "mono", 14, "muted")
        s.text(38, 35, name, "sans-b", 20, "ink", ls=-.2)
        nx = 38 + measure(name, "sans-b", 20, -.2) + 10
        if live:
            pill(s, nx, 29, "Live", 12.5, 22)
        y = 35
        for ln in wrap(line, "sans", 16, W - 38 - 30):
            y += 25
            s.text(38, y, ln, "sans", 16, "ink2")
        ax, ay = W - 10, 29
        s.h = y + 22
    s.g("nudge", delay(i * .5))
    s.path(f"M{ax - 10:.1f} {ay + 6:.1f} L{ax:.1f} {ay - 4:.1f} M{ax - 7:.1f} {ay - 4:.1f} L{ax:.1f} {ay - 4:.1f} "
           f"L{ax:.1f} {ay + 3:.1f}", "ink2", 1.3)
    s.end()
    if i == len(MORE) - 1:
        s.line(0, s.h - .5, W, s.h - .5, "rule")
    return s


# ── toolkit: pill tickers ──────────────────────────────────────────────────
TOOLKIT = [
    ("Languages", ["C++", "Java", "Python", "JavaScript", "TypeScript", "SQL"], 62, -1),
    ("Frameworks", ["React", "Next.js", "Node.js", "Express", "Spring Boot", "FastAPI", "Tailwind CSS"], 54, 1),
    ("AI systems", ["Gemini API", "RAG", "Multi-Agent Systems", "Qdrant", "Vector search"], 66, -1),
    ("Infra & data", ["Docker", "Kubernetes", "GCP", "PostgreSQL", "MySQL", "MongoDB", "Git", "Linux"], 58, 1),
    ("Design", ["Figma", "UI/UX", "Prototyping", "Wireframing", "Design systems"], 50, -1),
]
TOOLKIT_DESC = "Toolkit, as scrolling rows of tags. " + " ".join(f"{k}: {', '.join(v)}." for k, v, _, _ in TOOLKIT)


def toolkit(theme, compact):
    W = 480 if compact else 840
    s = SVG(W, theme, "Toolkit", TOOLKIT_DESC)
    p = 22 if compact else 28
    header(s, p, 46, "Toolkit", "what I build with", compact)
    s.line(p, 66, W - p, 66, "faint")
    size, ph, gapx = (14.5, 30, 9) if compact else (12, 24, 8)
    y = 66
    tx0 = p if compact else 150
    fade_mask(s, "tm", tx0 - (0 if compact else 6), W - p - tx0 + (0 if compact else 6), .07)
    for r, (label, items, speed, direction) in enumerate(TOOLKIT):
        if compact:
            y += 34
            s.text(p, y, label.upper(), "mono", 12.5, "muted", ls=.8)
            cy = y + 26
            y += 26 + ph / 2 + 6
        else:
            y += 44
            cy = y - 4
            s.text(p, y, label, "sans-m", 13, "ink")
        widths = [measure(it, "sans", size) + 22 + (13 if it in LANG else 0) for it in items]
        period = sum(widths) + gapx * len(items)
        reps = math.ceil((W - tx0) / period) + 1
        cls = f"tk{r}"
        frm, to = ("0", f"-{period:.2f}px") if direction < 0 else (f"-{period:.2f}px", "0")
        s.css.append(f"@keyframes {cls}{{from{{transform:translateX({frm})}}to{{transform:translateX({to})}}}}"
                     f".{cls}{{animation:{cls} {period / (speed * .8):.2f}s linear infinite}}")
        s.g(extra=' mask="url(#tm)"')
        s.g(cls)
        x = tx0
        for _ in range(reps):
            for it, wd in zip(items, widths):
                s.rect(x, cy - ph / 2, wd, ph, "none", "rule", 1, rx=ph / 2)
                t = x + 11
                if it in LANG:
                    s.circle(t + 4, cy, 4, LANG[it])
                    t += 13
                s.text(t, cy + size * .36, it, "sans", size, "ink2")
                x += wd + gapx
        s.end()
        s.end()
    s.h = y + (28 if compact else 30)
    s.card(s.h - 1)
    return s


# ── recognition ────────────────────────────────────────────────────────────
RECOG = [
    ("ACADEMICS", "Dean's List", "Academic distinction"),
    ("RECOGNITION", "All-Rounder of the Year 2025", "For work across tech, design and leadership"),
    ("MENTORSHIP", "25+ students mentored", "One-on-one, through code and projects"),
    ("LEADERSHIP", "Event leadership", "Leading the teams behind large events"),
]
RECOG_DESC = ("Recognition. 2nd Place at ETHGlobal Mumbai 2026, Arkiv Network Track, beside a small podium with the "
              "second step lit. Dean's List. All-Rounder of the Year 2025. 25+ students mentored. Event leadership.")


def podium(s, cx, base, k=1.0):
    """Three iso steps; second place is lit and carries a waving flag."""
    s.css.append("@keyframes flag{0%,100%{transform:skewY(0)}50%{transform:skewY(-9deg)}}"
                 ".flag{transform-box:fill-box;transform-origin:left;animation:flag 1.6s ease-in-out infinite}"
                 "@keyframes lift{0%{transform:translateY(14px);opacity:0}100%{transform:none;opacity:1}}"
                 ".lift{animation:lift .9s cubic-bezier(.2,.8,.2,1) both}")
    a = 30 * k
    hw, hh = a * .866, a * .5
    steps = [(-2 * hw, 30 * k, 2, True, .35), (0, 44 * k, 1, False, .2), (2 * hw, 18 * k, 3, False, .5)]
    P = lambda pts: "M" + " L".join(f"{px:.1f} {py:.1f}" for px, py in pts) + " Z"
    for ox, h, place, lit, d in steps:
        x0, y0 = cx + ox, base
        top = [(x0, y0 - h - hh), (x0 + hw, y0 - h), (x0, y0 - h + hh), (x0 - hw, y0 - h)]
        left = [(x0 - hw, y0 - h), (x0, y0 - h + hh), (x0, y0 + hh), (x0 - hw, y0)]
        right = [(x0, y0 - h + hh), (x0 + hw, y0 - h), (x0 + hw, y0), (x0, y0 + hh)]
        s.g("lift", delay(d))
        s.path(P(left), "ink2", 1.1, "bg")
        s.path(P(right), "ink2", 1.1, "bg")
        s.path(P(top), "accent" if lit else "ink2", 1.1, "accent" if lit else "bg")
        s.text(x0 - hw / 2, y0 - h / 2 + hh / 2 + 4, str(place), "mono", round(11 * k, 1),
               "accent" if lit else "muted", anchor="middle")
        if lit:
            fx, fy = x0, y0 - h - hh + 4
            s.line(fx, fy, fx, fy - 30 * k, "ink2", 1.1)
            s.path(f"M{fx:.1f} {fy - 30 * k:.1f} L{fx + 18 * k:.1f} {fy - 25 * k:.1f} L{fx:.1f} {fy - 20 * k:.1f} Z",
                   "accent", 1, "accent", extra=' class="flag"')
        s.end()


SHOW_HACKATHON = False  # flip to True to bring back the ETHGlobal feature row and podium


def recognition(theme, compact):
    W = 480 if compact else 840
    desc = RECOG_DESC if SHOW_HACKATHON else ("Recognition. Dean's List. All-Rounder of the Year 2025. "
                                              "25+ students mentored. Event leadership.")
    s = SVG(W, theme, "Recognition", desc)
    p = 22 if compact else 28
    header(s, p, 46, "Recognition", "2025 — 2026", compact)
    s.line(p, 66, W - p, 66, "faint")
    if not SHOW_HACKATHON:
        if compact:
            y = 66
            for i, (tag, title, sub) in enumerate(RECOG):
                if i:
                    s.line(p, y, W - p, y, "faint")
                s.g("in", delay(.15 + i * .12))
                s.text(p, y + 32, tag, "mono", 12.5, "muted", ls=.6)
                s.text(p, y + 60, title, "sans-b", 19, "ink", ls=-.2)
                s.text(p, y + 86, sub, "sans", 16, "ink2")
                s.end()
                y += 104
            s.h = y + 6
        else:
            y0, colw = 66, (W - 2 * p) / 2
            for i, (tag, title, sub) in enumerate(RECOG):
                cx = p + (i % 2) * colw + (0 if i % 2 == 0 else 24)
                top = y0 + (i // 2) * 84
                s.g("in", delay(.15 + i * .12))
                s.text(cx, top + 30, tag, "mono", 10.5, "muted", ls=.6)
                s.text(cx, top + 54, title, "sans-b", 16, "ink", ls=-.2)
                s.text(cx, top + 74, sub, "sans", 13, "ink2")
                s.end()
                if i % 2 == 0:
                    s.line(p + colw, top + 14, p + colw, top + 74, "faint")
                if i == 1:
                    s.line(p, top + 84, W - p, top + 84, "faint")
            s.h = y0 + 2 * 84 + 14
    elif not compact:
        podium(s, 128, 172)
        tx = 260
        s.g("in", delay(.3))
        s.text(tx, 108, "HACKATHON", "mono", 11, "muted", ls=.6)
        s.rich(tx, 140, [("2nd Place", "sans-b", "accent"), ("  ETHGlobal Mumbai 2026", "sans-b", "ink")], 24, ls=-.5)
        s.text(tx, 166, "Arkiv Network Track", "sans", 14.5, "ink2")
        s.end()
        y0 = 214
        s.line(p, y0, W - p, y0, "faint")
        colw = (W - 2 * p) / 2
        for i, (tag, title, sub) in enumerate(RECOG):
            cx = p + (i % 2) * colw + (0 if i % 2 == 0 else 24)
            top = y0 + (i // 2) * 84
            s.g("in", delay(.45 + i * .12))
            s.text(cx, top + 30, tag, "mono", 10.5, "muted", ls=.6)
            s.text(cx, top + 54, title, "sans-b", 16, "ink", ls=-.2)
            s.text(cx, top + 74, sub, "sans", 13, "ink2")
            s.end()
            if i % 2 == 0:
                s.line(p + colw, top + 14, p + colw, top + 74, "faint")
            if i == 1:
                s.line(p, top + 84, W - p, top + 84, "faint")
        s.h = y0 + 2 * 84 + 14
    else:
        podium(s, W / 2, 186, 1.15)
        y = 250
        s.g("in", delay(.3))
        s.text(p, y, "HACKATHON", "mono", 13, "muted", ls=.6)
        s.text(p, y + 34, "2nd Place", "sans-b", 28, "accent", ls=-.5)
        s.text(p, y + 64, "ETHGlobal Mumbai 2026", "sans-b", 21, "ink", ls=-.3)
        s.text(p, y + 90, "Arkiv Network Track", "sans", 17, "ink2")
        s.end()
        y += 114
        for i, (tag, title, sub) in enumerate(RECOG):
            s.line(p, y, W - p, y, "faint")
            s.g("in", delay(.45 + i * .12))
            s.text(p, y + 32, tag, "mono", 12.5, "muted", ls=.6)
            s.text(p, y + 60, title, "sans-b", 19, "ink", ls=-.2)
            s.text(p, y + 86, sub, "sans", 16, "ink2")
            s.end()
            y += 104
        s.h = y + 6
    s.card(s.h - 1)
    return s


# ── off the keyboard: eight small drawings ─────────────────────────────────
def ic_design(s, x, y, k):
    P = lambda a, b: f"{x + a * k:.1f} {y + b * k:.1f}"
    s.rect(x - 32 * k, y - 22 * k, 64 * k, 44 * k, "none", "ink2", 1.1, rx=2)
    for a, b in ((-32, -22), (32, -22), (-32, 22), (32, 22)):
        s.rect(x + a * k - 2.5, y + b * k - 2.5, 5, 5, "bg", "ink2", 1)
    s.path(f"M{P(-22, 12)} C{P(-12, -22)} {P(10, 26)} {P(22, -10)}", "ink", 1.3,
           extra=' pathLength="100" stroke-dasharray="100" class="draw"')
    s.line(x + 22 * k, y - 10 * k, x + 30 * k, y - 20 * k, "muted", 1)
    s.circle(x + 30 * k, y - 20 * k, 2, "bg", "muted", 1)
    s.rect(x + 22 * k - 3, y - 10 * k - 3, 6, 6, "accent")


def ic_photo(s, x, y, k):
    P = lambda a, b: f"{x + a * k:.1f} {y + b * k:.1f}"
    s.path(f"M{P(-30, -14)} L{P(-12, -14)} L{P(-8, -22)} L{P(8, -22)} L{P(12, -14)} L{P(30, -14)} "
           f"L{P(30, 20)} L{P(-30, 20)} Z", "ink2", 1.1)
    s.circle(x, y + 3 * k, 12 * k, "none", "ink2", 1.1)
    s.circle(x, y + 3 * k, 6 * k, "none", "ink2", 1)
    s.g("flash")
    s.circle(x, y + 3 * k, 6 * k, "accent")
    for a in range(0, 360, 45):
        ca, sa = math.cos(math.radians(a)), math.sin(math.radians(a))
        s.line(x + 22 * k + ca * 4, y - 22 * k + sa * 4, x + 22 * k + ca * 8, y - 22 * k + sa * 8, "accent", 1.2)
    s.end()
    s.rect(x + 18 * k, y - 10 * k, 7 * k, 4 * k, "none", "ink2", 1)


def ic_sketch(s, x, y, k):
    P = lambda a, b: f"{x + a * k:.1f} {y + b * k:.1f}"
    s.path(f"M{P(-30, 16)} C{P(-22, 2)} {P(-16, 26)} {P(-6, 10)} S{P(8, 4)} {P(14, 16)} S{P(24, 10)} {P(28, 2)}",
           "ink", 1.2, extra=' pathLength="100" stroke-dasharray="100" class="draw"')
    s.g("pencil")
    s.path(f"M{P(28, 2)} L{P(24, -8)} L{P(38, -32)} L{P(44, -28)} L{P(30, -4)} Z", "ink2", 1.1, "bg")
    s.path(f"M{P(28, 2)} L{P(24, -8)} L{P(30, -4)} Z", "accent", 1, "accent")
    s.end()


def ic_travel(s, x, y, k):
    P = lambda a, b: f"{x + a * k:.1f} {y + b * k:.1f}"
    d = f"M{P(-32, 18)} Q{P(-4, -40)} {P(32, -2)}"
    s.path(d, "muted", 1, extra=' stroke-dasharray="2.5 4"')
    s.circle(x - 32 * k, y + 18 * k, 2.5, "ink2")
    s.circle(x + 32 * k, y - 11 * k, 6, "none", "ink2", 1.1)
    s.circle(x + 32 * k, y - 11 * k, 1.6, "ink2")
    s.line(x + 32 * k, y - 5 * k, x + 32 * k, y + 2 * k, "ink2", 1.1)
    s.add(f'<path d="M-5 -4 L7 0 L-5 4 L-2 0 Z" fill="{s.c("accent")}">'
          f'<animateMotion dur="3.6s" repeatCount="indefinite" rotate="auto" keyPoints="0;1;1" keyTimes="0;.8;1" '
          f'calcMode="linear" path="{d}"/></path>')


def ic_nature(s, x, y, k):
    P = lambda a, b: f"{x + a * k:.1f} {y + b * k:.1f}"
    for ox, h in ((-14, 34), (8, 26)):
        s.path(f"M{P(ox, -h + 14)} L{P(ox + 10, 2)} L{P(ox - 10, 2)} Z M{P(ox, -h + 4)} L{P(ox + 8, -8)} "
               f"L{P(ox - 8, -8)} Z", "ink2", 1.1, "bg")
        s.line(x + ox * k, y + 2 * k, x + ox * k, y + 10 * k, "ink2", 1.1)
    s.line(x - 34 * k, y + 10 * k, x + 34 * k, y + 10 * k, "ink2", 1.1)
    s.path(f"M{P(-2, 22)} C{P(10, 14)} {P(18, 22)} {P(30, 14)}", "muted", 1, extra=' stroke-dasharray="2 3"')
    s.g("leaf")
    s.path(f"M{P(26, -20)} c3 -4 8 -4 9 -1 c-3 3 -7 4 -9 1 Z", "accent", 1, "accent")
    s.end()


def ic_adventure(s, x, y, k):
    P = lambda a, b: f"{x + a * k:.1f} {y + b * k:.1f}"
    s.path(f"M{P(-34, 22)} L{P(-12, -6)} L{P(-2, 6)} L{P(12, -14)} L{P(34, 22)}", "ink2", 1.1)
    s.path(f"M{P(8, -8)} L{P(12, -14)} L{P(16, -8)}", "ink2", 1)
    s.g("glide")
    s.path(f"M{P(-20, -26)} Q{P(-8, -36)} {P(4, -26)}", "accent", 1.6)
    s.path(f"M{P(-20, -26)} L{P(-8, -12)} L{P(4, -26)}", "muted", .9)
    s.circle(x - 8 * k, y - 10 * k, 2.4, "ink2")
    s.end()


def ic_read(s, x, y, k):
    P = lambda a, b: f"{x + a * k:.1f} {y + b * k:.1f}"
    s.path(f"M{P(0, -12)} C{P(-10, -18)} {P(-24, -18)} {P(-32, -14)} L{P(-32, 18)} C{P(-24, 14)} {P(-10, 14)} "
           f"{P(0, 20)} C{P(10, 14)} {P(24, 14)} {P(32, 18)} L{P(32, -14)} C{P(24, -18)} {P(10, -18)} {P(0, -12)} "
           f"L{P(0, 20)}", "ink2", 1.1)
    for i in range(3):
        s.line(x - 26 * k, y + (-6 + i * 7) * k, x - 6 * k, y + (-4 + i * 7) * k, "rule", 1)
    s.g("page")
    s.path(f"M{P(0, -12)} C{P(10, -18)} {P(24, -18)} {P(30, -15)} L{P(30, 17)} C{P(24, 14)} {P(10, 14)} {P(0, 20)} Z",
           "ink2", 1, "bg")
    s.end()
    s.path(f"M{P(18, -16)} L{P(18, -2)} L{P(21, -5)} L{P(24, -2)} L{P(24, -16)}", "accent", 1.1, "accent")


def ic_build(s, x, y, k):
    def cube(ox, oy, a, lit):
        hw, hh = a * .866 * k, a * .5 * k
        X, Y = x + ox * k, y + oy * k
        P = lambda pts: "M" + " L".join(f"{px:.1f} {py:.1f}" for px, py in pts) + " Z"
        s.path(P([(X - hw, Y), (X, Y + hh), (X, Y + hh + a * k), (X - hw, Y + a * k)]), "ink2", 1.1, "bg")
        s.path(P([(X, Y + hh), (X + hw, Y), (X + hw, Y + a * k), (X, Y + hh + a * k)]), "ink2", 1.1, "bg")
        s.path(P([(X, Y - hh), (X + hw, Y), (X, Y + hh), (X - hw, Y)]), "accent" if lit else "ink2", 1.1,
               "accent" if lit else "bg")
    cube(-14, 4, 16, False)
    cube(14, 4, 16, False)
    s.g("drop")
    cube(0, -12, 16, True)
    s.end()


HOBBIES = [("Designing", "feel and detail", ic_design), ("Photography", "memories", ic_photo),
           ("Sketching", "portraits", ic_sketch), ("Travelling", "finding peace", ic_travel),
           ("Nature walks", "embracing life", ic_nature), ("Adventure sports", "thrill of living", ic_adventure),
           ("Reading", "imagination", ic_read), ("Building", "creativity", ic_build)]
OFF_DESC = ("Off the keyboard, as eight small animated line drawings: designing (a curve drawing itself on an "
            "artboard), photography (a camera flash), sketching (a pencil drawing a line), travelling (a plane on a "
            "dotted route), nature walks (pines and a falling leaf), adventure sports (a paraglider over peaks), "
            "reading (a page turning) and building (a block dropping onto a stack).")
OFF_CSS = ("@keyframes draw{0%{stroke-dashoffset:100}45%,85%{stroke-dashoffset:0}100%{stroke-dashoffset:-100}}"
           ".draw{animation:draw 4.2s ease-in-out infinite}"
           "@keyframes flash{0%,80%,100%{opacity:0}84%{opacity:1}92%{opacity:0}}.flash{animation:flash 3s infinite}"
           "@keyframes pencil{0%{transform:translate(-56px,14px)}45%,85%{transform:none}"
           "100%{transform:translate(-56px,14px)}}.pencil{animation:pencil 4.2s ease-in-out infinite}"
           "@keyframes leaf{0%{transform:translate(0,0) rotate(0);opacity:0}10%{opacity:1}"
           "100%{transform:translate(-14px,36px) rotate(-70deg);opacity:0}}"
           ".leaf{transform-box:fill-box;transform-origin:center;animation:leaf 3.4s ease-in infinite}"
           "@keyframes glide{0%,100%{transform:translate(-4px,2px)}50%{transform:translate(10px,-4px)}}"
           ".glide{animation:glide 4.8s ease-in-out infinite}"
           "@keyframes page{0%,30%{transform:scaleX(1)}55%,100%{transform:scaleX(-1)}}"
           ".page{transform-box:fill-box;transform-origin:left;animation:page 3.6s cubic-bezier(.6,0,.3,1) infinite}"
           "@keyframes drop{0%{transform:translateY(-22px);opacity:0}20%{opacity:1}45%{transform:none}"
           "52%{transform:translateY(-3px)}58%,88%{transform:none;opacity:1}100%{transform:none;opacity:0}}"
           ".drop{animation:drop 2.8s cubic-bezier(.5,0,.5,1) infinite}")


def offkeys(theme, compact):
    W = 480 if compact else 840
    s = SVG(W, theme, "Off the keyboard", OFF_DESC)
    s.css.append(OFF_CSS)
    p = 22 if compact else 28
    header(s, p, 46, "Off the keyboard", "eight frames", compact)
    s.line(p, 66, W - p, 66, "faint")
    cols = 2 if compact else 4
    cw = (W - 2 * p) / cols
    chh = 168 if compact else 148
    k = 1.25 if compact else 1.0
    for i, (name, tag, draw) in enumerate(HOBBIES):
        c, r = i % cols, i // cols
        x0, y0 = p + c * cw, 66 + r * chh
        cx = x0 + cw / 2
        s.g("in", delay(.15 + i * .08))
        draw(s, cx, y0 + (64 if compact else 58), k)
        s.text(cx, y0 + chh - (44 if compact else 40), name, "sans-b", 18 if compact else 14, "ink",
               anchor="middle", ls=-.2)
        s.text(cx, y0 + chh - 20, tag, "mono", 13 if compact else 10.5, "muted", anchor="middle")
        s.end()
        if c:
            s.line(x0, y0 + 18, x0, y0 + chh - 14, "faint")
        if r and c == 0:
            s.line(p, y0, W - p, y0, "faint")
    s.h = 66 + math.ceil(len(HOBBIES) / cols) * chh + 8
    s.card(s.h - 1)
    return s


# ── main ───────────────────────────────────────────────────────────────────
BUTTONS = [("linkedin", "LinkedIn"), ("x", "X"), ("email", "Email"), ("repos", "Repositories")]
PANELS = {"hero": hero, "work-head": work_head, "monsoonverse": monsoon, "more-head": index_head,
          "toolkit": toolkit, "recognition": recognition, "off-keyboard": offkeys}


def main():
    for old in ASSETS.glob("*.svg"):
        if not old.name.startswith("activity"):
            old.unlink()
    for theme in THEMES:
        for name, fn in PANELS.items():
            write(f"{name}-{theme}.svg", fn(theme, False))
            write(f"{name}-compact-{theme}.svg", fn(theme, True))
        for i in range(len(MORE)):
            write(f"more-{i + 1:02d}-{theme}.svg", index_row(theme, False, i))
            write(f"more-{i + 1:02d}-compact-{theme}.svg", index_row(theme, True, i))
        for slug, label in BUTTONS:
            write(f"btn-{slug}-{theme}.svg", button(theme, label))
    for p in sorted(ASSETS.glob("*.svg")):
        print(f"{p.stat().st_size / 1024:7.1f} KB  {p.name}")


if __name__ == "__main__":
    main()
