"""Draws a rail design: low rail panels over one rack, with an upright panel per plane crossing above them.

Rail + Spine: each rail panel holds its Tier 1 switch, and the one plane above holds the Spine and Super Spine.
Multi-Rail + Multi-Planar: the rails cross the planes, and the Tier 1 switch (leaf) of rail r in plane p is at their
crossing. It connects only to sub-interface i(p) of the NICs on rail r. The Spine and Super Spine are higher up in each plane.
"""
from __future__ import annotations

from html import escape
from math import atan2, cos, degrees, radians, sin

from .diagram import (DEEP, HIGH, INK, KEY_X, MAX_ROWS, MUTED, PLANE_LINE, SERVER_LINE, START_TILT,
                      START_TURN, TIER, W, WIDE, _sample)
from .engine import FabricResult

COLORS = ["#2f6fd0", "#d9622f", "#1f8f6b", "#b3398c", "#7a4fd0", "#b8860b", "#c03a4a", "#17849c",
          "#5c7f1f", "#8a5a2b", "#4d5fb3", "#c2487a", "#2c9a3f", "#96602f", "#64748b", "#a04fc4"]
LOW, TOP = 8, 62  # bottom and top of a rail panel above the rack
PLANE_LOW, PLANE_TOP = 315, 435  # the same for the spine panel with 2 tiers, high enough to clear the rails
TIER_GAP = 130  # from the Spine up to the Super Spine
NODES = 4  # switches drawn per tier in a plane, above Tier 1
SHARED = {2: "#64707d", 3: "#26323f"}  # switches that all rails of a plane share, where color stands for the rail


def _plural(count: int, word: str) -> str:
    return f"{count:,} {word}{'s' * (count != 1)}"


