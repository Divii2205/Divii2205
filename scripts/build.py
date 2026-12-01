"""Draws every image in the profile README.

    python scripts/build.py

Writes light and dark (and, where needed, wide and compact) SVGs into assets/.
Fonts are subset per image and embedded as WOFF2, so the art renders the same
through GitHub's image proxy as it does locally. Needs: fonttools, brotli.
"""
from __future__ import annotations

import base64
import io
import math
import random
from collections import defaultdict
from pathlib import Path
from xml.sax.saxutils import escape

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
FONT_DIR = Path(__file__).resolve().parent / "fonts"

# ── palette ────────────────────────────────────────────────────────────────
THEMES = {
    "light": dict(paper="#F4F1EA", ink="#171614", ink2="#3B3934", muted="#857F75",
                  rule="#DCD6CA", line="#BDB6A8", accent="#D4471C",
                  film="#1B1A18", hole="#F4F1EA", frame="#FBF9F4"),
    "dark": dict(paper="#0F0F0E", ink="#EDE9E1", ink2="#C9C4BA", muted="#86817A",
                 rule="#2A2826", line="#45413C", accent="#FF6A3D",
                 film="#34312C", hole="#0F0F0E", frame="#141413"),
}

# ── fonts ──────────────────────────────────────────────────────────────────
FONTS = {  # key: (file, wght for variable fonts, fallback stack)
    "serif":   ("InstrumentSerif-Regular.ttf", None, "Georgia, 'Times New Roman', serif"),
    "serif-i": ("InstrumentSerif-Italic.ttf", None, "Georgia, 'Times New Roman', serif"),
    "mono":    ("JetBrainsMono[wght].ttf", 400, "ui-monospace, Menlo, Consolas, monospace"),
    "mono-m":  ("JetBrainsMono[wght].ttf", 600, "ui-monospace, Menlo, Consolas, monospace"),
    "sans":    ("InterTight[wght].ttf", 400, "-apple-system, 'Segoe UI', Helvetica, Arial, sans-serif"),
    "sans-m":  ("InterTight[wght].ttf", 500, "-apple-system, 'Segoe UI', Helvetica, Arial, sans-serif"),
}
_font_cache: dict[str, TTFont] = {}


def font(key: str) -> TTFont:
    if key not in _font_cache:
        file, wght, _ = FONTS[key]
        f = TTFont(FONT_DIR / file)
        if wght is not None:
            f = instantiateVariableFont(f, {"wght": wght}, updateFontNames=False)
        buf = io.BytesIO()
        f.save(buf)
        buf.seek(0)
        _font_cache[key] = TTFont(buf)
    return _font_cache[key]


def measure(s: str, key: str, size: float, ls: float = 0.0) -> float:
    f = font(key)
    cmap, hmtx = f.getBestCmap(), f["hmtx"]
    upem = f["head"].unitsPerEm
    w = 0
    for ch in s:
        g = cmap.get(ord(ch))
        w += hmtx[g][0] if g else upem * 0.5
    return w * size / upem + ls * max(len(s) - 1, 0)


def has_glyph(key: str, ch: str) -> bool:
    return ord(ch) in font(key).getBestCmap()


def woff2_b64(key: str, chars: set[str]) -> str:
    opts = subset.Options()
    opts.flavor = "woff2"
    opts.layout_features = ["kern", "liga", "calt"]
    opts.name_IDs = []
    opts.notdef_outline = True
    sub = subset.Subsetter(opts)
    f = TTFont(io.BytesIO(_font_bytes(key)))
    sub.populate(text="".join(sorted(chars | {" "})))
    sub.subset(f)
    out = io.BytesIO()
    f.flavor = "woff2"
    f.save(out)
    return base64.b64encode(out.getvalue()).decode()


def _font_bytes(key: str) -> bytes:
    buf = io.BytesIO()
    font(key).save(buf)
    return buf.getvalue()


def wrap(s: str, key: str, size: float, maxw: float, ls: float = 0.0) -> list[str]:
    lines, cur = [], ""
    for word in s.split():
        trial = f"{cur} {word}".strip()
        if cur and measure(trial, key, size, ls) > maxw:
            lines.append(cur)
            cur = word
        else:
            cur = trial
    if cur:
        lines.append(cur)
    return lines


