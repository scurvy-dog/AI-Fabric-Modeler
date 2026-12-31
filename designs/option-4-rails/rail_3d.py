"""Test drawings for option 4: rails in 3D over one rack, with one to three tiers. Run it to write the SVG files.

Each rail is a low panel that stands on the row of NICs with its number, in its own color, with one Tier 1 switch.
Rails = NICs per server. With Tier 2, half of every Tier 1 switch's ports go up, and the Tier 2 switches are either
shared by all rails or separate for each rail. With `planes`, the shared Tier 2 is drawn as upright planes that cross the
rails, and each Tier 1 switch divides its uplinks evenly over the planes.
With three tiers, every plane also holds its share of the Tier 3 switches. Uses the same viewing angles as fabric_modeler/diagram.py.
"""
import sys
from math import atan2, cos, degrees, radians, sin
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from fabric_modeler.diagram import (  # noqa: E402
    DEEP, HIGH, INK, KEY_X, LAST_LINE, LAST_TIER, MUTED, PLANE_LINE, SERVER_LINE, START_TILT, START_TURN, TIER, W, WIDE)

COLORS = ["#2f6fd0", "#d9622f", "#1f8f6b", "#b3398c", "#7a4fd0", "#b8860b", "#c03a4a", "#17849c",
          "#5c7f1f", "#8a5a2b", "#4d5fb3", "#c2487a", "#2c9a3f", "#96602f", "#64748b", "#a04fc4"]
SHARED = "#44546a"  # Tier 2 switches that serve every rail
LOW, TOP = 8, 62  # bottom and top of a rail panel above the rack
UP_LOW, UP_TOP = 275, 329  # the same for Tier 2, high enough to clear the rails
PLANE_LOW, PLANE_TOP = 315, 435
PLANES = (1, 2, 4, 8)  # the uplinks of a Tier 1 switch divide evenly over these
TIER_GAP = 130  # from Tier 2 up to Tier 3 inside a plane


