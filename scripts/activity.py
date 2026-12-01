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
        elif i:  # no contributions yet today doesn't break the streak
            break
    return current, longest


def panel(theme, compact, days, total):
    W, pad = (480, 24) if compact else (880, 40)
    weeks_shown = 26 if compact else 53
    cur, longest = streaks(days)
    best = max(days, key=lambda d: d[2]) if days else (dt.date.today(), 0, 0)
    desc = (f"Activity: {total} contributions in the last year, drawn as a calendar that a playhead sweeps "
            f"across. Current streak {cur} days, longest streak {longest} days, busiest day {best[2]} contributions.")
    s = SVG(W, 0, theme, "05 — Activity", desc)
    y = chapter(s, pad, 56, "05", "Activity", f"LAST {weeks_shown} WEEKS · FR 05", compact)

    start = days[0][0] if days else dt.date.today()
    start -= dt.timedelta(days=(start.weekday() + 1) % 7)  # Sunday-first weeks, as GitHub draws them
    grid = {((d - start).days // 7, (d.weekday() + 1) % 7): lv for d, lv, _ in days}
    nweeks = max(w for w, _ in grid) + 1 if grid else 53
    first = max(0, nweeks - weeks_shown)
    pitch = (W - 2 * pad) / weeks_shown
    cell = pitch * 0.8
    gy = y + 52
    T, sweep = 6.0, 4.0  # loop length; time for the playhead to cross
    gw = weeks_shown * pitch
    s.css.append(
        "@keyframes beat{0%{fill-opacity:var(--o);transform:none}"
        "6%{fill-opacity:1;transform:scale(1.35)}22%,100%{fill-opacity:var(--o);transform:none}}"
        f".b{{transform-box:fill-box;transform-origin:center;animation:beat {T}s ease-out infinite}}"
        f"@keyframes ph{{0%{{transform:translateX(0);opacity:1}}{sweep / T * 100:.1f}%{{transform:translateX({gw:.1f}px);opacity:1}}"
        f"{sweep / T * 100 + 1:.1f}%,100%{{transform:translateX({gw:.1f}px);opacity:0}}}}"
        f".ph{{animation:ph {T}s linear infinite}}")
    last_month = None
    for w in range(first, nweeks):
        col = w - first
        x = pad + col * pitch
        wk = start + dt.timedelta(weeks=w)
        if wk.month != last_month and wk.day <= 7:
            s.text(x, gy - 14, wk.strftime("%b").upper(), "mono", 12 if compact else 10.5, "muted", ls=1)
            last_month = wk.month
        t = col / weeks_shown * sweep
        for d in range(7):
            if (w, d) not in grid:
                continue
            lv = grid[(w, d)]
            if lv == 0:
                s.rect(x, gy + d * pitch, cell, cell, "cell0", rx=2.5)
            else:
                o = (0.3, 0.52, 0.76, 1.0)[lv - 1]
                s.rect(x, gy + d * pitch, cell, cell, "accent", rx=2.5,
                       extra=f' fill-opacity="{o}" class="b" style="--o:{o};animation-delay:{t:.2f}s"')
    s.line(pad - 3, gy - 4, pad - 3, gy + 7 * pitch, "accent", 1.6, extra=' class="ph" opacity="0.9"')
    yy = gy + 7 * pitch + 24
    s.line(pad, yy, W - pad, yy, extra=' class="grow"')
    tot = f"{total:,}"
    stats = [(str(cur), "CURRENT STREAK"), (str(longest), "LONGEST STREAK"), (str(best[2]), "BUSIEST DAY")]
    if compact:
        s.text(pad - 2, yy + 62, tot, "sans-b", 52, "ink", ls=-2)
        s.text(pad + measure(tot, "sans-b", 52, -2) + 12, yy + 60, "CONTRIBUTIONS, 12 MO.", "mono", 12.5, "muted", ls=1.2)
        sy = yy + 92
        cw = (W - 2 * pad) / 3
        for i, (n, lab) in enumerate(stats):
            x = pad + i * cw
            s.text(x, sy + 26, n, "sans-b", 26, "ink", ls=-.5)
            a, b = lab.split()
            s.text(x, sy + 48, a, "mono", 12, "muted", ls=1)
            s.text(x, sy + 64, b, "mono", 12, "muted", ls=1)
        s.h = sy + 76
    else:
        s.text(pad - 2, yy + 66, tot, "sans-b", 58, "ink", ls=-2.5)
        s.text(pad + measure(tot, "sans-b", 58, -2.5) + 14, yy + 64, "CONTRIBUTIONS IN THE LAST YEAR",
               "mono", 11.5, "muted", ls=1.4)
        for i, (n, lab) in enumerate(stats):
            x = W - pad - (2 - i) * 124
            s.text(x, yy + 46, n, "sans-b", 26, "ink", anchor="end", ls=-.5)
            s.text(x, yy + 66, lab, "mono", 10, "muted", anchor="end", ls=1)
        s.h = yy + 84
    return s


def main():
    days, total = fetch(USER)
    for theme in THEMES:
        write(f"activity-{theme}.svg", panel(theme, False, days, total))
        write(f"activity-compact-{theme}.svg", panel(theme, True, days, total))
    print(f"{len(days)} days, {total} contributions")


if __name__ == "__main__":
    main()