# ── svg builder ────────────────────────────────────────────────────────────
class SVG:
    def __init__(self, w: float, h: float, theme: str, title: str, desc: str, frame: bool = True):
        self.w, self.h, self.theme, self.frame = w, h, theme, frame
        self.P = THEMES[theme]
        self.title, self.desc = title, desc
        self.els: list[str] = []
        self.used: dict[str, set[str]] = defaultdict(set)
        self.css: list[str] = []
        self.motion: list[str] = []

    def c(self, token: str) -> str:
        return self.P.get(token, token)

    def add(self, s: str):
        self.els.append(s)

    def text(self, x, y, s, key="sans", size=16, fill="ink", anchor="start",
             ls=0.0, opacity=None, extra=""):
        self.used[key].update(s)
        a = f' text-anchor="{anchor}"' if anchor != "start" else ""
        l = f' letter-spacing="{ls}"' if ls else ""
        o = f' opacity="{opacity}"' if opacity is not None else ""
        self.add(f'<text x="{x:.1f}" y="{y:.1f}" font-family="{self.ff(key)}" '
                 f'font-size="{size}" fill="{self.c(fill)}"{a}{l}{o}{extra}>{escape(s)}</text>')

    def rich(self, x, y, segs, size=16, anchor="start", ls=0.0):
        """segs: list of (text, font key, fill token)."""
        spans = []
        for s, key, fill in segs:
            self.used[key].update(s)
            spans.append(f'<tspan font-family="{self.ff(key)}" fill="{self.c(fill)}">{escape(s)}</tspan>')
        a = f' text-anchor="{anchor}"' if anchor != "start" else ""
        l = f' letter-spacing="{ls}"' if ls else ""
        self.add(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}"{a}{l} xml:space="preserve">{"".join(spans)}</text>')

    def ff(self, key):
        return f"da-{key}, {FONTS[key][2]}".replace('"', "'")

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
        self.add(f'<path d="{d}" fill="{self.c(fill)}" stroke="{self.c(stroke)}" '
                 f'stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round"{extra}/>')

    def render(self) -> str:
        faces = []
        for key, chars in sorted(self.used.items()):
            faces.append(f"@font-face{{font-family:'da-{key}';"
                         f"src:url(data:font/woff2;base64,{woff2_b64(key, chars)}) format('woff2');}}")
        css = "".join(faces) + "".join(self.css)
        if self.motion:
            css += "@media (prefers-reduced-motion: no-preference){" + "".join(self.motion) + "}"
        w, h = self.w, self.h
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
                f'viewBox="0 0 {w} {h}" role="img" aria-labelledby="t d">'
                f'<title id="t">{escape(self.title)}</title><desc id="d">{escape(self.desc)}</desc>'
                f'<style>{css}</style>'
                + (f'<rect x="0.5" y="0.5" width="{w-1}" height="{h-1}" rx="14" '
                   f'fill="{self.P["paper"]}" stroke="{self.P["rule"]}"/>' if self.frame else "")
                + "".join(self.els) + "</svg>\n")


def write(name: str, svg: SVG):
    ASSETS.mkdir(exist_ok=True)
    (ASSETS / name).write_text(svg.render(), encoding="utf-8")


# ── shared motifs ──────────────────────────────────────────────────────────
def brackets(s: SVG, x0, y0, x1, y1, L=20, stroke="muted", width=1.25):
    for (x, y, dx, dy) in ((x0, y0, 1, 1), (x1, y0, -1, 1), (x0, y1, 1, -1), (x1, y1, -1, -1)):
        s.path(f"M{x:.1f} {y+dy*L:.1f} L{x:.1f} {y:.1f} L{x+dx*L:.1f} {y:.1f}", stroke=stroke, width=width)


def chapter(s: SVG, pad, y, num, title, right, size=44):
    """'01  Practice ............ RIGHT LABEL' + hairline. Returns hairline y."""
    s.text(pad, y, num, "mono-m", 13, "accent", ls=1)
    s.text(pad + 36, y, title, "serif-i", size, "ink")
    if right:
        s.text(s.w - pad, y, right, "mono", 11, "muted", anchor="end", ls=1.6)
    s.line(pad, y + 22, s.w - pad, y + 22)
    return y + 22


def F(ch_ok: str, fallback: str, key="mono") -> str:
    return ch_ok if all(has_glyph(key, c) for c in ch_ok if c.strip()) else fallback


# ── hero ───────────────────────────────────────────────────────────────────
HERO_DESC = ("Divijaa Arjun (she/her). Designer by heart. Developer in practice. "
             "Computer Science undergraduate at Scaler School of Technology and BITS Pilani, "
             "working across software engineering, AI engineering and UI/UX design.")


