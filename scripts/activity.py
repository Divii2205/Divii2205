"""Redraws the 05 — Activity panel from the public contribution calendar.

    python scripts/activity.py [username]

Runs daily from .github/workflows/activity.yml. No token needed.
"""
from __future__ import annotations

import datetime as dt
import re
import sys
import urllib.request

from build import SVG, THEMES, chapter, measure, write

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
        elif i:  # today without contributions yet doesn't break the streak
            break
    return current, longest


def panel(theme, compact, days, total):
    W, pad = (480, 32) if compact else (880, 48)
    weeks_shown = 26 if compact else 53
    cur, longest = streaks(days)
    best = max(days, key=lambda d: d[2]) if days else (dt.date.today(), 0, 0)
    desc = (f"Activity: {total} contributions in the last year. Current streak {cur} days, "
            f"longest streak {longest} days, busiest day {best[2]} contributions.")
    s = SVG(W, 10, theme, "05 — Activity", desc)
    label = f"LAST {weeks_shown} WEEKS · FR 05" if not compact else ""
    y = chapter(s, pad, 70, "05", "Activity", label, 40 if compact else 44)

    # group into weeks (Sunday-first, as GitHub does)
    start = days[0][0] if days else dt.date.today()
    start -= dt.timedelta(days=(start.weekday() + 1) % 7)
    grid = {}
    for d, lv, c in days:
        grid[((d - start).days // 7, (d.weekday() + 1) % 7)] = lv
    nweeks = max(w for w, _ in grid) + 1 if grid else 53
    first = max(0, nweeks - weeks_shown)
    pitch = (W - 2 * pad) / weeks_shown
    cell = pitch * 0.8
    gy = y + 50
    last_month = None
    for w in range(first, nweeks):
        x = pad + (w - first) * pitch
        wk_start = start + dt.timedelta(weeks=w)
        if wk_start.month != last_month and wk_start.day <= 7:
            s.text(x, gy - 12, wk_start.strftime("%b").upper(), "mono", 11.5 if compact else 10, "muted", ls=1)
            last_month = wk_start.month
        for d in range(7):
            if (w, d) not in grid:
                continue
            lv = grid[(w, d)]
            if lv == 0:
                s.rect(x, gy + d * pitch, cell, cell, "rule", rx=2.5)
            else:
                op = (0.3, 0.52, 0.76, 1.0)[lv - 1]
                s.rect(x, gy + d * pitch, cell, cell, "accent", rx=2.5, extra=f' opacity="{op}"')
    yy = gy + 7 * pitch + 22
    s.line(pad, yy, W - pad, yy)
    tot = f"{total:,}"
    stats = [(str(cur), "CURRENT STREAK"), (str(longest), "LONGEST STREAK"), (str(best[2]), "BUSIEST DAY")]
    if compact:
        s.text(pad - 2, yy + 62, tot, "serif", 56, "ink")
        s.text(pad + measure(tot, "serif", 56) + 10, yy + 60, "CONTRIBUTIONS, 12 MO.", "mono", 12, "muted", ls=1.2)
        sy = yy + 92
        cw = (W - 2 * pad) / 3
        for i, (n, lab) in enumerate(stats):
            x = pad + i * cw
            s.text(x, sy + 26, n, "mono-m", 24, "ink")
            s.text(x, sy + 48, lab.split()[0], "mono", 11.5, "muted", ls=1)
            s.text(x, sy + 64, lab.split()[1], "mono", 11.5, "muted", ls=1)
        s.h = round(sy + 90)
    else:
        s.text(pad - 2, yy + 66, tot, "serif", 60, "ink")
        s.text(pad + measure(tot, "serif", 60) + 12, yy + 64, "CONTRIBUTIONS IN THE LAST YEAR", "mono", 11, "muted", ls=1.4)
        for i, (n, lab) in enumerate(stats):
            x = W - pad - (2 - i) * 120
            s.text(x, yy + 48, n, "mono-m", 24, "ink", anchor="end")
            s.text(x, yy + 66, lab, "mono", 9.5, "muted", anchor="end", ls=1)
        s.h = round(yy + 96)
    return s


def main():
    days, total = fetch(USER)
    for theme in THEMES:
        write(f"activity-{theme}.svg", panel(theme, False, days, total))
        write(f"activity-compact-{theme}.svg", panel(theme, True, days, total))
    print(f"{len(days)} days, {total} contributions")


if __name__ == "__main__":
    main()
