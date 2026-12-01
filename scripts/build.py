"""Draws every image in the profile README.

    python scripts/build.py

Writes light and dark, wide (880) and compact (480, for phones) SVGs into assets/.
Backgrounds are transparent so the art sits directly on GitHub's page.
Fonts (Inter Tight + JetBrains Mono) are subset per image and embedded as WOFF2,
so everything renders the same through GitHub's image proxy. Motion is plain CSS.
Needs: fonttools, brotli.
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

# ── palette (tuned for GitHub's #ffffff and #0d1117 page backgrounds) ──────
THEMES = {
    "light": dict(ink="#1F2328", ink2="#3D444D", muted="#6E7781", rule="#D8DEE4", line="#BFC7CF",
                  accent="#D4471C", cell0="#EBEFF2", film="#1F2328", hole="#FFFFFF", frame="#F6F8FA"),
    "dark": dict(ink="#E6EDF3", ink2="#C3CCD5", muted="#8B949E", rule="#262C34", line="#3D444D",
                 accent="#FF7A4D", cell0="#161B22", film="#2A3038", hole="#0D1117", frame="#11161D"),
}

# ── fonts: one sans family, one mono ───────────────────────────────────────
FONTS = {
    "sans":   ("InterTight[wght].ttf", 400, "-apple-system, 'Segoe UI', Helvetica, Arial, sans-serif"),
    "sans-b": ("InterTight[wght].ttf", 600, "-apple-system, 'Segoe UI', Helvetica, Arial, sans-serif"),
    "mono":   ("JetBrainsMono[wght].ttf", 400, "ui-monospace, Menlo, Consolas, monospace"),
}
_font_cache: dict[str, TTFont] = {}
_bytes_cache: dict[str, bytes] = {}


def font(key: str) -> TTFont:
    if key not in _font_cache:
        file, wght, _ = FONTS[key]
        f = instantiateVariableFont(TTFont(FONT_DIR / file), {"wght": wght}, updateFontNames=False)
        buf = io.BytesIO()
        f.save(buf)
        _bytes_cache[key] = buf.getvalue()
        _font_cache[key] = TTFont(io.BytesIO(_bytes_cache[key]))
    return _font_cache[key]


def measure(s: str, key: str, size: float, ls: float = 0.0) -> float:
    """Advance width without kerning (all text is drawn with kerning off)."""
    f = font(key)
    cmap, hmtx, upem = f.getBestCmap(), f["hmtx"], f["head"].unitsPerEm
    w = sum(hmtx[cmap[ord(c)]][0] if ord(c) in cmap else upem * .5 for c in s)
    return w * size / upem + ls * max(len(s) - 1, 0)


def woff2_b64(key: str, chars: set[str]) -> str:
    font(key)
    opts = subset.Options()
    opts.flavor = "woff2"
    opts.layout_features = []
    opts.name_IDs = []
    sub = subset.Subsetter(opts)
    f = TTFont(io.BytesIO(_bytes_cache[key]))
    sub.populate(text="".join(sorted(chars | {" "})))
    sub.subset(f)
    out = io.BytesIO()
    f.flavor = "woff2"
    f.save(out)
    return base64.b64encode(out.getvalue()).decode()


def wrap(s: str, key: str, size: float, maxw: float) -> list[str]:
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
            "@keyframes up{from{opacity:0;transform:translateY(12px)}to{opacity:1;transform:none}}"
            ".in{animation:up .9s cubic-bezier(.2,.8,.2,1) both}"
            "@keyframes blink{0%,49%{opacity:1}50%,100%{opacity:0}}"
            ".blink{animation:blink 1.05s steps(1) infinite}"
            "@keyframes draw{from{stroke-dashoffset:100}to{stroke-dashoffset:0}}"
            "@keyframes grow{from{transform:scaleX(0)}to{transform:scaleX(1)}}"
            ".grow{transform-box:fill-box;transform-origin:left;animation:grow 1.2s cubic-bezier(.6,0,.2,1) both}")


class SVG:
    def __init__(self, w, h, theme, title, desc):
        self.w, self.h, self.theme = w, h, theme
        self.P = THEMES[theme]
        self.title, self.desc = title, desc
        self.els: list[str] = []
        self.defs: list[str] = []
        self.css: list[str] = [BASE_CSS]
        self.used: dict[str, set[str]] = defaultdict(set)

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

    def text(self, x, y, s, key="sans", size=16, fill="ink", anchor="start", ls=0.0, extra=""):
        self.used[key].update(s)
        a = f' text-anchor="{anchor}"' if anchor != "start" else ""
        l = f' letter-spacing="{ls}"' if ls else ""
        self.add(f'<text x="{x:.1f}" y="{y:.1f}" font-family="{self.ff(key)}" font-size="{size}" '
                 f'fill="{self.c(fill)}"{a}{l}{extra}>{escape(s)}</text>')

    def rich(self, x, y, segs, key, size, ls=0.0, extra=""):
        """segs: [(text, fill)] in one font; fill None → outlined."""
        spans = []
        for t, fill in segs:
            self.used[key].update(t)
            paint = (f'fill="none" stroke="{self.c("ink")}" stroke-width="1.1"' if fill is None
                     else f'fill="{self.c(fill)}"')
            spans.append(f"<tspan {paint}>{escape(t)}</tspan>")
        l = f' letter-spacing="{ls}"' if ls else ""
        self.add(f'<text x="{x:.1f}" y="{y:.1f}" font-family="{self.ff(key)}" font-size="{size}"{l} '
                 f'xml:space="preserve"{extra}>{"".join(spans)}</text>')

    def line(self, x1, y1, x2, y2, stroke="rule", width=1, extra=""):
        self.add(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
                 f'stroke="{self.c(stroke)}" stroke-width="{width}"{extra}/>')

    def rect(self, x, y, w, h, fill="none", stroke=None, width=1, rx=0, extra=""):
        s = f' stroke="{self.c(stroke)}" stroke-width="{width}"' if stroke else ""
        self.add(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" '
                 f'fill="{self.c(fill)}"{s}{extra}/>')

    def circle(self, cx, cy, r, fill="none", stroke=None, width=1, extra=""):
        s = f' stroke="{self.c(stroke)}" stroke-width="{width}"' if stroke else ""
        self.add(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.2f}" fill="{self.c(fill)}"{s}{extra}/>')

    def path(self, d, stroke="ink", width=1.5, fill="none", extra=""):
        self.add(f'<path d="{d}" fill="{self.c(fill)}" stroke="{self.c(stroke)}" stroke-width="{width}" '
                 f'stroke-linecap="round" stroke-linejoin="round"{extra}/>')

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


# ── shared motifs ──────────────────────────────────────────────────────────
def brackets(s, x0, y0, x1, y1, L=20, stroke="muted", width=1.3):
    for x, y, dx, dy in ((x0, y0, 1, 1), (x1, y0, -1, 1), (x0, y1, 1, -1), (x1, y1, -1, -1)):
        s.path(f"M{x:.1f} {y+dy*L:.1f} L{x:.1f} {y:.1f} L{x+dx*L:.1f} {y:.1f}", stroke=stroke, width=width)


def chapter(s, pad, y, num, title, right, compact):
    s.g("in")
    s.text(pad, y, num, "mono", 13, "accent", ls=1)
    s.text(pad + 34, y, title, "sans-b", 30 if compact else 34, "ink", ls=-1)
    if right and not compact:
        s.text(s.w - pad, y, right, "mono", 11.5, "muted", anchor="end", ls=1.6)
    s.end()
    s.line(pad, y + 22, s.w - pad, y + 22, extra=' class="grow"')
    return y + 22


def fade_mask(s, mid, x, w, edge=0.07):
    s.defs.append(
        f'<linearGradient id="{mid}g" x1="0" x2="1" y1="0" y2="0">'
        f'<stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset="{edge}" stop-color="#fff"/>'
        f'<stop offset="{1-edge}" stop-color="#fff"/><stop offset="1" stop-color="#fff" stop-opacity="0"/>'
        f'</linearGradient><mask id="{mid}" maskUnits="userSpaceOnUse" x="{x}" y="0" width="{w}" height="4000">'
        f'<rect x="{x}" y="0" width="{w}" height="4000" fill="url(#{mid}g)"/></mask>')


# ── hero ───────────────────────────────────────────────────────────────────
HERO_DESC = ("Divijaa Arjun (she/her). Designer by heart. Developer in practice. Computer Science undergraduate "
             "at Scaler School of Technology and BITS Pilani, working across software engineering, AI engineering "
             "and UI/UX design.")
TAG = ("Designer by heart.", "Developer in practice.")


def typing(s, x, ys, size, period=10):
    """Types line 1, then line 2, holds, deletes both, loops. Monospace keeps steps exact."""
    cw = measure("M", "mono", size)
    n1, n2 = len(TAG[0]), len(TAG[1])
    W1, W2 = n1 * cw, n2 * cw
    for i, (y, ln) in enumerate(zip(ys, TAG)):
        s.defs.append(f'<clipPath id="ty{i}"><rect class="ty{i}" x="{x - 2:.1f}" y="{y - size * 1.05:.1f}" '
                      f'width="{len(ln) * cw + 4:.1f}" height="{size * 1.45:.1f}"/></clipPath>')
        s.text(x, y, ln, "mono", size, "ink", extra=f' clip-path="url(#ty{i})"')
    cwid, ch = cw * 0.62, size * 0.95
    for i, y in enumerate(ys):
        s.g("blink")
        s.rect(x + 1, y - ch * 0.82, cwid, ch, "accent", extra=f' class="cu{i}"')
        s.end()
    T = "transform:translateX"
    S = "animation-timing-function"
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


def hero(theme, compact):
    W = 480 if compact else 880
    s = SVG(W, 0, theme, "Divijaa Arjun — Designer by heart. Developer in practice.", HERO_DESC)
    s.css.append("@keyframes rise{from{transform:translateY(118%)}to{transform:none}}"
                 ".rise{animation:rise 1.1s cubic-bezier(.2,.8,.2,1) both}"
                 "@keyframes focus{0%{opacity:0;transform:scale(1.035)}60%{opacity:1}100%{opacity:1;transform:none}}"
                 ".bk{transform-origin:center;transform-box:view-box;animation:focus 1.2s cubic-bezier(.2,.8,.2,1) both}"
                 "@keyframes rec{0%,55%{opacity:1}56%,100%{opacity:.15}}.rec{animation:rec 1.6s steps(1) infinite}")
    if not compact:
        pad, H, size = 40, 392, 110
        s.h = H
        s.g("bk")
        brackets(s, 2, 2, W - 2, H - 2, L=24)
        s.end()
        s.text(pad, 46, "PORTFOLIO — VOL. 2026", "mono", 12, "muted", ls=2)
        rl = "FR 00 · DIVII2205"
        s.text(W - pad, 46, rl, "mono", 12, "muted", anchor="end", ls=2)
        s.circle(W - pad - measure(rl, "mono", 12, 2) - 14, 42, 4.2, "accent", extra=' class="rec"')
        name_y = 176
        s.defs.append(f'<clipPath id="nm"><rect x="0" y="{name_y - size}" width="{W}" height="{size * 1.25}"/></clipPath>')
        s.g(extra=' clip-path="url(#nm)"')
        x = pad - 5
        for i, word in enumerate(("Divijaa", "Arjun")):
            s.g("rise", delay(.15 + i * .14))
            s.text(x, name_y, word, "sans-b", size, "ink", ls=-5)
            s.end()
            x += measure(word + " ", "sans-b", size, -5) + 6
        s.end()
        s.g("in", delay(1.1))
        s.text(x + 4, 92, "(SHE/HER)", "mono", 12, "muted", ls=1.6)
        s.end()
        typing(s, pad, (252, 294), 28)
        s.line(pad, 330, W - pad, 330, extra=' class="grow" style="animation-delay:.5s"')
        s.g("in", delay(.9))
        s.text(pad, 362, "CS UNDERGRAD — SCALER SCHOOL OF TECHNOLOGY × BITS PILANI", "mono", 12, "muted", ls=1.2)
        s.text(W - pad, 362, "SWE / AI / UI·UX", "mono", 12, "accent", anchor="end", ls=1.2)
        s.end()
    else:
        pad, H, size = 24, 492, 94
        s.h = H
        s.g("bk")
        brackets(s, 2, 2, W - 2, H - 2, L=20)
        s.end()
        s.text(pad, 42, "PORTFOLIO — VOL. 2026", "mono", 13, "muted", ls=1.6)
        s.text(W - pad, 42, "FR 00", "mono", 13, "muted", anchor="end", ls=1.6)
        s.circle(W - pad - measure("FR 00", "mono", 13, 1.6) - 13, 37.5, 4.2, "accent", extra=' class="rec"')
        for i, (word, y) in enumerate((("Divijaa", 150), ("Arjun", 240))):
            s.defs.append(f'<clipPath id="nm{i}"><rect x="0" y="{y - size}" width="{W}" height="{size * 1.25}"/></clipPath>')
            s.g(extra=f' clip-path="url(#nm{i})"')
            s.g("rise", delay(.15 + i * .14))
            s.text(pad - 4, y, word, "sans-b", size, "ink", ls=-4)
            s.end()
            s.end()
        s.g("in", delay(1.1))
        s.text(pad + measure("Arjun", "sans-b", size, -4) + 12, 172, "(SHE/HER)", "mono", 13, "muted", ls=1.2)
        s.end()
        typing(s, pad, (306, 342), 21.5)
        s.line(pad, 380, W - pad, 380, extra=' class="grow" style="animation-delay:.5s"')
        s.g("in", delay(.9))
        s.text(pad, 412, "CS UNDERGRAD — SCALER SCHOOL", "mono", 13, "muted", ls=1)
        s.text(pad, 434, "OF TECHNOLOGY × BITS PILANI", "mono", 13, "muted", ls=1)
        s.text(pad, 466, "SWE / AI / UI·UX", "mono", 13, "accent", ls=1)
        s.end()
    return s


# ── link buttons ───────────────────────────────────────────────────────────
def button(theme, idx, label):
    lw = measure(label, "mono", 12.5, 1.4)
    w = round(16 + measure(idx, "mono", 11, 1) + 12 + lw + 12 + measure("↗", "mono", 13) + 16)
    s = SVG(w, 40, theme, label.title(), f"Link button: {label.title()}")
    s.css.append("@keyframes nudge{0%,70%,100%{transform:none}80%{transform:translate(2px,-2px)}}"
                 ".ar{animation:nudge 3s ease-in-out infinite}")
    s.rect(.75, .75, w - 1.5, 38.5, "none", "line", 1.2, rx=8)
    x = 16
    s.text(x, 25, idx, "mono", 11, "muted", ls=1)
    x += measure(idx, "mono", 11, 1) + 12
    s.text(x, 25, label, "mono", 12.5, "ink", ls=1.4)
    s.text(x + lw + 12, 25.5, "↗", "mono", 13, "accent", extra=' class="ar"')
    return s


# ── 01 practice ────────────────────────────────────────────────────────────
PRACTICE = [
    ("CURRENT", "Full Stack Developer", "Scaler",
     "Shipping features end to end, from the database to the interface.", "ENGINEERING", True),
    ("CURRENT", "Student Mentor", "Scaler School of Technology",
     "Mentoring 25+ students through code, projects and coursework.", "MENTORSHIP", True),
    ("PREVIOUSLY", "UI/UX Designer", "URX",
     "Where the design-first habit began: research, flows and interfaces in Figma.", "DESIGN", False),
]
PRACTICE_DESC = ("Experience. Full Stack Developer at Scaler (current). Student Mentor, mentoring 25+ students "
                 "(current). Previously UI/UX Designer at URX.")


def practice(theme, compact):
    W, pad = (480, 24) if compact else (880, 40)
    s = SVG(W, 0, theme, "01 — Practice", PRACTICE_DESC)
    s.css.append("@keyframes halo{0%{transform:scale(.6);opacity:.5}100%{transform:scale(2.4);opacity:0}}"
                 ".halo{transform-box:fill-box;transform-origin:center;animation:halo 2.2s ease-out infinite}")
    y = chapter(s, pad, 56, "01", "Practice", "EXPERIENCE · FR 01", compact)
    tx = pad + 40
    nodes = []
    small = 13 if compact else 11.5
    for i, (status, role, org, desc, cat, now) in enumerate(PRACTICE):
        top = y
        s.g("in", delay(.35 + i * .25))
        s.text(tx, top + 38, status, "mono", small, "accent" if now else "muted", ls=1.6)
        s.text(W - pad, top + 38, cat, "mono", small, "muted", anchor="end", ls=1.6)
        rs = 25 if compact else 28
        s.text(tx, top + 40 + rs + 4, role, "sans-b", rs, "ink", ls=-.6)
        nodes.append(top + 40 + rs - 5)
        yy = top + 40 + rs + 32
        if compact:
            s.text(tx, yy, org, "sans-b", 16, "ink2")
            for ln in wrap(desc, "sans", 16, W - pad - tx):
                yy += 23
                s.text(tx, yy, ln, "sans", 16, "muted")
        else:
            s.text(tx, yy, org, "sans-b", 15.5, "ink2")
            s.text(tx + measure(org, "sans-b", 15.5) + 10, yy, "— " + desc, "sans", 15.5, "muted")
        s.end()
        y = yy + 26
        if i < len(PRACTICE) - 1:
            s.line(tx, y, W - pad, y, extra=f' class="grow" style="{delay(.5 + i * .25)}"')
    nx = pad + 10
    s.line(nx, nodes[0], nx, nodes[-1], "line", 1.3,
           extra=' pathLength="100" stroke-dasharray="100" style="animation:draw 1.4s .3s cubic-bezier(.6,0,.2,1) both"')
    for i, ny in enumerate(nodes):
        now = PRACTICE[i][5]
        s.g("in", delay(.35 + i * .25))
        if now:
            s.circle(nx, ny, 6, "accent", extra=f' class="halo" style="{delay(i * .6)}"')
            s.circle(nx, ny, 5.5, "accent")
        else:
            s.circle(nx, ny, 5.5, "hole", "muted", 1.4)
        s.end()
    s.h = y + 12
    return s


# ── 02 MonsoonVerse ────────────────────────────────────────────────────────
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


def _mix(a, b, t):
    a, b = a.lstrip("#"), b.lstrip("#")
    return "#" + "".join(f"{round(int(a[i:i+2], 16) * (1 - t) + int(b[i:i+2], 16) * t):02X}" for i in (0, 2, 4))


def _rain(lon, lat):
    g = lambda x0, y0, sx, sy, a: a * math.exp(-(((lon - x0) / sx) ** 2 + ((lat - y0) / sy) ** 2))
    v = (g(73.8, 15.5, 1.6, 4.5, 1.0) + g(91.8, 25.6, 2.6, 1.8, 1.0) + g(86.0, 21.5, 3.0, 2.6, .75)
         + g(78.5, 23.0, 5.0, 3.5, .45) + g(77.0, 10.5, 1.5, 2.0, .5) - g(72.0, 27.0, 3.5, 3.0, .35))
    return max(0.0, min(1.0, v + 0.08 * math.sin(lon * 1.3 + lat * .7)))


def field(s, x0, y0, w, cols=36, rows=32, T=5.0):
    """Dot-matrix India; land dots pulse in a wave that sweeps north like monsoon onset."""
    cell = w / cols
    s.css.append("@keyframes wave{0%,100%{transform:scale(.85);opacity:.6}14%{transform:scale(1.3);opacity:1}}"
                 f".w{{transform-box:fill-box;transform-origin:center;animation:wave {T}s ease-in-out infinite}}"
                 "@keyframes sea{0%,100%{opacity:.15}50%{opacity:.7}}.sea{animation:sea 3.2s ease-in-out infinite}")
    for r in range(rows):
        for c in range(cols):
            lon, lat = 66.0 + c, 37.0 - r
            cx, cy = x0 + (c + .5) * cell, y0 + (r + .5) * cell
            if _inside(lon, lat, INDIA):
                t = _rain(lon, lat)
                col = _mix(s.P["muted"], s.P["accent"], min(1, t * 1.35))
                phase = ((lat - 8) * 0.11 + (lon - 68) * 0.025) % T
                s.circle(cx, cy, cell * (0.15 + 0.29 * t), col,
                         extra=f' class="w" style="animation-delay:{phase - T:.2f}s"')
            else:
                bay = math.exp(-(((lon - 88) / 4) ** 2 + ((lat - 15.5) / 4) ** 2))
                if bay > .25 and lat < 21.5:
                    s.circle(cx, cy, cell * 0.13, "accent",
                             extra=f' class="sea" style="animation-delay:{-(lon + lat) % 3.2:.2f}s"')
                else:
                    s.circle(cx, cy, cell * 0.07, "line")
    h = rows * cell
    s.line(x0, y0, x0 + w, y0, "accent", 1, extra=' opacity="0.6" class="scan"')
    s.css.append(f"@keyframes scan{{0%{{transform:translateY({h:.0f}px)}}100%{{transform:translateY(0)}}}}"
                 f".scan{{animation:scan {T}s linear infinite}}")
    return h


def day_counter(s, x, y, size, anchor, T=5.0, n=10):
    s.css.append(f"@keyframes slot{{0%,{100 / n - .01:.2f}%{{opacity:1}}{100 / n:.2f}%,100%{{opacity:0}}}}"
                 f".dc{{opacity:0;animation:slot {T}s step-end infinite}}")
    for i in range(n):
        s.text(x, y, f"SIM DAY {i + 1:02d}/{n}", "mono", size, "accent", anchor=anchor, ls=1.2,
               extra=f' class="dc" style="animation-delay:{i * T / n - T:.2f}s"')


MV_DESC = ("Selected work: MonsoonVerse, a neural digital twin of India's daily weather. A roughly 0.3M-parameter "
           "CPU model that reads the last three days and simulates the next thirty, so you can ask what-if questions. "
           "0.3 seconds per 10-day forecast, 92% of physics checks passed, twice the skill of a persistence baseline. "
           "Illustrated with an animated dot-matrix map of India on the model's 32 by 36 grid.")
MV_COPY = ("A neural digital twin of India's daily weather. It reads the last three days and simulates the "
           "next thirty, so you can ask what happens if the Bay of Bengal runs warmer or the monsoon winds weaken.")
MV_STATS = [("0.3M", "PARAMETERS, CPU ONLY"), ("0.3s", "PER 10-DAY FORECAST"),
            ("92%", "PHYSICS CHECKS PASSED"), ("2×", "SKILL VS. BASELINE")]


def monsoon(theme, compact):
    W, pad = (480, 24) if compact else (880, 40)
    s = SVG(W, 0, theme, "02 — Selected work: MonsoonVerse", MV_DESC)
    y = chapter(s, pad, 56, "02", "Selected work", "MONSOONVERSE · FR 02", compact)
    if not compact:
        s.g("in", delay(.2))
        s.text(pad, y + 44, "NEURAL WEATHER SIMULATION", "mono", 11.5, "accent", ls=1.8)
        s.text(pad - 3, y + 100, "MonsoonVerse", "sans-b", 56, "ink", ls=-2.4)
        s.end()
        yy = y + 138
        s.g("in", delay(.35))
        for ln in wrap(MV_COPY, "sans", 16.5, 390):
            s.text(pad, yy, ln, "sans", 16.5, "muted")
            yy += 25
        s.end()
        sy = yy + 24
        for i, (num, lab) in enumerate(MV_STATS):
            x, top = pad + (i % 2) * 200, sy + (i // 2) * 72
            s.g("in", delay(.5 + i * .12))
            s.line(x, top, x + 176, top, "line")
            s.text(x, top + 36, num, "sans-b", 30, "ink", ls=-1)
            s.text(x, top + 56, lab, "mono", 10.5, "muted", ls=1.2)
            s.end()
        fx, fy, fw = 488, y + 52, 352
        s.text(fx - 8, y + 30, "SCENARIO · BAY OF BENGAL +1.5 °C", "mono", 11, "muted", ls=1.4)
        fh = field(s, fx, fy, fw)
        brackets(s, fx - 8, fy - 8, fx + fw + 8, fy + fh + 8, L=12, stroke="line", width=1.1)
        s.text(fx - 8, fy + fh + 34, "32 × 36 GRID · ~110 KM", "mono", 11, "muted", ls=1.4)
        day_counter(s, fx + fw + 8, fy + fh + 34, 11, "end")
        fy2 = max(sy + 72 + 56, fy + fh + 34) + 30
    else:
        s.g("in", delay(.2))
        s.text(pad, y + 44, "NEURAL WEATHER SIMULATION", "mono", 13, "accent", ls=1.6)
        s.text(pad - 3, y + 100, "MonsoonVerse", "sans-b", 50, "ink", ls=-2)
        s.end()
        yy = y + 136
        s.g("in", delay(.35))
        for ln in wrap(MV_COPY, "sans", 17, W - 2 * pad):
            s.text(pad, yy, ln, "sans", 17, "muted")
            yy += 25
        s.end()
        s.text(pad, yy + 26, "SCENARIO · BAY +1.5 °C", "mono", 13, "muted", ls=1.2)
        fy = yy + 52
        fh = field(s, pad + 8, fy, W - 2 * pad - 16)
        brackets(s, pad, fy - 8, W - pad, fy + fh + 8, L=12, stroke="line", width=1.1)
        yy = fy + fh + 38
        s.text(pad, yy, "32 × 36 GRID", "mono", 13, "muted", ls=1.2)
        day_counter(s, W - pad, yy, 13, "end")
        sy = yy + 30
        for i, (num, lab) in enumerate(MV_STATS):
            x, top = pad + (i % 2) * 222, sy + (i // 2) * 82
            s.g("in", delay(.5 + i * .12))
            s.line(x, top, x + 204, top, "line")
            s.text(x, top + 40, num, "sans-b", 32, "ink", ls=-1)
            s.text(x, top + 62, lab, "mono", 12, "muted", ls=.4)
            s.end()
        fy2 = sy + 172
    s.line(pad, fy2, W - pad, fy2, extra=' class="grow"')
    s.text(pad, fy2 + 32, "READ THE REPOSITORY ↗", "mono", 12.5 if not compact else 13.5, "accent", ls=1.6)
    stack = "PYTHON · PYTORCH · STREAMLIT · DOCKER"
    if compact:
        s.text(pad, fy2 + 58, stack, "mono", 13, "muted", ls=.6)
        s.h = fy2 + 74
    else:
        s.text(W - pad, fy2 + 32, stack, "mono", 11.5, "muted", anchor="end", ls=1.4)
        s.h = fy2 + 48
    return s


# ── 03 toolkit: three tickers ──────────────────────────────────────────────
TICKERS = [  # items, font, size, style, px/s, direction
    (["C++", "Java", "Python", "JavaScript", "TypeScript", "SQL", "Gemini API", "RAG", "Multi-Agent Systems"],
     "sans-b", 46, "solid", 38, -1),
    (["React", "Next.js", "Node.js", "Express", "Spring Boot", "FastAPI", "Tailwind", "Qdrant"],
     "sans-b", 46, "outline", 30, 1),
    (["POSTGRESQL", "MYSQL", "MONGODB", "DOCKER", "KUBERNETES", "GCP", "GIT", "LINUX", "FIGMA", "UI/UX",
      "PROTOTYPING"], "mono", 15, "mono", 46, -1),
]
TOOLKIT_DESC = ("Toolkit, as scrolling tickers. Languages: C++, Java, Python, JavaScript, TypeScript, SQL. "
                "AI: Gemini API, RAG, Multi-Agent Systems, Qdrant. Frameworks: React, Next.js, Node.js, Express, "
                "Spring Boot, FastAPI, Tailwind. Data, infra and design: PostgreSQL, MySQL, MongoDB, Docker, "
                "Kubernetes, GCP, Git, Linux, Figma, UI/UX, prototyping.")


def toolkit(theme, compact):
    W, pad = (480, 24) if compact else (880, 40)
    s = SVG(W, 0, theme, "03 — Toolkit", TOOLKIT_DESC)
    y = chapter(s, pad, 56, "03", "Toolkit", "TOOLS OF THE TRADE · FR 03", compact)
    fade_mask(s, "fm", 0, W)
    y += 30
    s.g(extra=' mask="url(#fm)"')
    for i, (items, key, size, style, speed, direction) in enumerate(TICKERS):
        if compact:
            size = 36 if key != "mono" else 14
        ls = 2.0 if key == "mono" else -1.2
        sep = "   ·   " if key == "mono" else "  /  "
        segs = []
        for it in items:
            segs += [(it, {"solid": "ink", "outline": None, "mono": "muted"}[style]), (sep, "accent")]
        base = "".join(t for t, _ in segs)
        period = measure(base, key, size) + ls * len(base)
        reps = math.ceil(W / period) + 1
        y += size + (14 if key == "mono" else 4)
        cls = f"tk{i}"
        dur = period / speed
        frm, to = ("0", f"-{period:.2f}px") if direction < 0 else (f"-{period:.2f}px", "0")
        s.css.append(f"@keyframes {cls}{{from{{transform:translateX({frm})}}to{{transform:translateX({to})}}}}"
                     f".{cls}{{animation:{cls} {dur:.1f}s linear infinite}}")
        s.rich(0, y, segs * reps, key, size, ls=ls, extra=f' class="{cls}"')
        y += 10
    s.end()
    y += 26
    s.line(pad, y, W - pad, y, extra=' class="grow"')
    s.text(pad, y + 30, "+ WHATEVER THE NEXT PROBLEM CALLS FOR", "mono", 13 if compact else 11.5, "muted", ls=1.6)
    s.h = y + 44
    return s


# ── 04 recognition ─────────────────────────────────────────────────────────
RECOG = [
    ([("2nd Place", "accent"), (", ETHGlobal Mumbai 2026", "ink")], "Arkiv Network Track"),
    ([("Dean's List", "ink")], "Academic distinction"),
    ([("All-Rounder of the Year 2025", "ink")], "Recognised across academics, tech and campus life"),
    ([("25+", "accent"), (" students mentored", "ink")], "One-on-one guidance as a Student Mentor"),
    ([("Leading college events", "ink")], "Organising teams and events on campus"),
]
RECOG_DESC = ("Recognition. 2nd Place at ETHGlobal Mumbai 2026, Arkiv Network Track, shown as a rotating badge. "
              "Dean's List. All-Rounder of the Year 2025. 25+ students mentored. Leadership in college events.")


def badge(s, cx, cy, R):
    ring = R - 16
    rid = "ring"
    s.defs.append(f'<path id="{rid}" d="M{cx - ring:.1f} {cy:.1f} a{ring} {ring} 0 1 1 {2 * ring} 0 '
                  f'a{ring} {ring} 0 1 1 {-2 * ring} 0"/>')
    label = "ETHGLOBAL MUMBAI 2026 · ARKIV NETWORK TRACK · " * 2
    size = 10.5
    ls = (2 * math.pi * ring - measure(label, "mono", size)) / len(label)
    s.used["mono"].update(label)
    s.css.append("@keyframes spin{to{transform:rotate(360deg)}}"
                 f".spin{{transform-origin:{cx:.1f}px {cy:.1f}px;animation:spin 26s linear infinite}}"
                 "@keyframes pop{0%{opacity:0;transform:scale(.6)}100%{opacity:1;transform:none}}"
                 f".pop{{transform-origin:{cx:.1f}px {cy:.1f}px;animation:pop 1s .4s cubic-bezier(.2,1.4,.4,1) both}}")
    s.g("pop")
    s.circle(cx, cy, R, "none", "line", 1.1)
    s.circle(cx, cy, R - 32, "none", "rule", 1, extra=' stroke-dasharray="2 5"')
    s.g("spin")
    s.add(f'<text font-family="{s.ff("mono")}" font-size="{size}" letter-spacing="{ls:.2f}" fill="{s.c("ink2")}">'
          f'<textPath href="#{rid}" xlink:href="#{rid}">{escape(label)}</textPath></text>')
    s.end()
    s.text(cx, cy + 14, "2nd", "sans-b", round(R * 0.5), "accent", anchor="middle", ls=-2)
    s.text(cx, cy + 36, "PLACE", "mono", 11, "muted", anchor="middle", ls=3)
    s.end()


def recognition(theme, compact):
    W, pad = (480, 24) if compact else (880, 40)
    s = SVG(W, 0, theme, "04 — Recognition", RECOG_DESC)
    y = chapter(s, pad, 56, "04", "Recognition", "LEDGER · FR 04", compact)
    if compact:
        badge(s, W / 2, y + 120, 98)
        y += 240
        right = W - pad
    else:
        badge(s, W - pad - 118, y + 172, 118)
        right = W - pad - 290
    for i, (segs, sub) in enumerate(RECOG):
        s.g("in", delay(.3 + i * .15))
        s.text(pad, y + 42, f"{i + 1:02d}", "mono", 12.5 if compact else 11.5, "accent" if i == 0 else "muted", ls=1.2)
        tx = pad + (40 if compact else 48)
        size = 22 if compact else 24
        s.rich(tx, y + 43, segs, "sans-b", size, ls=-.5)
        s.text(tx, y + 68, sub, "sans", 15, "muted")
        s.end()
        y += 86 if compact else 82
        if i < len(RECOG) - 1:
            s.line(tx, y, right, y, extra=f' class="grow" style="{delay(.4 + i * .15)}"')
    s.h = y + 14
    return s


# ── 06 off the keyboard: an advancing film strip ───────────────────────────
def _camera(s, cx, cy, k):
    p = lambda x, y: f"{cx + x * k:.1f} {cy + y * k:.1f}"
    s.path(f"M{p(-44,-20)} L{p(-18,-20)} L{p(-12,-32)} L{p(12,-32)} L{p(18,-20)} L{p(44,-20)} "
           f"L{p(44,32)} L{p(-44,32)} Z", width=1.6)
    s.circle(cx, cy + 6 * k, 18 * k, stroke="ink", width=1.6)
    s.circle(cx, cy + 6 * k, 9 * k, stroke="ink", width=1.2)
    s.circle(cx - 4 * k, cy + 2 * k, 2.6 * k, "accent")
    s.rect(cx + 28 * k, cy - 13 * k, 9 * k, 5 * k, stroke="ink", width=1.2)
    s.g("flash")
    fx, fy = cx + 32.5 * k, cy - 22 * k
    for a in range(0, 360, 45):
        r0, r1 = 6 * k, 13 * k
        ca, sa = math.cos(math.radians(a)), math.sin(math.radians(a))
        s.line(fx + ca * r0, fy + sa * r0, fx + ca * r1, fy + sa * r1, "accent", 1.6)
    s.end()


def _pen(s, cx, cy, k):
    p = lambda x, y: (cx + x * k, cy + y * k)
    a, c1, c2, b = p(-44, 26), p(-26, -40), p(22, 46), p(44, -26)
    s.line(*a, *c1, "muted", 1)
    s.line(*b, *c2, "muted", 1)
    s.path(f"M{a[0]:.1f} {a[1]:.1f} C{c1[0]:.1f} {c1[1]:.1f} {c2[0]:.1f} {c2[1]:.1f} {b[0]:.1f} {b[1]:.1f}",
           width=1.8, extra=' pathLength="100" stroke-dasharray="100" class="pen"')
    for q in (c1, c2):
        s.circle(*q, 3.2 * k, "frame", "ink", 1.2)
    s.rect(a[0] - 4.5 * k, a[1] - 4.5 * k, 9 * k, 9 * k, "frame", "ink", 1.3)
    s.rect(b[0] - 4.5 * k, b[1] - 4.5 * k, 9 * k, 9 * k, "accent", "accent", 1.3)


def _travel(s, cx, cy, k):
    p = lambda x, y: f"{cx + x * k:.1f} {cy + y * k:.1f}"
    s.g("sun")
    s.circle(cx + 26 * k, cy - 22 * k, 9 * k, "accent")
    s.end()
    s.path(f"M{p(-46,30)} L{p(-20,-4)} L{p(-6,12)} L{p(12,-18)} L{p(46,30)} Z", fill="frame", width=1.6)
    s.path(f"M{p(-12,6)} L{p(-6,12)} M{p(6,-8)} L{p(12,-18)} L{p(18,-8)}", width=1.2)
    s.line(cx - 50 * k, cy + 30 * k, cx + 50 * k, cy + 30 * k, "ink", 1.6)
    s.path(f"M{p(-40,40)} Q{p(0,52)} {p(38,38)}", stroke="muted", width=1.2,
           extra=' stroke-dasharray="3 4" class="route"')


def _build(s, cx, cy, k):
    def cube(ox, oy, a, top_fill):
        h = a * 0.866
        P = lambda x, y: f"{cx + (ox + x) * k:.1f} {cy + (oy + y) * k:.1f}"
        s.path(f"M{P(0,-a)} L{P(h,-a/2)} L{P(0,0)} L{P(-h,-a/2)} Z", fill=top_fill, width=1.5)
        s.path(f"M{P(-h,-a/2)} L{P(0,0)} L{P(0,a)} L{P(-h,a/2)} Z", fill="frame", width=1.5)
        s.path(f"M{P(0,0)} L{P(h,-a/2)} L{P(h,a/2)} L{P(0,a)} Z", fill="frame", width=1.5)
    cube(10, 10, 30, "accent")
    s.g("bob")
    cube(-30, 4, 15, "frame")
    s.end()


OFF = [("Photography", "FR 12 · ƒ/2 · 1/500s", _camera), ("Designing", "FR 13 · PEN TOOL", _pen),
       ("Travelling", "FR 14 · ANY DIRECTION", _travel), ("Building", "FR 15 · FROM SCRATCH", _build)]
OFF_DESC = ("Off the keyboard: an advancing film strip with four frames — photography (a camera with a flash), "
            "designing (a bezier curve drawing itself), travelling (mountains under a rising sun) and building "
            "(stacked isometric blocks). The photography frame is circled in red grease pencil, as a select.")
OFF_CSS = ("@keyframes flash{0%,82%,100%{opacity:0}86%{opacity:1}92%{opacity:0}}.flash{animation:flash 3.2s infinite}"
           "@keyframes pen{0%{stroke-dashoffset:100}45%,85%{stroke-dashoffset:0}100%{stroke-dashoffset:-100}}"
           ".pen{animation:pen 4s ease-in-out infinite}"
           "@keyframes sun{from{transform:translateY(12px)}to{transform:translateY(-3px)}}"
           ".sun{animation:sun 3s ease-in-out infinite alternate}"
           "@keyframes route{to{stroke-dashoffset:-28}}.route{animation:route 2s linear infinite}"
           "@keyframes bob{from{transform:translateY(-9px)}to{transform:translateY(0)}}"
           ".bob{animation:bob 1.4s cubic-bezier(.5,0,.5,1) infinite alternate}"
           "@keyframes grease{0%,8%{stroke-dashoffset:100}30%,100%{stroke-dashoffset:0}}"
           ".grease{animation:grease 6s ease-out infinite}")


def offkeys(theme, compact):
    W, pad = (480, 24) if compact else (880, 40)
    s = SVG(W, 0, theme, "06 — Off the keyboard", OFF_DESC)
    s.css.append(OFF_CSS)
    y = chapter(s, pad, 56, "06", "Off the keyboard", "CONTACT SHEET · FR 06", compact)
    fw, fh, gap, k = (176, 150, 16, .92) if compact else (180, 160, 16, 1.0)
    U = fw + gap
    band = 26
    top = y + 36
    loop = 4 * U
    nholes = round(U / 22)
    hp = U / nholes
    fade_mask(s, "om", 0, W, edge=.06)
    s.css.append(f"@keyframes adv{{from{{transform:translateX(0)}}to{{transform:translateX(-{loop}px)}}}}"
                 f".adv{{animation:adv {loop / 26:.1f}s linear infinite}}")
    s.g(extra=' mask="url(#om)"')
    s.g("adv")
    copies = math.ceil(W / loop) + 1
    for c in range(copies):
        for j, (name, meta, draw) in enumerate(OFF):
            x = c * loop + j * U
            s.rect(x, top, U, fh + 2 * band, "film")
            for h in range(nholes):
                hx = x + (h + .5) * hp
                for by in (top + band / 2, top + fh + band * 1.5):
                    s.rect(hx - 5, by - 4, 10, 8, "hole", rx=1.8)
            fx = x + gap / 2
            s.rect(fx, top + band, fw, fh, "frame", rx=2)
            draw(s, fx + fw / 2, top + band + fh / 2, k)
            s.text(fx + fw / 2, top + fh + 2 * band + 38, name, "sans-b", 21 if compact else 22, "ink",
                   anchor="middle", ls=-.4)
            s.text(fx + fw / 2, top + fh + 2 * band + 62, meta, "mono", 12 if compact else 11, "muted",
                   anchor="middle", ls=1)
    for c in range(copies):  # grease-pencil selects, drawn last so later frames don't cover them
        fx = c * loop + gap / 2
        cx, cy = fx + fw / 2, top + band + fh / 2
        rx, ry = fw * 0.6, fh * 0.64
        pts = []
        for i in range(76):
            t = -0.35 + i / 70 * (2 * math.pi + 0.7)
            wob = 1 + 0.035 * math.sin(3 * t + 1) + 0.02 * math.sin(7 * t)
            pts.append((cx + rx * wob * (1 + .06 * i / 75) * math.cos(t),
                        cy + ry * wob * math.sin(t) - 2 * i / 75))
        d = "M" + " L".join(f"{px:.1f} {py:.1f}" for px, py in pts)
        s.path(d, stroke="accent", width=2.6, extra=f' pathLength="100" stroke-dasharray="100" '
               f'class="grease" transform="rotate(-4 {cx:.1f} {cy:.1f})"')
    s.end()
    s.end()
    s.h = top + fh + 2 * band + 80
    return s


# ── main ───────────────────────────────────────────────────────────────────
BUTTONS = [("linkedin", "01", "LINKEDIN"), ("github", "02", "GITHUB"), ("x", "03", "X"), ("email", "04", "EMAIL")]
PANELS = {"hero": hero, "practice": practice, "monsoonverse": monsoon,
          "toolkit": toolkit, "recognition": recognition, "off-keyboard": offkeys}


def main():
    for theme in THEMES:
        for name, fn in PANELS.items():
            write(f"{name}-{theme}.svg", fn(theme, False))
            write(f"{name}-compact-{theme}.svg", fn(theme, True))
        for slug, idx, label in BUTTONS:
            write(f"btn-{slug}-{theme}.svg", button(theme, idx, label))
    for p in sorted(ASSETS.glob("*.svg")):
        print(f"{p.stat().st_size / 1024:7.1f} KB  {p.name}")


if __name__ == "__main__":
    main()
