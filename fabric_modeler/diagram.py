"""Draws a FabricResult as a color SVG: upright network planes over one rack of servers."""
from __future__ import annotations

from html import escape
from math import atan2, cos, degrees, isfinite, radians, sin
from typing import List

from .engine import FabricResult

TIER = {1: "#4a94dc", 2: "#4a6fe0", 3: "#7a4fd0"}
LAST_TIER = {1: "#ee8450", 2: "#d9622f", 3: "#a8431a"}  # the last plane has its own color family
PLANE_LINE, LAST_LINE = "#3f7fbf", "#c8643c"
NIC_COLORS = ("#5b9fe0", "#6b8fe8")
LAST_NIC, SERVER_LINE, INK, MUTED = "#ee8450", "#6f4a8e", "#26323f", "#66717d"
MAX_PLANES, MAX_NODES, MAX_ROWS = 8, 4, 16
W, KEY_X = 1380, 1165
# The rack is WIDE x DEEP and is seen from START_TURN to the side and START_TILT above, in degrees.
WIDE, DEEP, HIGH = 753.71, 1145.88, 1.0190
START_TURN, START_TILT = 14.4066, 11.0672


def render_svg(r: FabricResult, turn: float = 0, tilt: float = 0, show: str = "all") -> str:
    """Draw the fabric. turn and tilt rotate the view, in degrees from the starting view.

    show is "all", or for Multi-Rail + Multi-Planar also "rail" or "plane", to draw only Rail 1 or only Plane 1.
    """
    if not (isfinite(turn) and isfinite(tilt)):
        raise ValueError("The viewing angle must be a number.")
    if r.rails:
        from .diagram_rails import render_rails
        return render_rails(r, turn, tilt, show)
    p = r.params
    planes, tiers = p["planes"], r.tiers
    servers, nics = p["servers_per_rack"], r.nics_per_server
    # Too many planes or NICs to draw: keep the first ones and the last.
    plane_ids = _sample(planes, MAX_PLANES)
    rows = _sample(nics, MAX_ROWS)

    per_nic = r.links_per_nic

    def plane_of(nic, j=0):
        """Plane that link j of a NIC goes to."""
        if per_nic == 1:
            return nic * planes // nics  # contiguous blocks, so that a plane stands over its own NICs
        return (nic * per_nic + j) % planes  # deal the links out in turn, so that each NIC reaches many planes

    out: List[str] = []
    add = out.append

    # u runs along the servers, v goes back along the NICs, z is up.
    base, gap = 60, {1: 0, 2: 165, 3: 125}[tiers]
    top = base + gap * (tiers - 1) + 55
    fx, fy = 60, max(560, 120 + 213 + top)
    height = fy + 100
    yaw, pitch = radians(START_TURN + turn), radians(min(90, max(4, START_TILT + tilt)))
    ax, ay = WIDE * cos(yaw), WIDE * sin(yaw) * sin(pitch)
    bx, by = DEEP * sin(yaw), -DEEP * cos(yaw) * sin(pitch)
    up = HIGH * cos(pitch)
    # Turn about the middle of the rack, then shrink and shift the drawing only as far as needed to fit beside the key.
    mx, my = fx + (730 + 285) / 2, fy + (36 - 213) / 2
    def flat(u, v, z=0.0):
        return mx + ax * (u - .5) + bx * (v - .5), my + ay * (u - .5) + by * (v - .5) - up * z
    corners = [flat(u, v, z) for u in (-.03, 1.06) for v in (-.04, 1.04) for z in (0, top)]
    xs, ys = [c[0] for c in corners], [c[1] for c in corners]
    x0, x1, y0, y1 = 24, KEY_X - 25, 100, height - 50
    scale = min(1, (x1 - x0) / (max(xs) - min(xs)), (y1 - y0) / (max(ys) - min(ys)))
    def shift(lo, hi, start, end):
        return max(start - lo * scale, min(end - hi * scale, (start + end) / 2 * (1 - scale)))
    dx, dy = shift(min(xs), max(xs), x0, x1), shift(min(ys), max(ys), y0, y1)
    def pt(u, v, z=0.0):
        x, y = flat(u, v, z)
        return x * scale + dx, y * scale + dy
    # 0 in the starting view, where the planes overlap, to 1 once the turn or tilt sets them apart.
    apart = min(1, max(0, abs(sin(yaw)) - .25, sin(pitch) - .2) / .4)

    def poly(points, fill, stroke, width=1.5, opacity=1.0):
        d = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
        add(f'<polygon points="{d}" fill="{fill}" fill-opacity="{opacity}" stroke="{stroke}" stroke-width="{width}"/>')

    def line(a, b, color, width, opacity):
        add(f'<line x1="{a[0]:.1f}" y1="{a[1]:.1f}" x2="{b[0]:.1f}" y2="{b[1]:.1f}" stroke="{color}" '
            f'stroke-width="{width}" stroke-opacity="{opacity}"/>')

    def text(x, y, s, size=14, color=INK, weight=400, anchor="start"):
        add(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{color}" font-weight="{weight}" '
            f'text-anchor="{anchor}">{escape(s)}</text>')

    add(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {height}" width="{W}" height="{height}" '
        f'font-family="Helvetica Neue, Helvetica, Arial, sans-serif">')
    add(f'<rect width="{W}" height="{height}" fill="#ffffff"/>')
    text(40, 42, f"{r.gpus:,} GPU fabric", 26, INK, 700)
    text(40, 66, f"{tiers} tier{'s' * (tiers > 1)}, {planes} plane{'s' * (planes > 1)}, "
                 f"{r.total_switches:,} switch{'es' * (r.total_switches > 1)}, {r.total_links:,} links, {p['nic_speed']}G NICs"
                 + (f" as {per_nic} x {r.nic_link_speed}G" if per_nic > 1 else ""), 15, MUTED)

    def upright(a, b):
        """Angle of text that runs along a-b and is never upside down."""
        return (degrees(atan2(b[1] - a[1], b[0] - a[0])) + 90) % 180 - 90

    def edge_label(a, b, s, offset, size=16):
        """Text centered on edge a-b, parallel to it, upright, and `offset` px outside the rack."""
        angle = upright(a, b)
        mid, cx = pt(.5, .5), radians(angle)
        above = ((a[1] + b[1]) / 2 - mid[1]) * cos(cx) < ((a[0] + b[0]) / 2 - mid[0]) * sin(cx)
        if above:
            offset = size * .7 - offset
        add(f'<text transform="translate({(a[0] + b[0]) / 2:.1f} {(a[1] + b[1]) / 2:.1f}) rotate({angle:.2f})" y="{offset}" '
            f'font-size="{size}" fill="{PLANE_LINE}" font-weight="600" text-anchor="middle">{escape(s)}</text>')

    # Rack floor
    poly([pt(-.03, -.04), pt(1.06, -.04), pt(1.06, 1.04), pt(-.03, 1.04)], "#f8f9fc", "#d9dfe9")
    sw = 1 / servers
    gutter = min(sw * .14, .02)
    width = min(sw - 2 * gutter, .11) / per_nic
    def nic_pt(s, row, j=0):  # one dot per link: a subrated NIC is a short row of dots
        return pt((s + .5) * sw + (j - (per_nic - 1) / 2) * width, (row + .5) / len(rows))
    for s in range(servers):
        a, b = s * sw + gutter, (s + 1) * sw - gutter
        poly([pt(a, 0), pt(b, 0), pt(b, 1), pt(a, 1)], "#ffffff", SERVER_LINE)
    dot = max(scale, .85) * max(2.4, min(4.2, 60 / len(rows)))
    if per_nic > 1:
        dot = min(dot, 730 * width * .42)
    for row, nic in enumerate(rows):
        for s in range(servers):
            for j in range(per_nic):
                plane = plane_of(nic, j)
                fill = LAST_NIC if planes > 1 and plane == planes - 1 else NIC_COLORS[plane % 2]
                x, y = nic_pt(s, row, j)
                add(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{dot:.1f}" fill="{fill}"/>')

    bold = apart * min(1, 300 / (len(rows) * servers * per_nic))  # keep the NIC links light where there are many

    # Planes, far to near
    count = {t: r.switches_per_plane[t] for t in range(1, tiers + 1)}
    shown = {t: min(c, MAX_NODES) for t, c in count.items()}
    order = range(len(plane_ids))
    if cos(yaw) >= 0:
        order = order[::-1]
    for i in order:
        pid = plane_ids[i]
        front, back = i == order[-1], planes > 1 and pid == planes - 1
        def strength(near, last, other, apart=apart):  # the planes in the middle are faint only while the others cover them
            low = last if back else other
            return near if front else round(low + (max(low, near * .8) - low) * apart, 3)
        v = (i + .5) / len(plane_ids)
        color = LAST_LINE if back else PLANE_LINE
        rim = "#8a3a16" if back else "#3b4654"
        tier = LAST_TIER if back else TIER
        fade = strength(1.0, .85, .28)

        def node(t, j):
            return pt((j + .5) / shown[t], v, base + gap * (t - 1))

        def nic_links(which):
            for row in which:
                for j in range(per_nic):
                    if plane_of(rows[row], j) == pid:
                        for s in range(servers):
                            line(nic_pt(s, row, j), node(1, s * shown[1] // servers), tier[1], round(.8 + .5 * bold, 2),
                                 strength((.55 if per_nic == 1 else .3) + .25 * bold, .16, .16, bold))

        # A single plane has NICs on both sides: the links of those in front of it go over it.
        nearer = [row for row in range(len(rows)) if planes == 1 and ((row + .5) / len(rows) < v) == (cos(yaw) >= 0)]
        nic_links(row for row in range(len(rows)) if row not in nearer)
        poly([pt(-.02, v, 22), pt(1.02, v, 22), pt(1.02, v, top), pt(-.02, v, top)],
             "#fdeee8" if back else "#e8f2fb", color, 1.8, .38)
        nic_links(nearer)
        for t in range(1, tiers):
            for a in range(shown[t]):
                for b in range(shown[t + 1]):
                    # In 3 tiers, T1-T2 stays inside a pod: the drawing shows two half-width pods.
                    if tiers == 3 and t == 1 and r.pods_per_plane > 1 and (a * 2 // shown[1]) != (b * 2 // shown[2]):
                        continue
                    # T2 number j of every pod reaches only T3 group j.
                    if tiers == 3 and t == 2 and r.pods_per_plane > 1 and shown[2] == shown[3] == 4 and a % 2 != b // 2:
                        continue
                    line(node(t, a), node(t + 1, b), tier[t], 1, strength(.75, .3, .13))
        for t in range(1, tiers + 1):
            for j in range(shown[t]):
                x, y = node(t, j)
                add(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{(8.5 if t == 1 else 10) * scale:.1f}" fill="{tier[t]}" '
                    f'fill-opacity="{fade}" stroke="{rim}" stroke-opacity="{fade}" stroke-width="1.4"/>')
        # Side by side, every plane is named. Otherwise only the nearest and the last are.
        beside = apart > .5 and abs(bx) * scale / len(plane_ids) > 64
        if beside or front or back:
            left, right = sorted([pt(-.02, v, top), pt(1.02, v, top)])
            at_left = left[1] <= right[1] if apart > .5 else front
            x, y = left if at_left else right
            add(f'<text transform="translate({x:.1f} {y:.1f}) rotate({upright(left, right):.2f})" x="{4 if at_left else -4}" y="-9" '
                f'font-size="18" fill="{color}" font-weight="600" text-anchor="{"start" if at_left else "end"}">Plane {pid + 1}</text>')

    # Drawn last so that the planes do not cover them
    near, far = (0, .5) if cos(yaw) >= 0 else (1, .5)
    edge = -.04 if near == 0 else 1.04
    edge_label(pt(-.03, edge), pt(1.06, edge), "Rack", 19)
    side = 1 - gutter if sin(yaw) >= 0 else gutter
    edge_label(pt(side, near), pt(side, far), "Server", 15, 14)

    # Key, on the right
    x, y = KEY_X, 128
    text(x, y, "Switches", 16, INK, 700)
    for t in range(tiers, 0, -1):
        y += 30
        add(f'<circle cx="{x + 9}" cy="{y - 5}" r="8" fill="{TIER[t]}"/>')
        text(x + 26, y, f"Tier {t}: {r.switches_by_tier[t]:,}", 15, INK, 600)
        if planes > 1:
            y += 18
            text(x + 26, y, f"{count[t]:,} per plane", 13, MUTED)
    y += 40
    text(x, y, "Links", 16, INK, 700)
    for name, c in reversed(list(r.switch_links.items())):
        y += 24
        text(x, y, f"{name.replace('-', ' to ').replace('T', 'Tier ')}: {c:,}", 14)
    y += 24
    text(x, y, f"NIC to Tier 1: {r.nic_links:,}", 14)
    y += 40
    text(x, y, f"{r.racks:,} rack{'s' * (r.racks > 1)}", 16, INK, 700)
    for s in (f"{servers} server{'s' * (servers > 1)} per rack", f"{p['gpus_per_server']} GPU{'s' * (p['gpus_per_server'] > 1)} per server", f"{nics} NIC{'s' * (nics > 1)} per server",
              *([f"{per_nic} links per NIC", f"{r.links_per_server} NIC links per server"] if per_nic > 1 else [])):
        y += 22
        text(x, y, s, 14)

    note = ["1 rack"]
    if any(count[t] > shown[t] for t in count):
        note.append(f"up to {MAX_NODES} switches per tier")
    if len(plane_ids) < planes:
        note.append(f"{len(plane_ids)} of {planes} planes")
    if len(rows) < nics:
        note.append(f"{len(rows)} of {nics} NICs per server")
    dots = f" Each group of {per_nic} dots is one NIC." if per_nic > 1 else ""
    text(40, height - 18, "Drawing is simplified to " + ", ".join(note) + ". The counts are for the whole fabric." + dots, 13, MUTED)
    add("</svg>")
    return "\n".join(out)


def _sample(total: int, limit: int) -> List[int]:
    return list(range(total)) if total <= limit else list(range(limit - 1)) + [total - 1]
