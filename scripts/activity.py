"""Redraws the 05 — Activity panel from the public contribution calendar.

    python scripts/activity.py [username]

Runs daily from .github/workflows/activity.yml. No token needed.
"""
from __future__ import annotations

import datetime as dt
import re
import sys
import urllib.request

from build import SVG, THEMES, delay, header, measure, write

USER = sys.argv[1] if len(sys.argv) > 1 else "Divii2205"


def fetch(user: str):
    req = urllib.request.Request(f"https://github.com/users/{user}/contributions",
                                 headers={"User-Agent": "profile-readme-activity"})
    html = urllib.request.urlopen(req, timeout=30).read().decode("utf-8")
    counts = {}
    for m in re.finditer(r'<tool-tip[^>]*for="(contribution-day-component-\d+-\d+)"[^>]*>([^<]*)</tool-tip>', html):
        n = re.match(r"(\d+) contributions?", m.group(2))
        counts[m.group(1)] = int(n.group(1)) if n else 0
    days = []
    for m in re.finditer(r"<td[^>]*>", html):
        tag = m.group(0)
        d, i, lv = (re.search(p, tag) for p in (r'data-date="([\d-]+)"', r'id="([^"]+)"', r'data-level="(\d)"'))
        if d and i and lv:
            days.append((dt.date.fromisoformat(d.group(1)), int(lv.group(1)), counts.get(i.group(1), 0)))
    days.sort()
    total = re.search(r"([\d,]+)\s+contributions?\s+in the last year", html)
    total = int(total.group(1).replace(",", "")) if total else sum(c for _, _, c in days)
    return days, total


def streaks(days):
    longest = run = 0
    for _, _, c in days:
        run = run + 1 if c else 0
        longest = max(longest, run)
    current = 0
    for i, (_, _, c) in enumerate(reversed(days)):
        if c:
            current += 1
        elif i:  # no contributions yet today doesn't break the streak
            break
    return current, longest


def panel(theme, compact, days, total):
    W = 480 if compact else 840
    p = 22 if compact else 28
    weeks_shown = 26 if compact else 53
    cur, longest = streaks(days)
    active = sum(1 for _, _, c in days if c)
    best = max(days, key=lambda d: d[2]) if days else (dt.date.today(), 0, 0)
    desc = (f"Contribution activity: {total} contributions in the last year across {active} active days; "
            f"longest streak {longest} days; busiest day {best[2]} contributions. A playhead sweeps the calendar "
            f"and lights each week as it passes.")
    s = SVG(W, theme, "Contribution activity", desc)
    header(s, p, 46, "Contribution activity", f"updated {dt.date.today():%d %b %Y}", compact)
    s.line(p, 66, W - p, 66, "faint")

    stats = [(f"{total:,}", "contributions in the last year"), (str(active), "days with contributions"),
             (str(longest), "day longest streak"), (str(best[2]), f"on the busiest day, {best[0]:%d %b}")]
    cols = 2 if compact else 4
    cw = (W - 2 * p) / cols
    for i, (n, lab) in enumerate(stats):
        c, r = i % cols, i // cols
        x = p + c * cw + (0 if c == 0 else 18)
        y = 66 + r * (86 if compact else 0)
        s.g("in", delay(.1 + i * .1))
        s.text(x, y + (48 if compact else 46), n, "sans-b", 34 if compact else 30, "ink", ls=-1)
        s.text(x, y + (72 if compact else 66), lab, "sans", 14.5 if compact else 12, "ink2")
        s.end()
        if c:
            s.line(p + c * cw, y + 18, p + c * cw, y + (80 if compact else 76), "faint")
    y = 66 + (172 if compact else 88)
    s.line(p, y, W - p, y, "faint")

    start = days[0][0] if days else dt.date.today()
    start -= dt.timedelta(days=(start.weekday() + 1) % 7)  # Sunday-first weeks, as GitHub draws them
    grid = {((d - start).days // 7, (d.weekday() + 1) % 7): lv for d, lv, _ in days}
    nweeks = max(w for w, _ in grid) + 1 if grid else 53
    first = max(0, nweeks - weeks_shown)
    gx = p + (0 if compact else 30)
    pitch = (W - p - gx) / weeks_shown
    cell = pitch * .78
    gy = y + 40
    T, sweep = 6.0, 4.2
    gw = weeks_shown * pitch
    s.css.append(
        "@keyframes beat{0%{fill-opacity:var(--o);transform:none}6%{fill-opacity:1;transform:scale(1.3)}"
        "24%,100%{fill-opacity:var(--o);transform:none}}"
        f".b{{transform-box:fill-box;transform-origin:center;animation:beat {T}s ease-out infinite}}"
        f"@keyframes ph{{0%{{transform:translateX(0);opacity:0}}3%{{opacity:1}}{sweep / T * 100:.1f}%"
        f"{{transform:translateX({gw:.1f}px);opacity:1}}{sweep / T * 100 + 3:.1f}%,100%"
        f"{{transform:translateX({gw:.1f}px);opacity:0}}}}.ph{{animation:ph {T}s linear infinite}}")
    if not compact:
        for d, lab in ((1, "Mon"), (3, "Wed"), (5, "Fri")):
            s.text(p, gy + d * pitch + cell * .8, lab, "sans", 10.5, "muted")
    last = None
    for w in range(first, nweeks):
        col = w - first
        x = gx + col * pitch
        wk = start + dt.timedelta(weeks=w)
        if wk.month != last and wk.day <= 7:
            s.text(x, gy - 10, wk.strftime("%b"), "sans", 12.5 if compact else 10.5, "muted")
            last = wk.month
        t = col / weeks_shown * sweep
        for d in range(7):
            if (w, d) not in grid:
                continue
            lv = grid[(w, d)]
            if lv == 0:
                s.rect(x, gy + d * pitch, cell, cell, "cell0", rx=2)
            else:
                o = (.35, .55, .78, 1.0)[lv - 1]
                s.rect(x, gy + d * pitch, cell, cell, "accent", rx=2,
                       extra=f' fill-opacity="{o}" class="b" style="--o:{o};animation-delay:{t:.2f}s"')
    s.line(gx - 3, gy - 3, gx - 3, gy + 7 * pitch, "accent", 1.4, extra=' class="ph"')
    yy = gy + 7 * pitch + 26
    fs = 12.5 if compact else 10.5
    s.text(p, yy, "a playhead sweeps the year", "mono", fs, "muted")
    lx = W - p - measure("More", "sans", fs)
    s.text(lx, yy, "More", "sans", fs, "muted")
    for i, o in enumerate((1.0, .78, .55, .35, 0)):
        bx = lx - 8 - (i + 1) * (cell + 3)
        s.rect(bx, yy - cell + 1, cell, cell, "cell0" if o == 0 else "accent", rx=2,
               extra="" if o == 0 else f' fill-opacity="{o}"')
    s.text(lx - 8 - 5 * (cell + 3) - 6, yy, "Less", "sans", fs, "muted", anchor="end")
    s.h = yy + 22
    s.card(s.h - 1)
    return s


def main():
    days, total = fetch(USER)
    for theme in THEMES:
        write(f"activity-{theme}.svg", panel(theme, False, days, total))
        write(f"activity-compact-{theme}.svg", panel(theme, True, days, total))
    print(f"{len(days)} days, {total} contributions")


if __name__ == "__main__":
    main()