def hero(theme, compact):
    fstop = F("ƒ", "f")
    if not compact:
        s = SVG(880, 430, theme, "Divijaa Arjun — Designer by heart. Developer in practice.", HERO_DESC)
        pad, W = 48, 880
        brackets(s, 18, 18, W - 18, 412)
        s.text(pad, 60, "PORTFOLIO — VOL. 2026", "mono", 11, "muted", ls=2)
        rl = "FR 00 · DIVII2205"
        s.text(W - pad, 60, rl, "mono", 11, "muted", anchor="end", ls=2)
        rx = W - pad - measure(rl, "mono", 11, 2) - 14
        s.circle(rx, 56, 4, "accent", extra=' class="rec"')
        s.line(pad, 80, W - pad, 80)
        name = "Divijaa Arjun"
        size = 112
        s.text(pad - 4, 204, name, "serif", size, "ink", ls=-1.5)
        nx = pad - 4 + measure(name, "serif", size, -1.5)
        s.text(nx + 14, 132, "(SHE/HER)", "mono", 11, "muted", ls=1.5)
        s.line(pad, 240, W - pad, 240)
        s.text(pad, 298, "Designer by heart.", "serif-i", 42, "ink")
        dev = "Developer in practice."
        s.text(pad, 340, dev, "mono", 23, "ink2")
        cx = pad + measure(dev, "mono", 23) + 8
        s.rect(cx, 322, 12, 22, "accent", extra=' class="cur"')
        s.line(560, 262, 560, 350)
        mx = 588
        s.text(mx, 276, "STUDYING", "mono", 10.5, "muted", ls=1.6)
        s.text(mx, 301, "Computer Science", "sans-m", 16, "ink")
        s.text(mx, 323, "Scaler School of Technology", "sans", 14.5, "muted")
        s.text(mx, 343, "& BITS Pilani", "sans", 14.5, "muted")
        s.line(pad, 368, W - pad, 368)
        s.text(pad, 394, "SOFTWARE  /  AI ENGINEERING  /  UI·UX DESIGN", "mono", 11, "muted", ls=1.6)
        s.text(W - pad, 394, f"{fstop}/1.8 · 1/250s · ISO 200", "mono", 11, "muted", anchor="end", ls=1.2)
    else:
        s = SVG(480, 600, theme, "Divijaa Arjun — Designer by heart. Developer in practice.", HERO_DESC)
        pad, W = 32, 480
        brackets(s, 14, 14, W - 14, 586, L=18)
        s.text(pad, 52, "PORTFOLIO — VOL. 2026", "mono", 12.5, "muted", ls=1.6)
        s.text(W - pad, 52, "FR 00", "mono", 12.5, "muted", anchor="end", ls=1.6)
        s.circle(W - pad - measure("FR 00", "mono", 12.5, 1.6) - 13, 47.5, 4, "accent", extra=' class="rec"')
        s.line(pad, 72, W - pad, 72)
        s.text(pad - 3, 170, "Divijaa", "serif", 100, "ink", ls=-1.5)
        s.text(pad - 3, 254, "Arjun", "serif", 100, "ink", ls=-1.5)
        ax = pad - 3 + measure("Arjun", "serif", 100, -1.5)
        s.text(ax + 12, 196, "(SHE/HER)", "mono", 12.5, "muted", ls=1.2)
        s.line(pad, 290, W - pad, 290)
        s.text(pad, 346, "Designer by heart.", "serif-i", 40, "ink")
        dev = "Developer in practice."
        s.text(pad, 386, dev, "mono", 21, "ink2")
        s.rect(pad + measure(dev, "mono", 21) + 7, 369, 11, 20, "accent", extra=' class="cur"')
        s.line(pad, 418, W - pad, 418)
        s.text(pad, 450, "STUDYING", "mono", 12.5, "muted", ls=1.6)
        s.text(pad, 478, "Computer Science", "sans-m", 19, "ink")
        s.text(pad, 504, "Scaler School of Technology & BITS Pilani", "sans", 16, "muted")
        s.line(pad, 532, W - pad, 532)
        s.text(pad, 562, "SWE / AI / UI·UX", "mono", 12.5, "muted", ls=1.4)
        s.text(W - pad, 562, f"{fstop}/1.8 · 1/250s", "mono", 12.5, "muted", anchor="end", ls=1.2)
    s.motion.append("@keyframes blink{0%,49%{opacity:1}50%,100%{opacity:0}}"
                    ".cur{animation:blink 1.1s steps(1) infinite}"
                    "@keyframes rec{0%,60%{opacity:1}61%,100%{opacity:.25}}"
                    ".rec{animation:rec 2.4s steps(1) infinite}")
    return s