def size(gpus=8, nics=8, ports=64, tiers=1, shared=True):
    """Counts for a full fabric with one plane and no breakout."""
    if tiers == 1:  # one switch per rail, and every port goes to a server
        return dict(group=ports, groups=1, servers=ports, gpus=ports * gpus, t1=nics, t2=0, t3=0, nic_links=ports * nics, up_links=0, top_links=0)
    if tiers == 3:
        # Tier 2 also keeps half its ports for Tier 3. A pod is half x half switches, and Tier 3 connects one pod per port.
        half = ports // 2
        if not shared or half % nics:
            raise ValueError("Three tiers need a shared Tier 2, and rails that divide half the switch ports.")
        pods, pod_groups = ports, half // nics
        servers = pods * pod_groups * half
        return dict(group=half, groups=pods * pod_groups, servers=servers, gpus=servers * gpus, t1=pods * half, t2=pods * half,
                    t3=half * half, nic_links=servers * nics, up_links=pods * half * half, top_links=pods * half * half, pods=pods)
    group = ports // 2  # servers that share one set of rail switches
    reach = ports  # Tier 1 switches that one set of Tier 2 switches connects
    groups = reach // nics if shared else reach
    if not groups:
        raise ValueError("More rails than one set of Tier 2 switches can connect.")
    t1 = groups * nics
    t2 = ports // 2 * (1 if shared else nics)
    servers = groups * group
    return dict(group=group, groups=groups, servers=servers, gpus=servers * gpus, t1=t1, t2=t2, t3=0,
                nic_links=servers * nics, up_links=t1 * (ports // 2), top_links=0)


def draw(gpus=8, nics=8, servers=14, ports=64, tiers=1, shared=True, planes=0, turn=0.0, tilt=0.0):
    n = size(gpus, nics, ports, tiers, shared)
    if (planes or tiers == 3) and (planes not in PLANES or tiers == 1 or not shared):
        raise ValueError(f"Planes need a shared Tier 2, and there can be {PLANES} of them.")
    plane_top = PLANE_TOP + TIER_GAP * (tiers - 2)
    height = 560 if tiers == 1 else 790 + TIER_GAP * (tiers - 1) if planes else 810
    ceiling = TOP if tiers == 1 else plane_top if planes else UP_TOP
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {height}" width="{W}" height="{height}" '
           'font-family="Helvetica Neue, Helvetica, Arial, sans-serif">', f'<rect width="{W}" height="{height}" fill="#fff"/>']
    add = out.append
    yaw, pitch = radians(START_TURN + turn), radians(START_TILT + tilt)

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
        add(f'<polygon points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in points)}" fill="{fill}" fill-opacity="{opacity}" '
            f'stroke="{stroke}" stroke-width="{width}"/>')

    def line(a, b, color, opacity, tag, width=1):
        add(f'<line {tag} x1="{a[0]:.1f}" y1="{a[1]:.1f}" x2="{b[0]:.1f}" y2="{b[1]:.1f}" stroke="{color}" '
            f'stroke-width="{width}" stroke-opacity="{opacity}"/>')

    def dot(p, color, tag):
        add(f'<circle {tag} cx="{p[0]:.1f}" cy="{p[1]:.1f}" r="8.5" fill="{color}" stroke="#fff" stroke-width="1.2"/>')

    def text(x, y, s, size=14, color=INK, weight=400):
        add(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{color}" font-weight="{weight}">{s}</text>')

    def along(a, b, s, size, color, dx, dy, anchor="start", at=None):
        """Text parallel to a-b, starting at a unless `at` is given."""
        angle = (degrees(atan2(b[1] - a[1], b[0] - a[0])) + 90) % 180 - 90
        x, y = at or a
        add(f'<text transform="translate({x:.1f} {y:.1f}) rotate({angle:.2f})" x="{dx}" y="{dy}" font-size="{size}" '
            f'fill="{color}" font-weight="700" text-anchor="{anchor}">{s}</text>')

    text(40, 42, f"{n['gpus']:,} GPU fabric, rail optimized", 26, INK, 700)
    text(40, 66, f"{tiers} tier{'s' * (tiers > 1)}, {nics} rails, {n['t1'] + n['t2'] + n['t3']:,} switches, {n['nic_links'] + n['up_links'] + n['top_links']:,} links, 800G NICs"
         + (f". {'Tier 2 has' if tiers == 2 else 'Tiers 2 and 3 have'} {planes} plane{'s' * (planes > 1)}, and every rail connects to {'it' if planes == 1 else 'each one'}." if planes else "")
         + ("" if tiers == 1 or planes else ". Tier 2 is shared by all rails." if shared else ". Each rail has its own Tier 2."), 15, MUTED)

    poly([pt(-.03, -.04), pt(1.03, -.04), pt(1.03, 1.04), pt(-.03, 1.04)], "#f8f9fc", "#d9dfe9")
    sw = 1 / servers
    gutter = min(sw * .14, .02)
    for s in range(servers):
        a, b = s * sw + gutter, (s + 1) * sw - gutter
        poly([pt(a, 0), pt(b, 0), pt(b, 1), pt(a, 1)], "#fff", SERVER_LINE)

    def row(rail):
        return (rail + .5) / nics

    spread = [.14, .38, .62, .86]  # the Tier 2 switches drawn
    for rail in range(nics):
        for s in range(servers):
            x, y = pt((s + .5) * sw, row(rail))
            add(f'<circle data-nic="{rail + 1}" cx="{x:.1f}" cy="{y:.1f}" r="4.2" fill="{COLORS[rail]}"/>')
    beside = abs(cos(yaw)) <= .7  # panels seen nearly from the end
    for rail in reversed(range(nics)):  # far to near
        v, color = row(rail), COLORS[rail]
        hub = pt(.5, v, TOP - 15)
        for s in range(servers):
            line(pt((s + .5) * sw, v), hub, color, .5, f'data-rail="{rail + 1}"')
        poly([pt(-.02, v, LOW), pt(1.02, v, LOW), pt(1.02, v, TOP), pt(-.02, v, TOP)], color, color, 1.8, .16)
        if tiers == 2 and not shared:
            for u in spread:
                line(hub, pt(u, v, UP_TOP - 15), color, .7, f'data-up="{rail + 1}"')
            poly([pt(-.02, v, UP_LOW), pt(1.02, v, UP_LOW), pt(1.02, v, UP_TOP), pt(-.02, v, UP_TOP)], color, color, 1.8, .1)
            for u in spread:
                dot(pt(u, v, UP_TOP - 15), color, 'data-t2="1"')
        dot(hub, color, f'data-switch="{rail + 1}"')
        if beside:
            a, b = pt(-.02, v, TOP), pt(1.02, v, TOP)
            along(a, b, f"Rail {rail + 1}", 13, color, 4, -6)
        else:  # inside the panel, at its left end
            along(pt(-.02, v, TOP - 16), pt(1.02, v, TOP - 16), f"Rail {rail + 1}", 11, color, 4, 1)
    if planes:  # upright, across every rail, far to near
        z = (PLANE_LOW + PLANE_TOP) / 2 + 8
        order = range(planes) if sin(yaw) >= 0 else range(planes)[::-1]
        for i in order:
            u, last = (i + .5) / planes, planes > 1 and i == planes - 1
            edge, fill, color = (LAST_LINE, "#fdeee8", LAST_TIER[2]) if last else (PLANE_LINE, "#e8f2fb", TIER[2])
            nodes = [pt(u, (j + .5) / 4, z) for j in range(4)]
            upper = [pt(u, (j + .5) / 4, z + TIER_GAP) for j in range(4)] if tiers == 3 else []
            top_color = (LAST_TIER if last else TIER)[3]
            for rail in range(nics):
                for node in nodes:
                    line(pt(.5, row(rail), TOP - 15), node, color, {1: .6, 2: .5}.get(planes, .38 if planes <= 4 else .24), f'data-up="{rail + 1}"')
            poly([pt(u, 0, PLANE_LOW), pt(u, 1, PLANE_LOW), pt(u, 1, plane_top), pt(u, 0, plane_top)], fill, edge, 1.8, .3)
            for node in nodes:
                for above in upper:
                    line(node, above, color, .75 if planes <= 4 else .55, f'data-top="{i + 1}"')
            for node in nodes:
                dot(node, color, f'data-t2="{i + 1}"')
            for node in upper:
                dot(node, top_color, f'data-t3="{i + 1}"')
            a, b = sorted([pt(u, 0, plane_top), pt(u, 1, plane_top)])
            upper_left = a[1] <= b[1]
            along(a, b, f"Plane {i + 1}", 15, edge, 4 if upper_left else -4, -7, "start" if upper_left else "end", a if upper_left else b)
        for rail in range(nics):  # again, so that the links do not cover the rail switches
            dot(pt(.5, row(rail), TOP - 15), COLORS[rail], "")
    elif tiers == 2 and shared:  # one level sheet over all the rails
        z = UP_TOP - 15
        for rail in range(nics):
            for u in spread:
                line(pt(.5, row(rail), TOP - 15), pt(u, .5, z), COLORS[rail], .75, f'data-up="{rail + 1}"')
        poly([pt(-.02, .3, z), pt(1.02, .3, z), pt(1.02, .7, z), pt(-.02, .7, z)], SHARED, SHARED, 1.8, .1)
        for u in spread:
            dot(pt(u, .5, z), SHARED, 'data-t2="1"')
        along(pt(-.02, .7, z), pt(1.02, .7, z), "Tier 2, shared by all rails", 13, SHARED, 4, -6)

    for a, b, s, size_ in ((pt(-.03, -.04), pt(1.03, -.04), "Rack", 16), (pt(1 - gutter, 0), pt(1 - gutter, .5), "Server", 14)):
        along(a, b, s, size_, PLANE_LINE, 0, size_ + 3, "middle", ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2))

    x, y = KEY_X, 120
    if tiers == 3:
        text(x, y, f"Tier 3: {n['t3']:,} switches", 16, INK, 700)
        text(x, y + 22, f"{planes} planes, {n['t3'] // planes:,} in each" if planes > 1 else "in 1 plane", 14)
        y += 56
    if tiers >= 2:
        text(x, y, f"Tier 2: {n['t2']:,} switches", 16, INK, 700)
        text(x, y + 22, f"{planes} planes, {n['t2'] // planes:,} in each" if planes > 1 else "in 1 plane" if planes else "shared by all rails" if shared else f"{n['t2'] // nics} for each rail", 14)
        y += 56
    text(x, y, f"Tier 1: {n['t1']:,} switches", 16, INK, 700)
    text(x, y + 22, "one per rail" if tiers == 1 else f"{n['groups']} for each rail", 14)
    y += 32
    step = 22 if nics <= 8 else 17
    for rail in range(nics):
        y += step
        add(f'<circle cx="{x + 8}" cy="{y - 5}" r="6" fill="{COLORS[rail]}"/>')
        text(x + 24, y, f"Rail {rail + 1}: NIC {rail + 1}", 14)
    y += 36
    text(x, y, "Links", 16, INK, 700)
    if tiers == 3:
        y += 22
        text(x, y, f"Tier 2 to Tier 3: {n['top_links']:,}", 14)
    if tiers >= 2:
        y += 22
        text(x, y, f"Tier 1 to Tier 2: {n['up_links']:,}", 14)
    y += 22
    text(x, y, f"NIC to Tier 1: {n['nic_links']:,}", 14)
    y += 36
    text(x, y, f"{-(-n['servers'] // servers):,} racks", 16, INK, 700)
    for s in (f"{n['servers']:,} servers", f"up to {servers} servers per rack", f"{gpus} GPUs, {nics} NICs per server"):
        y += 21
        text(x, y, s, 14)
    if tiers == 1:
        note = f"Drawing shows 1 rack. The same {nics} switches also connect the other racks, up to {ports} servers."
    else:
        drawn = n["t2"] // planes if planes else 0
        if tiers == 3:
            text(40, height - 38, f"Inside a plane, the Tier 2 to Tier 3 lines are simplified: each Tier 2 switch connects to {ports // 2} of the plane's Tier 3 switches.", 13, MUTED)
        note = ("Drawing shows 1 rack, and 4 Tier 2 and 4 Tier 3 switches in each plane. " if tiers == 3 else
                f"Drawing shows 1 rack and 4 {'' if drawn == 4 else f'of the {drawn} '}Tier 2 switches in {'the' if planes == 1 else 'each'} plane. " if planes else
                f"Drawing shows 1 rack and {len(spread)} of the {n['t2'] if shared else n['t2'] // nics} Tier 2 switches{'' if shared else ' of each rail'}. "
               )
        note += (f"Every {n['group']} servers share one Tier 1 switch per rail, and there are {n['groups']:,} such groups.")
    text(40, height - 18, note, 13, MUTED)
    add("</svg>")
    return "\n".join(out)


if __name__ == "__main__":
    for name, options in (("tier-1", {}), ("tier-2-shared", dict(tiers=2, servers=16)),
                          ("tier-2-separate", dict(tiers=2, shared=False, servers=16)),
                          *((f"tier-2-planes-{k}", dict(tiers=2, planes=k, servers=16)) for k in (1, 4, 8)),
                          *((f"tier-3-planes-{k}", dict(tiers=3, planes=k, servers=16)) for k in (1, 4, 8))):
        (HERE / f"rail-3d-{name}-front.svg").write_text(draw(**options), "utf-8")
        (HERE / f"rail-3d-{name}-side.svg").write_text(draw(turn=52, tilt=9, **options), "utf-8")