def render_rails(r: FabricResult, turn: float = 0, tilt: float = 0, show: str = "all") -> str:
    """See render_svg."""
    p = r.params
    tiers, servers = r.tiers, p["servers_per_rack"]
    spine, planes, multi = tiers > 1, p["planes"], p["striping"] == "multi"
    upper = list(range(1 if multi else 2, tiers + 1))  # the tiers drawn inside the planes
    levels = max(2, tiers) if multi else len(upper)  # height of a plane
    per_rail = r.nics_per_server // r.rails  # NICs that a server has on each rail
    one_rail, one_plane = (multi and show == x for x in ("rail", "plane"))
    plane_u = [.5] if one_plane else [(i + .5) / planes for i in range(planes)]
    rails = _sample(r.rails, MAX_ROWS)  # too many to draw: the first ones and the last
    step = 22 if len(rails) <= 8 else 17
    height = max(790 + TIER_GAP * levels if upper else 560, 594 + 56 * (tiers - 1) + step * len(rails) + (36 + 20 * planes) * multi)
    ceiling = PLANE_TOP + TIER_GAP * (levels - 1) if upper else TOP
    yaw, pitch = radians(START_TURN + turn), radians(min(90, max(4, START_TILT + tilt)))
    if sin(yaw) > .7:  # seen from the side, the planes are behind each other: number them from the front
        plane_u.reverse()
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {height}" width="{W}" height="{height}" '
           'font-family="Helvetica Neue, Helvetica, Arial, sans-serif">', f'<rect width="{W}" height="{height}" fill="#ffffff"/>']
    add = out.append

    # u runs along the servers, v goes back along the NICs, z is up.
    def flat(u, v, z=0.0):
        return (WIDE * cos(yaw) * (u - .5) + DEEP * sin(yaw) * (v - .5),
                sin(pitch) * (WIDE * sin(yaw) * (u - .5) - DEEP * cos(yaw) * (v - .5)) - HIGH * cos(pitch) * z)

    ends = [flat(u, v, z) for u in (-.03, 1.03) for v in (-.04, 1.04) for z in (0, ceiling)]
    xs, ys = [e[0] for e in ends], [e[1] for e in ends]
    scale = min(1.05, (KEY_X - 65) / (max(xs) - min(xs)), (height - 170) / (max(ys) - min(ys)))
    ox, oy = KEY_X / 2 - scale * (min(xs) + max(xs)) / 2, (height + 30) / 2 - scale * (min(ys) + max(ys)) / 2

    def pt(u, v, z=0.0):
        x, y = flat(u, v, z)
        return x * scale + ox, y * scale + oy

    def poly(points, fill, stroke, width=1.5, opacity=1.0):
        d = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
        add(f'<polygon points="{d}" fill="{fill}" fill-opacity="{opacity}" stroke="{stroke}" stroke-width="{width}"/>')

    def line(a, b, color, opacity):
        add(f'<line x1="{a[0]:.1f}" y1="{a[1]:.1f}" x2="{b[0]:.1f}" y2="{b[1]:.1f}" stroke="{color}" stroke-opacity="{opacity:.2f}"/>')

    def switch(at, color):
        add(f'<circle cx="{at[0]:.1f}" cy="{at[1]:.1f}" r="{8.5 * max(scale, .8):.1f}" fill="{color}" stroke="#ffffff" stroke-width="1.2"/>')

    def text(x, y, s, size=14, color=INK, weight=400):
        add(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{color}" font-weight="{weight}">{escape(s)}</text>')

    def halo(x, y, s, size, color, anchor="start"):
        """Text that stays readable on top of lines."""
        add(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{color}" font-weight="700" text-anchor="{anchor}" '
            f'stroke="#ffffff" stroke-width="4" paint-order="stroke">{escape(s)}</text>')

    def upright(a, b):
        """Angle of text that runs along a-b and is never upside down."""
        return (degrees(atan2(b[1] - a[1], b[0] - a[0])) + 90) % 180 - 90

    def label(a, b, s, size, color, dy=-6, higher_end=True):
        """Text along edge a-b, from its higher end or else its left one."""
        left, right = sorted([a, b])
        at_left = left[1] <= right[1] or not higher_end
        x, y = left if at_left else right
        add(f'<text transform="translate({x:.1f} {y:.1f}) rotate({upright(a, b):.2f})" x="{4 if at_left else -4}" y="{dy}" font-size="{size}" '
            f'fill="{color}" font-weight="700" text-anchor="{"start" if at_left else "end"}">{escape(s)}</text>')

    def edge_label(a, b, s, size):
        """Text centered on a floor edge, outside the rack."""
        x, y, mid, angle = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2, pt(.5, .5), upright(a, b)
        above = (y - mid[1]) * cos(radians(angle)) < (x - mid[0]) * sin(radians(angle))
        add(f'<text transform="translate({x:.1f} {y:.1f}) rotate({angle:.2f})" y="{-7 if above else size + 3}" font-size="{size}" '
            f'fill="{PLANE_LINE}" font-weight="600" text-anchor="middle">{s}</text>')

    text(40, 42, f"{r.gpus:,} GPU fabric, {'multi-rail + multi-planar' if multi else 'rail' + ' + spine' * spine}{': Rail 1 only' * one_rail}{': Plane 1 only' * one_plane}", 26, INK, 700)
    split = f" split into {planes} x {p['nic_speed'] // planes}G" if planes > 1 else ""
    text(40, 66, f"{_plural(tiers, 'tier')}, {_plural(r.rails, 'rail')}, {_plural(planes, 'plane') + ', ' if multi else ''}{_plural(r.total_switches, 'switch').replace('switchs', 'switches')}, "
                 f"{r.total_links:,} links, {p['nic_speed']}G NICs{split}", 15, MUTED)

    # Rack floor
    poly([pt(-.03, -.04), pt(1.03, -.04), pt(1.03, 1.04), pt(-.03, 1.04)], "#f8f9fc", "#d9dfe9")
    sw = 1 / servers
    gutter = min(sw * .14, .02)
    for s in range(servers):
        a, b = s * sw + gutter, (s + 1) * sw - gutter
        poly([pt(a, 0), pt(b, 0), pt(b, 1), pt(a, 1)], "#ffffff", SERVER_LINE)
    rows = [((i + .5) / len(rails), rail, COLORS[i % len(COLORS)]) for i, rail in enumerate(rails)][:1 if one_rail else None]
    dots = per_rail if servers * per_rail <= 16 else 1  # NICs drawn per server on each rail
    nic_x = [(s + .5 + (d - (dots - 1) / 2) * .6 / dots) * sw for s in range(servers) for d in range(dots)]
    for v, _, color in rows:
        for u in nic_x:
            x, y = pt(u, v)
            add(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{4.2 if len(rails) <= 8 else 3.2}" fill="{color}"/>')

    # Rails, far to near. In Rail + Spine, each has one Tier 1 switch for the servers of this rack.
    hubs = [pt(.5, v, TOP - 15) for v, _, _ in rows]
    # In Multi-Rail + Multi-Planar, the rails cross the bottom half of the planes, with a Tier 1 switch at every crossing.
    z = (PLANE_LOW + PLANE_TOP) / 2 + 8
    low, top = (z - (TOP - LOW) / 2, z + (TOP - LOW) / 2) if multi else (LOW, TOP)
    row_v = {t: [v for v, _, _ in rows] if t == 1 else [(j + .5) / NODES for j in range(NODES)] for t in upper}

    def plane(u):
        """The panel of a plane with its links and switches, except Tier 1. Returns where its switches are, by tier."""
        nodes = {t: [pt(u, v, z + TIER_GAP * n) for v in row_v[t]] for n, t in enumerate(upper)}
        poly([pt(u, 0, PLANE_LOW), pt(u, 1, PLANE_LOW), pt(u, 1, ceiling), pt(u, 0, ceiling)], "#e8f2fb", PLANE_LINE, 1.8, .3)
        for t in upper[:-1]:
            for node in nodes[t]:
                for above in nodes[t + 1]:
                    line(node, above, SHARED[2] if multi else TIER[2], .5 if multi else .75)
        for t in upper:
            for node in nodes[t] if t > 1 else ():
                switch(node, (SHARED if multi else TIER)[t])
        return nodes

    far_first = sorted(range(len(plane_u)), key=lambda i: plane_u[i], reverse=sin(yaw) < 0)
    if multi:  # sub-interface i(p) of every NIC on a rail goes to that rail's switch in plane p
        for v, _, color in rows:
            for nic in nic_x:
                for u in plane_u:
                    line(pt(nic, v), pt(u, v, z), color, .6)
        leaves = {i: plane(plane_u[i])[1] for i in far_first}
    inside = abs(cos(yaw)) > .7 and pitch < radians(35)  # else the panels are seen from their end or from above
    for (v, rail, color), hub in sorted(zip(rows, hubs), key=lambda x: x[0][0], reverse=cos(yaw) >= 0):
        for u in () if multi else nic_x:
            line(pt(u, v), hub, color, .5)
        poly([pt(-.02, v, low), pt(1.02, v, low), pt(1.02, v, top), pt(-.02, v, top)], color, color, 1.8, .16)
        if not multi:
            switch(hub, color)
        if inside and len(rails) > 8:  # too close together for text inside: use the free space beside the panel
            left, right = sorted([pt(-.02, v, top), pt(1.02, v, top)])
            to_right = sin(yaw) * cos(yaw) >= 0  # panels further back are further to the right
            x, y = (left[0] - 5, left[1] + 7) if to_right else (right[0] + 5, right[1] + 7)
            add(f'<text x="{x:.1f}" y="{y:.1f}" font-size="10" fill="{color}" font-weight="700" '
                f'text-anchor="{"end" if to_right else "start"}">Rail {rail + 1}</text>')
        elif inside:
            label(pt(-.02, v, top - 16), pt(1.02, v, top - 16), f"Rail {rail + 1}", 11, color, 1, False)
        else:
            label(pt(-.02, v, top), pt(1.02, v, top), f"Rail {rail + 1}", 13 if len(rails) <= 8 else 10, color)

    if multi:
        for i in far_first:
            for (_, rail, color), (x, y) in zip(rows, leaves[i]):
                switch((x, y), color)
                if cos(pitch) > .35:
                    halo(x + 9, y - 9, f"L{rail + 1}", 11, color)
            label(pt(plane_u[i], 0, ceiling), pt(plane_u[i], 1, ceiling), f"Plane {i + 1}", 15, PLANE_LINE, -7)
    elif upper:  # one plane above the rails, crossing them at a right angle
        faint = min(1, 8 / len(rails)) ** .5
        for hub in hubs:
            for v in row_v[2]:
                line(hub, pt(.5, v, z), TIER[2], .6 * faint)
        plane(.5)
        label(pt(.5, 0, ceiling), pt(.5, 1, ceiling), r.tier_names[tiers], 15, PLANE_LINE, -7)
        if tiers == 3:  # seen from above, the two edges meet, so this label goes below its edge
            label(pt(.5, 0, PLANE_LOW), pt(.5, 1, PLANE_LOW), r.tier_names[2], 15, PLANE_LINE, -8 if cos(pitch) > .35 else 17)
        for (_, _, color), hub in zip(rows, hubs):  # again, so that the links do not cover the rail switches
            switch(hub, color)

    front = -.04 if cos(yaw) >= 0 else 1.04
    near = (0, .5) if cos(yaw) >= 0 else (1, .5)
    side = 1 - gutter if sin(yaw) >= 0 else gutter
    edge_label(pt(-.03, front), pt(1.03, front), "Rack", 16)
    edge_label(pt(side, near[0]), pt(side, near[1]), "Server", 14)

    # Key, on the right
    x, y = KEY_X, 120
    for t in range(tiers, 0, -1):
        count = r.switches_by_tier[t]
        text(x, y, r.tier_names[t], 16, INK, 700)
        text(x, y + 22, f"{count:,} switch{'es' * (count != 1)}" + (f", {count // r.rails:,} per rail" if t == 1 else ""), 14)
        y += 56 if t > 1 else 32
    for _, rail, color in rows:
        y += step
        add(f'<circle cx="{x + 8}" cy="{y - 5}" r="6" fill="{color}"/>')
        text(x + 24, y, f"Rail {rail + 1}: NIC {rail * per_rail + 1}" + (f" to {(rail + 1) * per_rail}" if per_rail > 1 else "") + f", L{rail + 1}" * multi, 14)
    if multi:
        y += 36
        text(x, y, "NIC Sub-interfaces", 16, INK, 700)
        for i in range(len(plane_u)):
            y += 20
            text(x, y, f"i{i + 1}: {p['nic_speed'] // planes}G to Plane {i + 1}", 14)
    y += 36
    text(x, y, "GPU Rail Cluster Size", 16, INK, 700)
    text(x, y + 22, f"{r.rail_cluster_gpus:,} GPUs", 14)
    y += 54
    text(x, y, "GPU Rail Clusters", 16, INK, 700)
    lines = [f"{r.rail_groups:,} in the total fabric"]
    last = r.gpus - (r.rail_groups - 1) * r.rail_cluster_gpus
    if last < r.rail_cluster_gpus:
        lines.append(f"{'Last cluster has' if r.rail_groups > 1 else 'This design uses'} {last:,} GPUs")
    for s in lines:
        y += 22
        text(x, y, s, 14)
    y += 36
    text(x, y, "Links", 16, INK, 700)
    for name, c in reversed(list(r.switch_links.items())):
        y += 22
        text(x, y, f"{' to '.join(r.tier_names[int(t[1])] for t in name.split('-'))}: {c:,}", 14)
    y += 22
    text(x, y, f"NIC to Tier 1: {r.nic_links:,}", 14)
    y += 36
    text(x, y, _plural(r.racks, "rack"), 16, INK, 700)
    for s in (_plural(r.servers, "server"), f"{_plural(servers, 'server')} per rack", f"{_plural(p['gpus_per_server'], 'GPU')} per server",
              f"{_plural(r.nics_per_server, 'NIC')} per server"):
        y += 21
        text(x, y, s, 14)

    note = "Drawing shows 1 rack"
    if len(rails) < r.rails:
        note += f", {len(rails)} of {r.rails} rails"
    if spine:
        note += f", and always {NODES} {'Spine' if tiers == 2 else 'Spine and Super Spine'} switches{' per plane' * multi}"
    if dots < per_rail:
        note += f", with 1 of {per_rail} NICs per server on each rail"
    note += ". "
    shared = "one Tier 1 switch per rail"
    if multi:
        shared = f"Tier 1 switch{'es' * (r.rails > 1)} L1{f' to L{r.rails}' * (r.rails > 1)} in every plane"
    if r.rail_groups > 1:
        note += f"Every {r.rail_cluster_gpus // p['gpus_per_server']:,} servers share {shared}, forming one GPU rail cluster."
    else:
        note += f"All servers share {shared}."
    text(40, height - 18, note, 13, MUTED)
    if tiers == 3:
        reach = r.switches_by_tier[3] * r.pods_per_plane // r.switches_by_tier[2]
        if reach < r.switches_per_plane[3]:
            text(40, height - 38, f"The lines are simplified: each Spine switch connects to {reach} of the "
                                  f"{r.switches_per_plane[3]:,} Super Spine switches.", 13, MUTED)
    add("</svg>")
    return "\n".join(out)
