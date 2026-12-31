"""Draws the Tier 1 rail wiring: NIC n of every server goes to rail switch n. Writes rail-tier-1-wiring.svg."""
from pathlib import Path

PORTS, RAILS = 64, 8  # rails = NICs per server
SHOWN = [1, 2, PORTS - 1, PORTS]  # servers drawn
COLORS = ["#2f6fd0", "#d9622f", "#1f8f6b", "#b3398c", "#7a4fd0", "#b8860b", "#c03a4a", "#17849c"]
INK, MUTED, LINE = "#26323f", "#66717d", "#c5ccd6"
W, H, X0, FULL = 1800, 1120, 63, 1674
SW, SGAP, SY, SH = 190, 22, 150, 104
BW, BY, BH = 390, 640, 262
BX = [X0, X0 + BW + 28, X0 + 2 * BW + 86, X0 + 3 * BW + 114]

out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
       'font-family="Helvetica Neue, Helvetica, Arial, sans-serif">', f'<rect width="{W}" height="{H}" fill="#fff"/>']
add = out.append


def text(x, y, s, size=15, color=INK, weight=400, anchor="middle"):
    add(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{color}" font-weight="{weight}" text-anchor="{anchor}">{s}</text>')


def box(x, y, w, h, fill, stroke, r=6, width=1.5):
    add(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{r}" fill="{fill}" stroke="{stroke}" stroke-width="{width}"/>')


def port(rail, i):  # centre of the port that server SHOWN[i] uses
    return X0 + rail * (SW + SGAP) + (26, 62, 128, 164)[i], SY + SH - 12


def nic(i, rail):
    return BX[i] + 15 + 45 * rail + 22.5, BY + 62


text(X0, 48, f"Tier 1 rail wiring: {PORTS * RAILS} GPUs", 30, INK, 700, "start")
text(X0, 78, f"{PORTS} servers with {RAILS} GPUs and {RAILS} NICs each, {RAILS} rail switches with {PORTS} ports, 1 plane, no breakout", 17, MUTED, 400, "start")
text(X0, 128, "Tier 1: one switch per rail, with no links between them", 17, INK, 700, "start")

for i, server in enumerate(SHOWN):
    for r in range(RAILS):
        (x1, y1), (x2, y2) = nic(i, r), port(r, i)
        add(f'<line data-server="{server}" data-nic="{r + 1}" data-rail="{r + 1}" data-port="{server}" x1="{x1:.1f}" y1="{y1:.1f}" '
            f'x2="{x2:.1f}" y2="{y2 + 12:.1f}" stroke="{COLORS[r]}" stroke-width="2.2" stroke-opacity=".85"/>')

for r in range(RAILS):
    x = X0 + r * (SW + SGAP)
    box(x, SY, SW, SH, COLORS[r] + "18", COLORS[r], 8, 2)
    text(x + SW / 2, SY + 30, f"Rail {r + 1} switch", 18, COLORS[r], 700)
    text(x + SW / 2, SY + 52, f"{PORTS} ports, all to NIC {r + 1}", 13, MUTED)
    for i, server in enumerate(SHOWN):
        px, py = port(r, i)
        box(px - 15, py - 12, 30, 24, "#fff", COLORS[r], 4)
        text(px, py + 5, server, 13, INK, 600)
    text(x + SW / 2, port(r, 0)[1] + 4, "...", 17, MUTED, 700)

for i, server in enumerate(SHOWN):
    x = BX[i]
    box(x, BY + 62, BW, BH - 62, "#f8f9fc", "#6f4a8e", 8, 1.8)
    for r in range(RAILS):
        cx, y = nic(i, r)
        box(cx - 20, y, 40, 38, COLORS[r], COLORS[r], 4)
        text(cx, y + 16, "NIC", 12, "#fff", 600)
        text(cx, y + 32, r + 1, 14, "#fff", 700)
        add(f'<line x1="{cx}" y1="{y + 38}" x2="{cx}" y2="{y + 60}" stroke="{MUTED}" stroke-width="1.5"/>')
        box(cx - 20, y + 60, 40, 38, "#fff", MUTED, 4)
        text(cx, y + 76, "GPU", 12, INK, 600)
        text(cx, y + 92, r + 1, 14, INK, 700)
        add(f'<line x1="{cx}" y1="{y + 98}" x2="{cx}" y2="{y + 112}" stroke="{MUTED}" stroke-width="1.5"/>')
    box(x + 15, nic(i, 0)[1] + 112, BW - 30, 30, "#e6e9ef", LINE, 4)
    text(x + BW / 2, nic(i, 0)[1] + 132, "GPU interconnect inside the server (such as NVLink)", 13, INK)
    text(x + BW / 2, BY + BH - 16, f"Server {server}", 18, INK, 700)
text(BX[1] + BW + 29, BY + 150, "...", 34, MUTED, 700)

y = BY + BH + 46
half = X0 + 860
text(X0, y, "Wiring rule", 18, INK, 700, "start")
for k, s in enumerate((f"NIC n of every server connects to the rail n switch. Server s uses port s on all {RAILS} switches.",
                       "Example: server 2, NIC 5 connects to the rail 5 switch, port 2.",
                       "GPUs on the same rail reach each other through one switch.",
                       "Traffic between rails crosses inside the server, because the rail switches are not connected.")):
    text(X0, y + 30 + 26 * k, s, 15, INK, 400, "start")
text(half + 40, y, "Whole design", 18, INK, 700, "start")
rows = (("GPUs", f"{PORTS} servers x {RAILS}", PORTS * RAILS), ("Tier 1 switches", "one per rail", RAILS),
        ("NIC to Tier 1 links", f"{RAILS} switches x {PORTS} ports, all used", PORTS * RAILS), ("Switch-to-switch links", "single tier", 0))
for k, (a, b, c) in enumerate(rows):
    yy = y + 30 + 26 * k
    text(half + 40, yy, a, 15, INK, 600, "start")
    text(half + 240, yy, b, 15, MUTED, 400, "start")
    text(X0 + FULL, yy, c, 15, INK, 700, "end")
text(X0, H - 22, f"Drawn: servers 1, 2, {PORTS - 1} and {PORTS}. Servers 3 to {PORTS - 2} are wired the same way.", 14, MUTED, 400, "start")
add("</svg>")
Path(__file__).with_name("rail-tier-1-wiring.svg").write_text("\n".join(out), "utf-8")