# ── link buttons ───────────────────────────────────────────────────────────
def button(theme, idx, label):
    arrow = F("↗", "->")
    lw = measure(label, "mono-m", 12.5, 1.4)
    w = round(16 + measure(idx, "mono", 11, 1) + 12 + lw + 12 + measure(arrow, "mono", 13) + 16)
    s = SVG(w, 40, theme, label.title(), f"Link button: {label.title()}", frame=False)
    s.rect(0.75, 0.75, w - 1.5, 38.5, "paper", "line", 1.2, rx=8)
    x = 16
    s.text(x, 25, idx, "mono", 11, "muted", ls=1)
    x += measure(idx, "mono", 11, 1) + 12
    s.text(x, 25, label, "mono-m", 12.5, "ink", ls=1.4)
    x += lw + 12
    s.text(x, 25.5, arrow, "mono", 13, "accent")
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
    W = 480 if compact else 880
    pad = 32 if compact else 48
    s = SVG(W, 10, theme, "01 — Practice", PRACTICE_DESC)
    y = chapter(s, pad, 70, "01", "Practice", "" if compact else "EXPERIENCE · FR 01", 40 if compact else 44)
    tx = pad + 44
    nodes = []
    for i, (status, role, org, desc, cat, now) in enumerate(PRACTICE):
        top = y
        s.text(tx, top + 38, status, "mono", 12.5 if compact else 11, "accent" if now else "muted", ls=1.6)
        s.text(W - pad, top + 38, cat, "mono", 12.5 if compact else 11, "muted", anchor="end", ls=1.6)
        rs = 30 if compact else 34
        s.text(tx, top + 38 + rs + 6, role, "serif", rs, "ink")
        nodes.append((top + 38 + rs - 4, now))
        yy = top + 38 + rs + 6 + (30 if compact else 30)
        if compact:
            s.text(tx, yy, org, "sans-m", 17, "ink2")
            for ln in wrap(desc, "sans", 16, W - pad - tx):
                yy += 23
                s.text(tx, yy, ln, "sans", 16, "muted")
        else:
            s.text(tx, yy, org, "sans-m", 15.5, "ink2")
            ox = tx + measure(org, "sans-m", 15.5) + 10
            s.text(ox, yy, "— " + desc, "sans", 15.5, "muted")
        y = yy + 28
        if i < len(PRACTICE) - 1:
            s.line(tx, y, W - pad, y)
    nx = pad + 12
    s.line(nx, nodes[0][0], nx, nodes[-1][0], "line", 1.2)
    for ny, now in nodes:
        if now:
            s.circle(nx, ny, 11, "accent", extra=' opacity="0.18" class="halo"')
            s.circle(nx, ny, 5.5, "accent")
        else:
            s.circle(nx, ny, 5.5, "paper", "muted", 1.4)
    s.motion.append("@keyframes halo{0%,100%{opacity:.08}50%{opacity:.28}}.halo{animation:halo 3s ease-in-out infinite}")
    s.h = round(y + 18)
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
    v += 0.08 * math.sin(lon * 1.3 + lat * .7)
    return max(0.0, min(1.0, v))


def field(s: SVG, x0, y0, w, cols=36, rows=32):
    cell = w / cols
    lon0, lat0 = 65.5, 37.5
    rnd = random.Random(2205)
    for r in range(rows):
        for c in range(cols):
            lon, lat = lon0 + c + .5, lat0 - r - .5 + 1
            cx, cy = x0 + (c + .5) * cell, y0 + (r + .5) * cell
            if _inside(lon, lat, INDIA):
                t = _rain(lon, lat) * (0.9 + 0.2 * rnd.random())
                t = max(0, min(1, t))
                col = _mix(s.P["muted"], s.P["accent"], min(1, t * 1.35))
                s.circle(cx, cy, cell * (0.14 + 0.30 * t), col)
            else:
                bay = math.exp(-(((lon - 88) / 4) ** 2 + ((lat - 15.5) / 4) ** 2))
                if bay > .25 and lat < 21.5:
                    s.circle(cx, cy, cell * 0.12, "accent", extra=f' opacity="{0.15 + .45 * bay:.2f}"')
                else:
                    s.circle(cx, cy, cell * 0.07, "line")
    h = rows * cell
    s.line(x0, y0, x0 + w, y0, "accent", 1, extra=' opacity="0.55" class="scan"')
    s.motion.append(f"@keyframes scan{{0%{{transform:translateY(0)}}100%{{transform:translateY({h:.0f}px)}}}}"
                    ".scan{animation:scan 7s linear infinite}")
    return h


MV_DESC = ("Selected work: MonsoonVerse, a neural digital twin of India's daily weather. A roughly 0.3M-parameter "
           "CPU model that reads the last three days and simulates the next thirty, so you can ask what-if questions. "
           "0.3 seconds per 10-day forecast, 92% of physics checks passed, twice the skill of a persistence baseline. "
           "Illustrated with a dot-matrix map of India on the model's 32 by 36 grid.")
