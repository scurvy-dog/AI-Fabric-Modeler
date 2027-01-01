import re
from collections import Counter, defaultdict
import itertools
import unittest
import xml.dom.minidom

from fabric_modeler import FabricError, FabricParams, compute, render_svg
from fabric_modeler.engine import INTERFACES, PORT_SPEEDS, STRIPING, subrates
from fabric_modeler.xpus import XPUS


def wire(p, r):
    """Independently cable one plane switch by switch; return ports used per switch, by tier."""
    half = p.radix // 2
    c = r.switches_per_plane
    up, dn = {t: [0] * c[t] for t in c}, {t: [0] * c[t] for t in c}
    if r.tiers == 2:
        for leaf in range(c[1]):
            for i in range(half):
                up[1][leaf] += 1
                dn[2][i % c[2]] += 1
    if r.tiers == 3:
        pod = c[2] // r.pods_per_plane
        group = c[3] // pod
        for leaf in range(c[1]):
            for i in range(half):
                up[1][leaf] += 1
                dn[2][leaf // pod * pod + i % pod] += 1
        for s in range(c[2]):
            for i in range(half):
                up[2][s] += 1
                dn[3][s % pod * group + i % group] += 1
    return up, dn


def cable_rails(p, r):
    """Independently cable a whole rail design, port by port. Returns ports used per switch and each switch's neighbors.

    Switches are numbered (tier, index).
    """
    half, c = p.radix // 2, r.switches_by_tier
    up, dn, near = Counter(), Counter(), defaultdict(set)

    def join(low, high):
        up[low] += 1
        dn[high] += 1
        near[low].add(high)
        near[high].add(low)

    down = (p.switch_ports if r.tiers == 1 else p.switch_ports // 2) * p.nic_breakout
    for server in range(r.servers):
        for nic in range(r.nics_per_server):
            dn[1, server // down * r.nics_per_server + nic] += 1
    if r.tiers > 1:
        per_pod = c[2] // r.pods_per_plane
        leaves = per_pod if r.tiers == 3 else c[1]  # Tier 1 switches in a pod
        for leaf in range(c[1]):
            for i in range(half):
                join((1, leaf), (2, leaf // leaves * per_pod + i % per_pod))
    if r.tiers == 3:
        group = c[3] // per_pod
        for s, i in itertools.product(range(c[2]), range(half)):
            join((2, s), (3, s % per_pod * group + i % group))
    return up, dn, near


class Rails(unittest.TestCase):
    def make(self, **kw):
        p = FabricParams(striping="rail", **kw)
        return p, compute(p)

    def test_known_sizes(self):
        """64-port switches, 8 NICs per server unless given."""
        for kw, gpus, sw in ((dict(tiers=1), 512, {1: 8}), (dict(tiers=2), 2048, {1: 64, 2: 32}),
                             (dict(tiers=3), 65536, {1: 2048, 2: 2048, 3: 1024}), (dict(tiers=1, nics_per_gpu=2), 512, {1: 16}),
                             (dict(tiers=2, nics_per_gpu=2), 1024, {1: 64, 2: 32}), (dict(tiers=3, nics_per_gpu=2), 32768, {1: 2048, 2: 2048, 3: 1024}),
                             (dict(tiers=3, switch_ports=32), 8192, {1: 512, 2: 512, 3: 256})):
            r = self.make(**kw)[1]
            self.assertEqual((r.gpus, r.switches_by_tier, r.rails), (gpus, sw, r.nics_per_server))
            self.assertEqual(set(r.switch_links.values()) - {r.nic_links}, set())

    def test_one_plane(self):
        for planes, tiers in itertools.product((2, 4, 8), (1, 2, 3)):
            with self.assertRaisesRegex(FabricError, "only one plane"):
                self.make(planes=planes, tiers=tiers)

    def test_tier_names(self):
        """Tier 2 is the Spine and Tier 3 the Super Spine, in this option only."""
        for tiers, names in ((1, ["Tier 1"]), (2, ["Tier 1", "Spine"]), (3, ["Tier 1", "Spine", "Super Spine"])):
            r = self.make(tiers=tiers)[1]
            svg = render_svg(r)
            self.assertEqual(list(r.tier_names.values()), names)
            self.assertEqual([svg.count(f">{n}<") for n in ("Tier 1", "Spine", "Super Spine")], [1] + [2] * (tiers - 1) + [0] * (3 - tiers))
            self.assertNotRegex(svg, "Tier [23]|[Pp]lane")
            self.assertEqual(list(compute(FabricParams(tiers=tiers)).tier_names.values()), [f"Tier {t}" for t in range(1, tiers + 1)])

    def test_cabling(self):
        """Every design can be cabled, and every Tier 1 switch reaches every other one."""
        cases = [dict(tiers=t, switch_ports=s, gpus_per_server=g, target_gpus=x, nic_speed=800 // b, nic_breakout=b)
                 for t, b, s, g, x in itertools.product((1, 2, 3), (1, 2, 4), (16, 32), (4, 6, 8), (None, 50, 130, 400))]
        cases += [dict(tiers=3, nics_per_gpu=2, target_gpus=2049)]
        cases += [dict(tiers=2, port_speed=1600, nic_breakout=2, fabric_breakout=2, grow_fabric=g) for g in (False, True)]
        done = 0
        for kw in cases:
            try:
                p, r = self.make(**kw)
            except FabricError as e:
                self.assertRegex(str(e), "rails need", kw)
                continue
            done += 1
            up, dn, near = cable_rails(p, r)
            with self.subTest(**kw):
                half = p.radix // 2
                self.assertEqual({t: sum(1 for s in dn if s[0] == t) for t in r.switches_by_tier}, r.switches_by_tier)
                for (tier, _), used in dn.items():
                    cap = (p.switch_ports if r.tiers == 1 else p.switch_ports // 2) * p.nic_breakout if tier == 1 else \
                        p.radix if tier == r.tiers else half
                    self.assertLessEqual(used, cap)
                self.assertEqual(sum(n for s, n in dn.items() if s[0] == 1), r.nic_links)
                extra = p.switch_ports * p.fabric_breakout // p.radix
                for t in range(1, r.tiers):
                    self.assertEqual({n for s, n in up.items() if s[0] == t}, {half})
                    self.assertEqual(sum(n for s, n in up.items() if s[0] == t) * extra, r.switch_links[f"T{t}-T{t + 1}"])
                if r.tiers > 1:
                    reach = {(1, 0)}
                    for step in range(r.tiers - 1):
                        reach = {b for a in reach for b in near[a] if b[0] > a[0]}
                    for step in range(r.tiers - 1):
                        reach = {b for a in reach for b in near[a] if b[0] < a[0]}
                    self.assertEqual(len(reach), r.switches_by_tier[1])
        self.assertGreater(done, 120)

    def test_three_nics_per_gpu(self):
        """3 x 800G per GPU: 24 rails with 8 GPUs per server, 12 with 4."""
        for gpus, tiers, want in ((8, 1, (512, 24, 512, 1)), (8, 2, (512, 24, 256, 2)), (8, 3, (21760, 24, 256, 85)),
                                  (4, 1, (256, 12, 256, 1)), (4, 2, (640, 12, 128, 5)), (4, 3, (21760, 12, 128, 170))):
            p, r = self.make(gpus_per_server=gpus, nics_per_gpu=3, tiers=tiers)
            self.assertEqual((r.gpus, r.rails, r.rail_cluster_gpus, r.rail_groups), want)
            up, dn, _ = cable_rails(p, r)
            self.assertEqual({t: sum(1 for s in dn if s[0] == t) for t in r.switches_by_tier}, r.switches_by_tier)
            self.assertLessEqual(max(dn.values()), 64)
        for planes, tiers, gpus in ((3, 1, 64), (3, 2, 2048), (3, 3, 65536)):  # one NIC of every GPU in each plane
            r = compute(FabricParams(nics_per_gpu=3, planes=planes, tiers=tiers))
            self.assertEqual((r.gpus, r.nic_links, r.warnings), (gpus, 3 * gpus, []))

    def test_rail_clusters(self):
        """A cluster is the servers under one set of rail switches."""
        for kw, size, count in ((dict(tiers=1), 512, 1), (dict(tiers=2), 256, 8), (dict(tiers=3), 256, 256),
                                (dict(tiers=3, switch_ports=32), 128, 64), (dict(tiers=2, nics_per_gpu=2), 256, 4),
                                (dict(tiers=3, target_gpus=1000), 256, 4), (dict(tiers=1, target_gpus=100), 512, 1)):
            r = self.make(**kw)[1]
            self.assertEqual((r.rail_cluster_gpus, r.rail_groups), (size, count))
            svg = render_svg(r)
            self.assertIn(f">{size:,} GPUs<", svg)
            self.assertIn(f">{count:,} in the total fabric<", svg)
            self.assertEqual("Last cluster has 232 GPUs" in svg, r.gpus == 1000)
            self.assertEqual("This design uses 104 GPUs" in svg, r.gpus == 104)

    def test_target_scales_down(self):
        for target, tiers in ((8, 1), (512, 1), (513, 2), (2048, 2), (2049, 3), (65536, 3)):
            r = self.make(tiers=3, target_gpus=target)[1]
            self.assertEqual((r.tiers, r.gpus >= target, r.max_gpus), (tiers, True, 65536))

    def test_diagram(self):
        for tiers, nics, turn, tilt in itertools.product((1, 2, 3), (.5, 2), (-90, 0, 60, 180), (-20, 0, 79)):
            svg = render_svg(self.make(tiers=tiers, gpus_per_server=16 if nics < 1 else 12, nics_per_gpu=max(1, nics))[1], turn, tilt)
            xml.dom.minidom.parseString(svg)
            height = int(re.search(r'viewBox="0 0 \d+ (\d+)"', svg).group(1))
            for x, y in re.findall(r'c?x="([-\d.]+)" c?y="([-\d.]+)"', svg):
                self.assertTrue(-5 <= float(x) <= 1400 and -10 <= float(y) <= height)
            for d in re.findall(r'points="([^"]+)"', svg):
                for x, y in (q.split(",") for q in d.split()):
                    self.assertTrue(0 <= float(x) <= 1400 and 70 <= float(y) <= height - 40)


class MultiRail(unittest.TestCase):
    """Option 5: every plane is a complete Rail + Spine fabric, and every NIC has one sub-interface in each."""
    def make(self, planes, **kw):
        nic, port = kw.pop("nic_speed", 800), kw.pop("port_speed", 800)
        p = FabricParams(striping="multi", planes=planes, nic_speed=nic, port_speed=port, nic_subrate=planes,
                         nic_breakout=max(1, port * planes // nic), **kw)
        return p, compute(p)

    def test_known_sizes(self):
        """64 x 800G switches, 4 GPUs with one 800G NIC each, 4 rails."""
        for planes, tiers, gpus, sw, cluster, count in (
                (1, 2, 2048, {1: 64, 2: 32}, 128, 16), (4, 1, 1024, {1: 16}, 1024, 1), (4, 2, 8192, {1: 256, 2: 128}, 512, 16),
                (4, 3, 262144, {1: 8192, 2: 8192, 3: 4096}, 512, 512), (8, 2, 16384, {1: 512, 2: 256}, 1024, 16)):
            r = self.make(planes, tiers=tiers, gpus_per_server=4)[1]
            self.assertEqual((r.gpus, r.switches_by_tier, r.rail_cluster_gpus, r.rail_groups, r.rails), (gpus, sw, cluster, count, 4))
            self.assertEqual(r.nic_links, gpus * planes)

    def test_one_plane_is_rail_spine(self):
        """With one plane and a rail for every NIC, this is option 4."""
        for tiers, rails, target in itertools.product((1, 2, 3), (1, 2, 4), (None, 50, 3000)):
            kw = dict(tiers=tiers, gpus_per_server=rails, target_gpus=target)
            a, b = self.make(1, rails=rails, **kw)[1].to_dict(), compute(FabricParams(striping="rail", **kw)).to_dict()
            a.pop("params"), b.pop("params")
            self.assertEqual(a, b)

    def test_cabling(self):
        """Cable it port by port. Every plane on its own connects all servers, and no switch has too few ports."""
        for tiers, planes, rails, (gpus, per_gpu), target, nic in itertools.product(
                (1, 2, 3), (1, 2, 4, 8), (1, 2, 4), ((4, 1), (8, 1), (4, 3)), (None, 130), (400, 800)):
            if planes * 100 > nic:
                continue
            kw = dict(tiers=tiers, rails=rails, gpus_per_server=gpus, nics_per_gpu=per_gpu, switch_ports=16, target_gpus=target, nic_speed=nic)
            if (gpus * per_gpu // rails) > (16 if tiers == 1 else 8) * planes * 800 // nic:
                with self.assertRaisesRegex(FabricError, "Use more rails"):
                    self.make(planes, **kw)
                continue
            p, r = self.make(planes, **kw)
            group = r.rail_cluster_gpus // gpus
            for plane in range(planes):  # NIC number x is on rail x // (NICs per rail); sub-interface i(plane) goes to this plane
                ports = Counter((s // group, x // (r.nics_per_server // rails)) for s in range(r.servers) for x in range(r.nics_per_server))
                self.assertEqual(len(ports), r.switches_per_plane[1])
                self.assertLessEqual(max(ports.values()), (16 if r.tiers == 1 else 8) * p.nic_breakout)
                self.assertEqual(sum(ports.values()) * planes, r.nic_links)
            self.assertEqual({t: n * planes for t, n in r.switches_per_plane.items()}, r.switches_by_tier)
            if r.tiers == 1:
                continue
            up, dn = wire(p, r)  # one plane, above the rails
            for t in range(1, r.tiers):
                self.assertEqual(set(up[t]), {8})
            for t in range(2, r.tiers + 1):
                self.assertLessEqual(max(dn[t]), 16 if t == r.tiers else 8)
            # the uplinks carry everything the NICs can send
            self.assertGreaterEqual(r.switches_by_tier[1] * 8 * p.port_speed, r.nic_links * r.nic_link_speed)

    def test_plane_limit(self):
        """No more planes than one NIC has sub-interfaces."""
        for nic, most in ((200, 2), (400, 4), (800, 8), (1600, 8), (3200, 8)):
            for planes in range(1, 9):
                if planes in (1, 2, 4, 8) and planes <= most:
                    self.assertEqual(self.make(planes, nic_speed=nic, port_speed=max(nic, 400))[1].links_per_nic, planes)
                else:
                    with self.assertRaisesRegex(FabricError, "one sub-interface per plane"):
                        self.make(planes, nic_speed=nic, port_speed=max(nic, 400))

    def test_rails(self):
        for rails, gpus in ((3, 6), (8, 8), (0, 8), (4, 2), (4, 6), (2, 1)):
            with self.assertRaisesRegex(FabricError, "rails"):
                self.make(2, rails=rails, gpus_per_server=gpus)
        with self.assertRaisesRegex(FabricError, "must match the number of planes"):
            compute(FabricParams(striping="multi", planes=4, nic_subrate=2, nic_breakout=2))
        r = self.make(1, rails=2, nics_per_gpu=3)[1]  # 12 links per rail on 32 ports: 2 servers, 8 ports left
        self.assertEqual((r.rail_cluster_gpus, r.notes), (16, ["8 of the 32 NIC-facing ports on each Tier 1 switch stay unused, because a server needs 12 on every rail."]))

    def test_diagram(self):
        for tiers, planes, rails, gpus, racked, (turn, tilt) in itertools.product(
                (1, 2, 3), (1, 8), (1, 4), (4, 8), (1, 21), ((0, 0), (60, 9), (75.6, 79), (180, -20))):
            r = self.make(planes, tiers=tiers, rails=rails, gpus_per_server=gpus, servers_per_rack=racked)[1]
            svg = render_svg(r, turn, tilt)
            xml.dom.minidom.parseString(svg)
            height = int(re.search(r'viewBox="0 0 \d+ (\d+)"', svg).group(1))
            for x, y in re.findall(r'c?x="([-\d.]+)" c?y="([-\d.]+)"', svg):
                self.assertTrue(-5 <= float(x) <= 1400 and -10 <= float(y) <= height)
            self.assertEqual(svg.count(">Plane "), planes)
            self.assertEqual(len(re.findall(r">i\d: \d+G to Plane \d<", svg)), planes)

    def test_drawn_cabling(self):
        """Every NIC on rail r is drawn with one line to each plane, always to leaf r, and to no other switch."""
        colors = ("#2f6fd0", "#d9622f", "#1f8f6b", "#b3398c")
        for tiers, planes, rails, per_gpu in itertools.product((1, 2, 3), (1, 2, 4, 8), (1, 2, 4), (1, 2)):
            r = self.make(planes, tiers=tiers, rails=rails, gpus_per_server=4, nics_per_gpu=per_gpu, servers_per_rack=2)[1]
            svg = render_svg(r)
            circles = re.findall(r'<circle cx="([-\d.]+)" cy="([-\d.]+)" r="[\d.]+" fill="(#\w+)"( stroke)?', svg)
            lines = re.findall(r'<line x1="([-\d.]+)" y1="([-\d.]+)" x2="([-\d.]+)" y2="([-\d.]+)" stroke="(#\w+)"', svg)
            for rail, color in enumerate(colors[:rails]):
                leaves = {(x, y) for x, y, c, switch in circles if c == color and switch}
                nics = {(x, y) for x, y, c, switch in circles if c == color and not switch and float(x) < 1165}
                self.assertEqual((len(leaves), len(nics)), (planes, 2 * 4 * per_gpu // rails))
                drawn = [((x1, y1), (x2, y2)) for x1, y1, x2, y2, c in lines if c == color]
                self.assertEqual(sorted(drawn), sorted(itertools.product(nics, leaves)))
                self.assertEqual(svg.count(f">L{rail + 1}<"), planes)

    def test_single_rail_and_plane(self):
        """Single Rail draws only the links of Rail 1, to L1 in every plane. Single Plane draws only Plane 1, with every rail."""
        colors = ("#2f6fd0", "#d9622f", "#1f8f6b", "#b3398c")
        for tiers, planes, rails, turn in itertools.product((1, 2, 3), (1, 4, 8), (1, 2, 4), (0, 60)):
            r = self.make(planes, tiers=tiers, rails=rails, gpus_per_server=4, servers_per_rack=2)[1]
            for show, seen_rails, seen_planes in (("all", rails, planes), ("rail", 1, planes), ("plane", rails, 1)):
                svg = render_svg(r, turn, 9, show)
                lines = Counter(re.findall(r'<line [^>]*stroke="(#\w+)"', svg))
                self.assertEqual([lines[c] for c in colors], [2 * 4 // rails * seen_planes] * seen_rails + [0] * (4 - seen_rails))
                self.assertEqual([svg.count(f">Plane {i + 1}<") for i in range(8)], [1] * seen_planes + [0] * (8 - seen_planes))
                self.assertEqual([svg.count(f">L{i + 1}<") for i in range(4)], [seen_planes] * seen_rails + [0] * (4 - seen_rails))
        option4 = compute(FabricParams(striping="rail"))
        self.assertEqual(render_svg(option4, show="rail"), render_svg(option4))

    def test_plane_order(self):
        """Plane 1 is on the left from the front, and the nearest one (lowest on the drawing) from the side and from above."""
        r = self.make(4, gpus_per_server=4)[1]
        for turn, tilt, axis, ordered in ((0, 0, 0, 1), (60, 9, 1, -1), (75.6, 79, 1, -1)):
            at = re.findall(r'translate\(([-\d.]+) ([-\d.]+)\)[^>]*>Plane (\d)<', render_svg(r, turn, tilt))
            order = [int(a[2]) for a in sorted(at, key=lambda a: float(a[axis]) * ordered)]
            self.assertEqual(order, [1, 2, 3, 4], (turn, tilt))


class Engine(unittest.TestCase):
    def test_known_64_port_fabrics(self):
        for tiers, gpus, sw, links in ((1, 64, {1: 1}, 0), (2, 2048, {1: 64, 2: 32}, 2048),
                                       (3, 65536, {1: 2048, 2: 2048, 3: 1024}, 131072)):
            r = compute(FabricParams(tiers=tiers))
            self.assertEqual((r.gpus, r.switches_by_tier, r.total_switch_links), (gpus, sw, links))
            self.assertEqual(r.nic_links, gpus)

    def test_switch_to_switch_subrating_only_multiplies_links(self):
        for tiers, planes, target in itertools.product((2, 3), (1, 8), (None, 1500)):
            make = lambda bf: compute(FabricParams(tiers=tiers, planes=planes, target_gpus=target, fabric_breakout=bf))
            base = make(1)
            for bf in (2, 4, 8):
                r = make(bf)
                self.assertEqual((r.gpus, r.max_gpus, r.nic_links, r.switches_by_tier),
                                 (base.gpus, base.max_gpus, base.nic_links, base.switches_by_tier))
                self.assertEqual(r.switch_links, {k: v * bf for k, v in base.switch_links.items()})

    def test_grow_fabric(self):
        f = lambda **kw: compute(FabricParams(grow_fabric=True, **kw))
        # 8 planes of 64 x 800G switches, everything at 8 x 100G: each switch acts as 512 x 100G
        r = f(planes=8, striping="subrate", nic_subrate=8, nic_breakout=8, fabric_breakout=8)
        self.assertEqual((r.gpus, r.switches_by_tier), (131072, {1: 4096, 2: 2048}))
        self.assertEqual((r.nic_links, r.switch_links, r.leaf_oversubscription), (1048576, {"T1-T2": 1048576}, 1.0))
        r = f(fabric_breakout=2)
        self.assertEqual((r.gpus, r.switches_by_tier, r.switch_links), (4096, {1: 128, 2: 64}, {"T1-T2": 8192}))
        for tiers in (1, 2, 3):  # nothing to grow without subrating
            a, b = f(tiers=tiers), compute(FabricParams(tiers=tiers))
            self.assertEqual((a.gpus, a.switches_by_tier, a.switch_links), (b.gpus, b.switches_by_tier, b.switch_links))
        self.assertIs(FabricParams.from_dict({"grow_fabric": True}).grow_fabric, True)
        self.assertIs(FabricParams.from_dict({"grow_fabric": False}).grow_fabric, False)

    def test_single_plane_is_centered(self):
        """Seen from above, one plane stands over the middle of the rack floor."""
        for tiers in (1, 2, 3):
            svg = render_svg(compute(FabricParams(tiers=tiers)), 75.5934, 79)
            shapes = [[tuple(map(float, c.split(","))) for c in p.split()] for p in re.findall(r'points="([^"]+)"', svg)]
            middle = [(min(x for x, _ in s) + max(x for x, _ in s)) / 2 for s in shapes]
            self.assertAlmostEqual(middle[0], middle[-1], delta=2)  # the floor is drawn first, the plane last

    def test_diagram_rotates(self):
        r = compute(FabricParams(tiers=3, planes=8, nics_per_gpu=2))
        start = render_svg(r)
        width, height = map(float, re.search(r'viewBox="0 0 (\S+) (\S+)"', start).groups())
        for turn in range(-180, 181, 15):
            for tilt in (-90, -7, 0, 20, 45, 79, 500):
                svg = render_svg(r, turn, tilt)
                self.assertEqual(svg.count("<circle"), start.count("<circle"))
                for points in re.findall(r'points="([^"]+)"', svg):
                    for x, y in (map(float, c.split(",")) for c in points.split()):
                        self.assertTrue(20 <= x <= 1145 and 70 <= y <= height - 25, (turn, tilt, x, y))
        self.assertIn("Plane 4", render_svg(r, 60, 9))  # side by side, every plane is named
        self.assertRaises(ValueError, render_svg, r, float("nan"))

    def test_target_scales_down(self):
        f = lambda gpus, **kw: compute(FabricParams(tiers=3, target_gpus=gpus, **kw))
        for gpus, switches in (
                (64, {1: 1}),                          # one switch holds 64 NICs
                (65, {1: 3, 2: 2}),                    # 72 GPUs in whole servers, 32 per Tier 1 switch
                (1000, {1: 32, 2: 16}),
                (2048, {1: 64, 2: 32}),                # exactly a full 2-tier fabric
                (2049, {1: 65, 2: 66, 3: 64}),         # just over: needs the third tier
                (65536, {1: 2048, 2: 2048, 3: 1024})):  # the maximum is the full fabric
            r = f(gpus)
            self.assertEqual((r.switches_by_tier, r.tiers), (switches, len(switches)), gpus)
            self.assertEqual(r.max_gpus, 65536)
            self.assertGreaterEqual(r.gpus, gpus)
            self.assertEqual("tier" in r.target_note, r.tiers < 3)
        # never more tiers than selected, and never a bigger fabric for fewer GPUs
        self.assertNotIn("tier", compute(FabricParams(tiers=2, target_gpus=1000)).target_note)
        totals = [f(g, planes=8).total_switches for g in range(8, 524289, 4096)]
        self.assertEqual(totals, sorted(totals))

    def test_target_note(self):
        """Below the target: the full fabric and a note. Above it: trimmed, but never under the target."""
        cut = {"params", "target_met", "target_note", "notes"}
        for striping, tiers, planes, gpus in itertools.product(STRIPING, (1, 2, 3), (1, 2, 8), (6, 8)):
            if planes > (1 if striping == "rail" else gpus):
                continue
            p = dict(striping=striping, tiers=tiers, planes=planes, gpus_per_server=gpus, rails=2)
            if striping == "multi":
                p.update(nic_subrate=planes, nic_breakout=planes)
            full = compute(FabricParams(**p))
            self.assertEqual((full.target_met, full.target_note), (True, ""))
            for target in (1, full.max_gpus // 3, full.max_gpus - gpus, full.max_gpus, full.max_gpus + 1, 10**7):
                r = compute(FabricParams(target_gpus=target, **p))
                if target > full.max_gpus:
                    self.assertFalse(r.target_met)
                    self.assertIn(f"below the target profile of {target:,} GPUs", r.target_note)
                    self.assertEqual({k: v for k, v in r.to_dict().items() if k not in cut},
                                     {k: v for k, v in full.to_dict().items() if k not in cut})
                    render_svg(r)
                else:
                    self.assertTrue(r.target_met and target <= r.gpus < target + gpus)
                    self.assertLessEqual(r.total_switches, full.total_switches)
                    self.assertEqual("trimmed in size to meet the target profile" in r.target_note, r.gpus < full.gpus)

    def test_planes_multiply(self):
        r = compute(FabricParams(planes=8))
        self.assertEqual((r.gpus, r.total_switches, r.total_links), (16384, 768, 32768))

    def test_wiring_fits_every_switch(self):
        """Every link the engine counts fits on real ports, for full and partial fabrics."""
        for grow, tiers, ports, bn, bf, planes, frac in itertools.product(
                (False, True), (2, 3), (4, 8, 16), (1, 2), (1, 2), (1, 3, 8), (None, .01, .3, .51, .99)):
            p = FabricParams(grow_fabric=grow, tiers=tiers, switch_ports=ports, nic_speed=800 // bn, nic_breakout=bn, fabric_breakout=bf, planes=planes)
            try:
                full = compute(p)
            except FabricError:
                continue
            if frac:
                p.target_gpus = max(1, int(full.max_gpus * frac))
            r = compute(p)
            up, dn = wire(p, r)
            k = ports * bf if grow else ports
            tiers = r.tiers
            for t in range(1, tiers):
                self.assertTrue(all(u == k // 2 for u in up[t]))
            for t in range(2, tiers + 1):
                cap = k if t == tiers else k // 2
                self.assertLessEqual(max(dn[t]), cap)
                if not frac:
                    self.assertEqual(set(dn[t]), {cap})
            self.assertEqual(sum(map(sum, up.values())) * (1 if grow else bf) * planes, r.total_switch_links)
            self.assertGreaterEqual(r.switches_per_plane[1] * (ports // (1 if tiers == 1 else 2) * bn), r.servers * -(-r.nics_per_server // planes))
            if frac:
                self.assertGreaterEqual(r.gpus, p.target_gpus)

    def test_rejects_bad_input(self):
        for bad in (dict(nics_per_gpu=.5), dict(nic_speed=100), dict(servers_per_rack=25), dict(tiers=4),
                    dict(planes=9), dict(planes=9, nics_per_gpu=2), dict(striping="rail", planes=2), dict(striping="rail", nic_breakout=2), dict(striping="rail", gpus_per_server=72), dict(striping="x"),
                    dict(port_speed=400, nic_breakout=8), dict(port_speed=500), dict(port_speed=200, nic_speed=200), dict(switch_ports=63), dict(nic_breakout=3), dict(target_gpus=0)):
            with self.assertRaises(FabricError, msg=bad):
                compute(FabricParams(**bad))

    def test_interface_combinations(self):
        combos = {s: [f"{n}x{s // n}" for n in subrates(s)] for s in INTERFACES}
        self.assertEqual(combos, {
            200: ["1x200", "2x100"],
            400: ["1x400", "2x200", "4x100"], 800: ["1x800", "2x400", "4x200", "8x100"],
            1600: ["1x1600", "2x800", "4x400", "8x200"], 3200: ["1x3200", "2x1600", "4x800", "8x400"]})

    def test_every_xpu(self):
        """The recommended NICs of every XPU give a working fabric with every striping option."""
        self.assertEqual({x: speed * n for x, (speed, n) in XPUS.items() if speed * n > 800}, {"Nvidia R200": 1600, "AMD MI455X": 2400})
        for (name, (speed, n)), striping, tiers in itertools.product(XPUS.items(), STRIPING, (1, 2, 3)):
            r = compute(FabricParams(xpu=name, nic_speed=speed, nics_per_gpu=n, nic_breakout=800 // speed, tiers=tiers, striping=striping))
            self.assertEqual((r.nics, r.params["xpu"]), (r.gpus * n, name))
            self.assertLessEqual(r.nic_links * speed, r.switches_by_tier[1] * (64 if tiers == 1 else 32) * 800)
            if tiers == 2:
                xml.dom.minidom.parseString(render_svg(r))

    def test_fabrics_saved_earlier_still_open(self):
        old = {k: v for k, v in vars(FabricParams(servers_per_rack=24)).items() if k != "xpu"}
        self.assertEqual(compute(FabricParams.from_dict(old)).params, {**old, "xpu": ""})

    def test_nic_level_striping(self):
        """Every NIC keeps one full-speed link, whatever the number of planes."""
        for planes, gpus in ((1, 2048), (2, 4096), (4, 8192), (8, 16384)):
            r = compute(FabricParams(planes=planes, striping="nic"))
            self.assertEqual((r.gpus, r.nic_links, r.leaf_oversubscription, r.warnings), (gpus, r.nics, 1.0, []))
        # 1600G switch ports subrated to 2 x 800G still give each 800G NIC its full bandwidth
        r = compute(FabricParams(port_speed=1600, nic_breakout=2, fabric_breakout=2, planes=8))
        self.assertEqual((r.gpus, r.switches_by_tier, r.warnings), (32768, {1: 512, 2: 256}, []))

    def test_subrating_basic_example(self):
        """One GPU and NIC per server, 800G NIC as 2 x 400G, one link to each of 2 planes. Worked by hand:
        a Tier 1 switch has 32 x 800G ports down = 64 x 400G, so 64 switches take 4,096 links per plane."""
        r = compute(FabricParams(gpus_per_server=1, striping="subrate", nic_subrate=2, nic_breakout=2, planes=2))
        self.assertEqual((r.gpus, r.links_per_server, r.nic_link_speed), (4096, 2, 400))
        self.assertEqual((r.nic_links, r.switches_by_tier, r.switch_links), (8192, {1: 128, 2: 64}, {"T1-T2": 4096}))

    def test_subrating_conserves_bandwidth(self):
        """Rob's case: NICs at 4 x 200G over 8 planes. Subrating keeps the GPUs and the non-blocking uplinks."""
        for gpus, links in ((4, 16), (8, 32)):
            r = compute(FabricParams(gpus_per_server=gpus, striping="subrate", nic_subrate=4, nic_breakout=4, planes=8))
            self.assertEqual((r.links_per_server, r.gpus, r.nic_links), (links, 16384, 65536))
            self.assertEqual((r.leaf_oversubscription, r.warnings), (1.0, []))

    def test_subrating_every_combination(self):
        """Every subrated link lands on a port of its own speed, and no plane is over-filled."""
        tried = 0
        for nic, port, bi, bn, planes, gpus in itertools.product(
                INTERFACES, PORT_SPEEDS, (1, 2, 4, 8), (1, 2, 4, 8), (1, 2, 3, 8), (1, 4, 8)):
            p = FabricParams(gpus_per_server=gpus, nic_speed=nic, port_speed=port, striping="subrate",
                             nic_subrate=bi, nic_breakout=bn, planes=planes)
            fits = bi in subrates(nic) and bn in subrates(port) and nic // bi == port // bn and gpus * bi >= planes
            if not fits:
                with self.assertRaises(FabricError):
                    compute(p)
                continue
            r = compute(p)
            tried += 1
            busiest = -(-gpus * bi // planes)
            self.assertLessEqual(r.servers * busiest, 64 * 32 * bn)
            self.assertGreater((r.servers + 1) * busiest, 64 * 32 * bn)
            self.assertEqual(r.nic_links, r.servers * gpus * bi)
        self.assertGreater(tried, 50)

    def test_lane_striping_matches_subrating(self):
        for nic, port, sub, planes, tiers, target in itertools.product(
                (400, 800, 1600), (800, 1600), (1, 2, 4, 8), (1, 3, 8), (1, 2, 3), (None, 500)):
            def run(striping):
                try:
                    r = compute(FabricParams(nic_speed=nic, port_speed=port, nic_subrate=sub, planes=planes, tiers=tiers,
                                             nic_breakout=max(1, port * sub // nic), striping=striping, target_gpus=target))
                except FabricError as e:
                    return str(e).replace("Lane-Level Striping", "Subrating Interfaces")
                d = r.to_dict()
                d["params"].pop("striping")
                return d, render_svg(r)
            self.assertEqual(run("lane"), run("subrate"))

    def test_nic_striping_ignores_nic_subrate(self):
        self.assertEqual(compute(FabricParams(nic_subrate=4)).nic_links, 2048)

    def test_nic_striping_needs_matching_speed(self):
        """Exactly one NIC-facing option fits when the port is at least as fast as the NIC, otherwise none."""
        for port, nic in itertools.product(PORT_SPEEDS, INTERFACES):
            fits = []
            for n in subrates(port):
                try:
                    compute(FabricParams(port_speed=port, nic_speed=nic, nic_breakout=n))
                    fits.append(n)
                except FabricError:
                    pass
            self.assertEqual(fits, [port // nic] if port >= nic and port // nic in subrates(port) else [])

    def test_diagram_is_valid_xml(self):
        for tiers, planes, spr, npg in itertools.product((1, 2, 3), (1, 2, 8), (1, 24), (1, 4)):
            sub = FabricParams(tiers=tiers, planes=planes, servers_per_rack=spr, nics_per_gpu=npg,
                               striping="subrate", nic_subrate=8, nic_breakout=8)
            xml.dom.minidom.parseString(render_svg(compute(sub)))
            xml.dom.minidom.parseString(render_svg(compute(FabricParams(tiers=tiers, planes=planes, servers_per_rack=spr, nics_per_gpu=npg))))


if __name__ == "__main__":
    unittest.main()