MV_COPY = ("A neural digital twin of India's daily weather. It reads the last three days and simulates the "
           "next thirty, so you can ask what happens if the Bay of Bengal runs warmer or the monsoon winds weaken.")
MV_STATS = [("0.3M", "PARAMETERS, CPU ONLY"), ("0.3s", "PER 10-DAY FORECAST"),
            ("92%", "PHYSICS CHECKS PASSED"), ("2×", "SKILL VS. BASELINE")]


def monsoon(theme, compact):
    arrow = F("↗", "->")
    if not compact:
        W, pad = 880, 48
        s = SVG(W, 534, theme, "02 — Selected work: MonsoonVerse", MV_DESC)
        y = chapter(s, pad, 70, "02", "Selected work", "MONSOONVERSE · FR 02")
        s.text(pad, y + 44, "NEURAL WEATHER SIMULATION", "mono", 11, "accent", ls=1.8)
        s.text(pad - 2, y + 104, "MonsoonVerse", "serif", 62, "ink", ls=-.5)
        yy = y + 140
        for ln in wrap(MV_COPY, "sans", 16.5, 384):
            s.text(pad, yy, ln, "sans", 16.5, "muted")
            yy += 25
        sy = yy + 26
        for i, (num, lab) in enumerate(MV_STATS):
            x = pad + (i % 2) * 200
            top = sy + (i // 2) * 72
            s.line(x, top, x + 176, top, "line")
            s.text(x, top + 36, num, "mono-m", 28, "ink")
            s.text(x, top + 56, lab, "mono", 10.5, "muted", ls=1.2)
        fx, fy, fw = 480, y + 26, 352
        fh = field(s, fx, fy, fw)
        brackets(s, fx - 10, fy - 10, fx + fw + 10, fy + fh + 10, L=12, stroke="line", width=1.1)
        s.text(fx, fy + fh + 34, "32 × 36 GRID · ~110 KM", "mono", 10.5, "muted", ls=1.4)
        s.text(fx + fw, fy + fh + 34, "BAY +1.5 °C", "mono", 10.5, "accent", anchor="end", ls=1.4)
        fy2 = max(sy + 72 + 56, fy + fh + 34) + 30
        s.line(pad, fy2, W - pad, fy2)
        s.text(pad, fy2 + 32, f"READ THE REPOSITORY {arrow}", "mono-m", 12, "accent", ls=1.6)
        s.text(W - pad, fy2 + 32, "PYTHON · PYTORCH · STREAMLIT · DOCKER", "mono", 11, "muted", anchor="end", ls=1.4)
        s.h = round(fy2 + 58)
    else:
        W, pad = 480, 32
        s = SVG(W, 10, theme, "02 — Selected work: MonsoonVerse", MV_DESC)
        y = chapter(s, pad, 70, "02", "Selected work", "", 40)
        s.text(pad, y + 44, "NEURAL WEATHER SIMULATION", "mono", 12.5, "accent", ls=1.6)
        s.text(pad - 2, y + 104, "MonsoonVerse", "serif", 58, "ink", ls=-.5)
        yy = y + 140
        for ln in wrap(MV_COPY, "sans", 17, W - 2 * pad):
            s.text(pad, yy, ln, "sans", 17, "muted")
            yy += 25
        fy = yy + 22
        fh = field(s, pad + 8, fy, W - 2 * pad - 16)
        brackets(s, pad, fy - 8, W - pad, fy + fh + 8, L=12, stroke="line", width=1.1)
        yy = fy + fh + 38
        s.text(pad, yy, "32 × 36 GRID", "mono", 12, "muted", ls=1.2)
        s.text(W - pad, yy, "BAY +1.5 °C", "mono", 12, "accent", anchor="end", ls=1.2)
        sy = yy + 30
        for i, (num, lab) in enumerate(MV_STATS):
            x = pad + (i % 2) * 212
            top = sy + (i // 2) * 80
            s.line(x, top, x + 196, top, "line")
            s.text(x, top + 38, num, "mono-m", 30, "ink")
            s.text(x, top + 60, lab, "mono", 11.5, "muted", ls=.6)
        yy = sy + 160 + 10
        s.line(pad, yy, W - pad, yy)
        s.text(pad, yy + 34, f"READ THE REPOSITORY {arrow}", "mono-m", 13, "accent", ls=1.4)
        s.text(pad, yy + 60, "PYTHON · PYTORCH · STREAMLIT · DOCKER", "mono", 12, "muted", ls=.8)
        s.h = round(yy + 88)
    return s


# ── 03 toolkit ─────────────────────────────────────────────────────────────
TOOLKIT = [
    ("LANGUAGES", ["C++", "Java", "Python", "JavaScript", "TypeScript", "SQL"]),
    ("FRAMEWORKS", ["React", "Next.js", "Node.js", "Express", "Spring Boot", "FastAPI", "Tailwind"]),
    ("AI SYSTEMS", ["Gemini API", "RAG", "Multi-Agent Systems", "Qdrant"]),
    ("DATA", ["PostgreSQL", "MySQL", "MongoDB"]),
    ("INFRA", ["Docker", "Kubernetes", "GCP", "Git", "Linux"]),
    ("DESIGN", ["Figma", "UI/UX", "Prototyping"]),
]
TOOLKIT_DESC = "Toolkit. " + ". ".join(f"{k.title()}: {', '.join(v)}" for k, v in TOOLKIT) + "."


def _item_lines(items, size, maxw, sep=" / "):
    lines, cur = [], []
    for it in items:
        trial = cur + [it]
        if cur and measure(sep.join(trial), "serif", size) > maxw:
            lines.append(cur)
            cur = [it]
        else:
            cur = trial
    lines.append(cur)
    return lines


def _item_segs(items, sep=" / "):
    segs = []
    for i, it in enumerate(items):
        if i:
            segs.append((sep, "serif", "line"))
        segs.append((it, "serif", "ink"))
    return segs


def toolkit(theme, compact):
    W, pad = (480, 32) if compact else (880, 48)
    s = SVG(W, 10, theme, "03 — Toolkit", TOOLKIT_DESC)
    y = chapter(s, pad, 70, "03", "Toolkit", "" if compact else "TOOLS OF THE TRADE · FR 03", 40 if compact else 44)
    for i, (label, items) in enumerate(TOOLKIT):
        idx = chr(65 + i)
        if compact:
            s.text(pad, y + 34, f"{idx}  {label}", "mono", 12.5, "muted", ls=1.6)
            yy = y + 34
            for ln in _item_lines(items, 25, W - 2 * pad):
                yy += 34
                s.rich(pad, yy, _item_segs(ln), 25)
        else:
            s.text(pad, y + 38, idx, "mono", 11, "accent", ls=1.6)
            s.text(pad + 22, y + 38, label, "mono", 11, "muted", ls=1.6)
            yy = y + 6
            for ln in _item_lines(items, 25, W - pad - 236):
                yy += 36
                s.rich(236, yy, _item_segs(ln), 25)
        y = yy + 20
        s.line(pad, y, W - pad, y)
    plus = "+ WHATEVER THE NEXT PROBLEM CALLS FOR"
    s.text(pad, y + 36, plus, "mono", 12.5 if compact else 11, "muted", ls=1.6)
    s.h = round(y + 60)
    return s


# ── 04 recognition ─────────────────────────────────────────────────────────
RECOG = [
    ([("2nd Place", "serif-i", "accent"), (", ETHGlobal Mumbai 2026", "serif", "ink")],
     "Arkiv Network Track", "HACKATHON"),
    ([("Dean's List", "serif", "ink")], "Academic distinction", "ACADEMICS"),
    ([("All-Rounder of the Year", "serif", "ink"), (" 2025", "serif-i", "ink")],
     "Recognised across academics, tech and campus life", "CAMPUS"),
    ([("25+", "serif-i", "accent"), (" students mentored", "serif", "ink")],
     "One-on-one guidance as a Student Mentor", "MENTORSHIP"),
    ([("Leading college events", "serif", "ink")], "Organising teams and events on campus", "LEADERSHIP"),
]
RECOG_DESC = ("Recognition. 2nd Place at ETHGlobal Mumbai 2026, Arkiv Network Track. Dean's List. "
              "All-Rounder of the Year 2025. 25+ students mentored. Leadership in college events.")


def recognition(theme, compact):
    W, pad = (480, 32) if compact else (880, 48)
    s = SVG(W, 10, theme, "04 — Recognition", RECOG_DESC)
    y = chapter(s, pad, 70, "04", "Recognition", "" if compact else "LEDGER · FR 04", 40 if compact else 44)
    for i, (segs, sub, cat) in enumerate(RECOG):
        num = f"{i + 1:02d}"
        if compact:
            s.text(pad, y + 34, num, "mono", 12.5, "accent" if i == 0 else "muted", ls=1.2)
            s.text(W - pad, y + 34, cat, "mono", 12.5, "muted", anchor="end", ls=1.6)
            text = "".join(t for t, _, _ in segs)
            size = 27 if measure(text, "serif", 27) <= W - 2 * pad else 23
            s.rich(pad, y + 72, segs, size)
            yy = y + 72
            for ln in wrap(sub, "sans", 16, W - 2 * pad):
                yy += 26
                s.text(pad, yy, ln, "sans", 16, "muted")
            y = yy + 22
        else:
            s.text(pad, y + 44, num, "mono", 11, "accent" if i == 0 else "muted", ls=1.2)
            s.rich(pad + 62, y + 46, segs, 31)
            s.text(pad + 62, y + 72, sub, "sans", 15, "muted")
            s.text(W - pad, y + 44, cat, "mono", 11, "muted", anchor="end", ls=1.6)
            y = y + 94
        if i < len(RECOG) - 1:
            s.line(pad, y, W - pad, y)
    s.h = round(y + 22)
    return s


# ── 06 off the keyboard ────────────────────────────────────────────────────
def _camera(s, cx, cy, k):
    p = lambda x, y: f"{cx + x * k:.1f} {cy + y * k:.1f}"
    s.path(f"M{p(-44,-20)} L{p(-18,-20)} L{p(-12,-32)} L{p(12,-32)} L{p(18,-20)} L{p(44,-20)} "
           f"L{p(44,32)} L{p(-44,32)} Z", width=1.6)
    s.circle(cx, cy + 6 * k, 18 * k, stroke="ink", width=1.6)
    s.circle(cx, cy + 6 * k, 9 * k, stroke="ink", width=1.2)
    s.circle(cx - 4 * k, cy + 2 * k, 2.6 * k, "accent")
    s.rect(cx + 28 * k, cy - 13 * k, 9 * k, 5 * k, stroke="ink", width=1.2)
    s.rect(cx - 36 * k, cy - 27 * k, 10 * k, 7 * k, stroke="ink", width=1.2, rx=1)


def _pen(s, cx, cy, k):
    p = lambda x, y: (cx + x * k, cy + y * k)
    a, c1, c2, b = p(-44, 26), p(-26, -40), p(22, 46), p(44, -26)
    s.line(*a, *c1, "muted", 1)
    s.line(*b, *c2, "muted", 1)
    s.path(f"M{a[0]:.1f} {a[1]:.1f} C{c1[0]:.1f} {c1[1]:.1f} {c2[0]:.1f} {c2[1]:.1f} {b[0]:.1f} {b[1]:.1f}", width=1.8)
    for q in (c1, c2):
        s.circle(*q, 3.2 * k, "frame", "ink", 1.2)
    s.rect(a[0] - 4.5 * k, a[1] - 4.5 * k, 9 * k, 9 * k, "frame", "ink", 1.3)
    s.rect(b[0] - 4.5 * k, b[1] - 4.5 * k, 9 * k, 9 * k, "accent", "accent", 1.3)


def _travel(s, cx, cy, k):
    p = lambda x, y: f"{cx + x * k:.1f} {cy + y * k:.1f}"
    s.circle(cx + 26 * k, cy - 24 * k, 9 * k, "accent")
    s.path(f"M{p(-46,30)} L{p(-20,-4)} L{p(-6,12)} L{p(12,-18)} L{p(46,30)}", width=1.6)
    s.path(f"M{p(-12,6)} L{p(-6,12)} M{p(6,-8)} L{p(12,-18)} L{p(18,-8)}", width=1.2)
    s.line(cx - 50 * k, cy + 30 * k, cx + 50 * k, cy + 30 * k, "ink", 1.6)
    s.path(f"M{p(-40,40)} Q{p(0,52)} {p(38,38)}", stroke="muted", width=1.2, extra=' stroke-dasharray="3 4"')


def _build(s, cx, cy, k):
    def cube(ox, oy, a, top_fill):
        h = a * 0.866
        P = lambda x, y: f"{cx + (ox + x) * k:.1f} {cy + (oy + y) * k:.1f}"
        s.path(f"M{P(0,-a)} L{P(h,-a/2)} L{P(0,0)} L{P(-h,-a/2)} Z", fill=top_fill, width=1.5)
        s.path(f"M{P(-h,-a/2)} L{P(0,0)} L{P(0,a)} L{P(-h,a/2)} Z", fill="frame", width=1.5)
        s.path(f"M{P(0,0)} L{P(h,-a/2)} L{P(h,a/2)} L{P(0,a)} Z", fill="frame", width=1.5)
        for t in (0.33, 0.66):
            s.line(cx + (ox - h) * k, cy + (oy - a / 2 + a * t) * k, cx + ox * k, cy + (oy + a * t) * k, "line", 1)
    cube(-30, 22, 16, "frame")
    cube(10, 4, 32, "accent")


OFF = [("Photography", "FR 12 · {f}/2 · 1/500s", _camera), ("Designing", "FR 13 · PEN TOOL", _pen),
       ("Travelling", "FR 14 · ANY DIRECTION", _travel), ("Building", "FR 15 · FROM SCRATCH", _build)]
OFF_DESC = ("Off the keyboard: a film contact sheet with four frames — photography (a camera), designing "
            "(a bezier curve with handles), travelling (mountains under a sun) and building (stacked "
            "isometric blocks). The photography frame is circled in red grease pencil, as a select.")


def _strip(s, x, y, w, frames, fw, fh, gap, k, grease_first):
    band = 26
    s.rect(x, y, w, fh + 2 * band, "film", rx=4)
    n = int((w - 16) // 22)
    off = x + (w - (n - 1) * 22) / 2
    for i in range(n):
        for by in (y + band / 2, y + fh + band * 1.5):
            s.rect(off + i * 22 - 5, by - 4, 10, 8, "hole", rx=1.8)
    fx = x + gap
    for j, (name, meta, draw) in enumerate(frames):
        s.rect(fx, y + band, fw, fh, "frame", rx=2)
        draw(s, fx + fw / 2, y + band + fh / 2, k)
        fx += fw + gap
    if grease_first:
        cx, cy = x + gap + fw / 2, y + band + fh / 2
        rx, ry = fw * 0.62, fh * 0.66
        pts = []
        for i in range(0, 76):
            t = -0.35 + i / 70 * (2 * math.pi + 0.7)
            wob = 1 + 0.035 * math.sin(3 * t + 1) + 0.02 * math.sin(7 * t)
            grow = 1 + 0.06 * (i / 75)
            pts.append((cx + rx * wob * grow * math.cos(t), cy + ry * wob * math.sin(t) - 2 * (i / 75)))
        d = "M" + " L".join(f"{px:.1f} {py:.1f}" for px, py in pts)
        s.path(d, stroke="accent", width=2.6, extra=' opacity="0.9" transform="rotate(-4 %.1f %.1f)"' % (cx, cy))


def offkeys(theme, compact):
    fst = F("ƒ", "f")
    frames = [(n, m.format(f=fst), d) for n, m, d in OFF]
    if not compact:
        W, pad = 880, 48
        s = SVG(W, 470, theme, "06 — Off the keyboard", OFF_DESC)
        y = chapter(s, pad, 70, "06", "Off the keyboard", "CONTACT SHEET · FR 06")
        gap = 14
        fw = (W - 2 * pad - 5 * gap) / 4
        fh = 168
        top = y + 44
        _strip(s, pad, top, W - 2 * pad, frames, fw, fh, gap, 1.0, True)
        cy = top + fh + 52 + 46
        for j, (name, meta, _) in enumerate(frames):
            cx = pad + gap + j * (fw + gap) + fw / 2
            s.text(cx, cy, name, "serif-i", 28, "ink", anchor="middle")
            s.text(cx, cy + 24, meta, "mono", 10.5, "muted", anchor="middle", ls=1.2)
        s.h = round(cy + 56)
    else:
        W, pad = 480, 32
        s = SVG(W, 10, theme, "06 — Off the keyboard", OFF_DESC)
        y = chapter(s, pad, 70, "06", "Off the keyboard", "", 40)
        gap = 14
        fw = (W - 2 * pad - 3 * gap) / 2
        fh = 150
        top = y + 40
        for row in range(2):
            pair = frames[row * 2: row * 2 + 2]
            _strip(s, pad, top, W - 2 * pad, pair, fw, fh, gap, 0.95, row == 0)
            cy = top + fh + 52 + 42
            for j, (name, meta, _) in enumerate(pair):
                cx = pad + gap + j * (fw + gap) + fw / 2
                s.text(cx, cy, name, "serif-i", 28, "ink", anchor="middle")
                s.text(cx, cy + 25, meta, "mono", 11.5, "muted", anchor="middle", ls=.6)
            top = cy + 52
        s.h = round(top - 4)
    return s


# ── main ───────────────────────────────────────────────────────────────────
BUTTONS = [("linkedin", "01", "LINKEDIN"), ("github", "02", "GITHUB"), ("x", "03", "X"), ("email", "04", "EMAIL")]


def main():
    panels = {"hero": hero, "practice": practice, "monsoonverse": monsoon,
              "toolkit": toolkit, "recognition": recognition, "off-keyboard": offkeys}
    for theme in THEMES:
        for name, fn in panels.items():
            write(f"{name}-{theme}.svg", fn(theme, False))
            write(f"{name}-compact-{theme}.svg", fn(theme, True))
        for slug, idx, label in BUTTONS:
            write(f"btn-{slug}-{theme}.svg", button(theme, idx, label))
    for p in sorted(ASSETS.glob("*.svg")):
        print(f"{p.stat().st_size / 1024:7.1f} KB  {p.name}")


if __name__ == "__main__":
    main()
