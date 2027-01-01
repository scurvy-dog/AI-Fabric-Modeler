"""AI fabric sizing engine. Standard library only.

Object model, bottom up:  GPU -> NIC -> server -> rack -> plane(s) of a 1, 2 or 3 tier CLOS.

Port rules
  * The top tier points 100% of its ports down. Every lower tier splits 50% down / 50% up.
  * Subrating divides one physical port into logical ports by combining its lanes (see INTERFACES).
  * Every NIC link uses exactly one Tier 1 (logical) port of the same speed. A NIC has one link, or with
    Subrating Interfaces or Lane-Level Striping, as many as it is divided into.
  * Planes are identical, independent fabrics. A server's NIC links are spread evenly over them.

With R physical ports and NIC-side subrating Bn, one full plane is:
  1 tier:  1 switch,                                     R x Bn NIC links
  2 tier:  T1 = R,       T2 = R/2,                       R x (R/2 x Bn) NIC links
  3 tier:  T1 = R^2/2,   T2 = R^2/2,   T3 = R^2/4,       R^2/2 x (R/2 x Bn) NIC links

Switch-to-switch subrating Bf multiplies the links between tiers by Bf and changes nothing else. Both ends of a
link are divided alike, so Bf times the links need the same number of physical ports, and of switches, above.

With grow_fabric on, those extra links go to different switches instead of doubling up between the same ones.
Each switch then reaches Bf times as many neighbors, so R becomes R x Bf in the switch counts above and in the
number of Tier 1 switches that carry NICs (R/2 x Bn per switch stays).

Rail + Spine
  * Rails = NICs per server. NIC n of every server connects to a rail n switch, with one full-speed link.
  * A group of servers shares one Tier 1 switch per rail, and fills the NIC-facing ports of all of them.
  * All rails share the tiers above: the Spine (Tier 2) and the Super Spine (Tier 3). There is only one plane.
  * So the size is that of one plane above, in whole groups of Tier 1 switches.

Multi-Rail + Multi-Planar
  * Every NIC is divided into one sub-interface per plane, and sub-interface i(p) goes to plane p.
  * Every plane is a complete Rail + Spine fabric of its own, so each rail has Tier 1 switches in every plane.
  * A rail has the same Tier 1 switch (leaf) number in every plane: i(p) of every NIC on rail r goes to leaf r of plane p.
  * There are 1, 2 or 4 rails. A server's NICs are shared evenly over them, and a server with more NICs than rails has
    several links to the same Tier 1 switch.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields, replace
from fractions import Fraction
from typing import Dict, List, Optional

# Interface speed (Gbps) -> (lanes, Gbps per lane)
INTERFACES = {200: (2, 100), 400: (4, 100), 800: (8, 100), 1600: (8, 200), 3200: (8, 400)}
PORT_SPEEDS = (400, 800, 1600, 3200)  # switch ports; 200G is a NIC speed only
MAX_PLANES = 8
# How a server's NICs are striped over the planes. Only the ones in IMPLEMENTED can be calculated.
STRIPING = {
    "nic": "NIC-Level Striping",
    "subrate": "Subrating Interfaces",
    "lane": "Lane-Level Striping",
    "rail": "Rail + Spine",
    "multi": "Multi-Rail + Multi-Planar",
}
IMPLEMENTED = ("nic", "subrate", "lane", "rail", "multi")
RAIL_DESIGNS = ("rail", "multi")
RAIL_COUNTS = (1, 2, 4)  # for "multi"; with "rail" it is the number of NICs per server
TIER_NAMES = {1: "Tier 1", 2: "Tier 2", 3: "Tier 3"}
RAIL_TIER_NAMES = {1: "Tier 1", 2: "Spine", 3: "Super Spine"}
DIVIDES_NIC = ("subrate", "lane", "multi")  # the same math: breakout cables or optical shuffle boxes split each NIC into links
MAX_SERVERS_PER_RACK = 24  # the page offers 1 to 21; fabrics saved before that can have up to 24
MAX_SWITCH_PORTS = 4096


def subrates(speed: int) -> List[int]:
    """Valid ways to divide an interface: 800G -> 1, 2, 4, 8 (1 x 800G ... 8 x 100G)."""
    lanes, _ = INTERFACES[speed]
    return [n for n in (1, 2, 4, 8) if n <= lanes]


class FabricError(ValueError):
    """The inputs describe a fabric that cannot be built."""


@dataclass
class FabricParams:
    xpu: str = ""  # the XPU picked on the page; a label only, since the NIC settings below are what counts
    gpus_per_server: int = 8
    nics_per_gpu: float = 1
    nic_speed: int = 800
    servers_per_rack: int = 4
    tiers: int = 2
    switch_ports: int = 64
    port_speed: int = 800
    nic_breakout: int = 1
    fabric_breakout: int = 1
    grow_fabric: bool = False  # let switch-to-switch subrating raise the maximum size
    planes: int = 1
    striping: str = "nic"
    rails: int = 4  # only used by "multi"
    nic_subrate: int = 1  # links each NIC is divided into; only used by the DIVIDES_NIC striping options
    target_gpus: Optional[int] = None  # None = size the fabric to its maximum

    @classmethod
    def from_dict(cls, d: Dict) -> "FabricParams":
        """Build from untyped values, such as a saved file or a web form. Blank or missing means the default."""
        out = {}
        for f in fields(cls):
            v = d.get(f.name)
            if v is None or v == "":
                continue
            if f.name in ("striping", "xpu"):
                out[f.name] = str(v)
                continue
            if f.name == "grow_fabric":
                out[f.name] = str(v).lower() in ("true", "1")
                continue
            label = f.name.replace("_", " ")
            try:
                num = Fraction(str(v))
            except (ValueError, ZeroDivisionError):
                raise FabricError(f"{label} must be a number.") from None
            if f.name == "nics_per_gpu":
                out[f.name] = float(num)
            elif num.denominator != 1:
                raise FabricError(f"{label} must be a whole number.")
            else:
                out[f.name] = int(num)
        return cls(**out)

    @property
    def nics_per_server(self) -> int:
        n = Fraction(str(self.nics_per_gpu)) * self.gpus_per_server
        if n.denominator != 1:
            raise FabricError(
                f"{self.nics_per_gpu} NICs per GPU x {self.gpus_per_server} GPUs is not a whole number of NICs per server."
            )
        return int(n)

    @property
    def rail_count(self) -> int:
        """0 unless this is a rail design."""
        return {"rail": self.nics_per_server, "multi": self.rails}.get(self.striping, 0)

    @property
    def radix(self) -> int:
        """Different switches that a whole switch can connect to."""
        return self.switch_ports * (self.fabric_breakout if self.grow_fabric else 1)

    @property
    def links_per_nic(self) -> int:
        return self.nic_subrate if self.striping in DIVIDES_NIC else 1

    @property
    def nic_link_speed(self) -> int:
        return self.nic_speed // self.links_per_nic

    @property
    def links_per_server(self) -> int:
        return self.nics_per_server * self.links_per_nic

    def validate(self) -> None:
        for name in ("gpus_per_server", "servers_per_rack", "switch_ports", "port_speed", "planes"):
            if getattr(self, name) < 1:
                raise FabricError(f"{name.replace('_', ' ')} must be at least 1.")
        if self.switch_ports > MAX_SWITCH_PORTS:
            raise FabricError(f"switch ports must be at most {MAX_SWITCH_PORTS}.")
        if self.nics_per_gpu < 1:
            raise FabricError("There must be at least one NIC per GPU.")
        for label, speed, valid in (("NIC", self.nic_speed, INTERFACES), ("Switch port", self.port_speed, PORT_SPEEDS)):
            if speed not in valid:
                raise FabricError(f"{label} speed must be one of {', '.join(f'{s}G' for s in valid)}.")
        if self.servers_per_rack > MAX_SERVERS_PER_RACK:
            raise FabricError(f"A rack holds 1 to {MAX_SERVERS_PER_RACK} servers.")
        if self.tiers not in (1, 2, 3):
            raise FabricError("The fabric must have 1, 2 or 3 tiers.")
        if self.striping == "multi":
            options = subrates(self.nic_speed)
            if self.planes not in options:
                raise FabricError(
                    f"With {STRIPING['multi']}, a {self.nic_speed}G NIC has one sub-interface per plane, so it can have "
                    f"{', '.join(map(str, options[:-1]))} or {options[-1]} planes."
                )
            if self.nic_subrate != self.planes:
                raise FabricError(f"With {STRIPING['multi']}, the NIC subrating must match the number of planes: {self.planes}.")
            if self.rails not in RAIL_COUNTS:
                raise FabricError(f"{STRIPING['multi']} can have 1, 2 or 4 rails.")
            if self.nics_per_server % self.rails:
                raise FabricError(
                    f"{self.nics_per_server} NIC{'s' * (self.nics_per_server > 1)} per server cannot be shared evenly over {self.rails} rails."
                )
        valid = subrates(self.port_speed)
        if self.nic_breakout not in valid or self.fabric_breakout not in valid:
            combos = ", ".join(f"{n} x {self.port_speed // n}G" for n in valid)
            raise FabricError(f"A {self.port_speed}G interface can only be subrated as {combos}.")
        if self.striping not in STRIPING:
            raise FabricError(f"Unknown striping option: {self.striping}.")
        if self.striping not in IMPLEMENTED:
            raise FabricError(f"{STRIPING[self.striping]} is not available yet.")
        if self.nic_subrate not in subrates(self.nic_speed):
            combos = ", ".join(f"{n} x {self.nic_speed // n}G" for n in subrates(self.nic_speed))
            raise FabricError(f"A {self.nic_speed}G NIC can only be subrated as {combos}.")
        link = self.nic_link_speed
        if self.port_speed != link * self.nic_breakout:
            what = f"{link}G NIC link" if self.links_per_nic > 1 else f"{link}G NIC"
            if self.port_speed < link:
                raise FabricError(f"With {STRIPING[self.striping]}, a {what} needs switch ports of at least {link}G.")
            if self.port_speed // link not in valid:
                raise FabricError(
                    f"A {self.port_speed}G switch port cannot be subrated to {link}G to match the {what}. "
                    f"Its slowest option is {self.port_speed // valid[-1]}G."
                )
            raise FabricError(
                f"With {STRIPING[self.striping]}, Tier 1 NIC facing switch ports must match the {what}: "
                f"{self.port_speed // link} x {link}G."
            )
        if self.planes > MAX_PLANES:
            raise FabricError(f"The number of planes must be 1 to {MAX_PLANES}.")
        if self.tiers > 1 and self.switch_ports % 2:
            raise FabricError("Switch ports must be an even number to split 50/50 in a multi-tier fabric.")
        if self.striping == "rail":
            if self.planes != 1:
                raise FabricError(f"{STRIPING['rail']} has only one plane.")
        elif self.planes > self.links_per_server:
            unit = "NICs" if self.striping == "nic" else "NIC links"
            raise FabricError(
                f"With {STRIPING[self.striping]}, {self.planes} planes need at least {self.planes} {unit} per server. "
                f"This design has {self.links_per_server}."
            )
        if self.target_gpus is not None and self.target_gpus < 1:
            raise FabricError("Target GPUs must be at least 1.")


@dataclass
class FabricResult:
    params: Dict
    # hosts
    nics_per_server: int
    gpus_per_rack: int
    nics_per_rack: int
    max_gpus: int  # what the full fabric could support
    gpus: int  # what this design is sized for
    servers: int
    racks: int
    nics: int
    # network
    tiers: int  # tiers in use; fewer than asked for when the target GPUs need fewer
    tier_names: Dict[int, str]
    switches_per_plane: Dict[int, int]
    switches_by_tier: Dict[int, int]
    total_switches: int
    nic_links: int
    links_per_server: int
    links_per_nic: int
    nic_link_speed: int
    switch_links: Dict[str, int]
    total_switch_links: int
    total_links: int
    pods_per_plane: int
    rails: int  # 0 unless this is a rail design
    rail_groups: int  # GPU rail clusters: groups of servers that share one Tier 1 switch per rail, in every plane
    rail_cluster_gpus: int  # most GPUs in one rail cluster
    leaf_oversubscription: float  # NIC-side bandwidth / uplink bandwidth on a full Tier 1 switch
    target_met: bool = True  # False when even the full fabric is below the target GPUs
    target_note: str = ""  # how this design relates to the target GPUs
    warnings: List[str] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict:
        return asdict(self)


def _nic_ports(p: FabricParams, tiers: int) -> int:
    """NIC-facing (logical) ports on one Tier 1 switch: all of them, or half when there is a tier above."""
    return (p.switch_ports if tiers == 1 else p.switch_ports // 2) * p.nic_breakout


def _max_t1(p: FabricParams, tiers: int) -> int:
    """Tier 1 switches in one full plane."""
    return {1: 1, 2: p.radix, 3: p.radix * (p.radix // 2)}[tiers]


def _rail_groups(p: FabricParams, tiers: int) -> int:
    """Groups of servers in a full rail design. Each group needs one Tier 1 switch per rail, in every plane."""
    return 1 if tiers == 1 else _max_t1(p, tiers) // p.rail_count


def _group_servers(p: FabricParams, tiers: int) -> int:
    """Most servers in one group of a rail design. Each has nics_per_server / rails links to every rail of a plane."""
    return _nic_ports(p, tiers) // (p.nics_per_server // p.rail_count)


def _max_servers(p: FabricParams, tiers: int) -> int:
    if p.striping in RAIL_DESIGNS:
        return _rail_groups(p, tiers) * _group_servers(p, tiers)
    # The busiest plane carries ceil(links / planes) NIC links of every server.
    return _max_t1(p, tiers) * _nic_ports(p, tiers) // -(-p.links_per_server // p.planes)


def _smallest_even_spread(uplinks: int, needed: int) -> int:
    """Fewest upper switches >= needed that share a lower switch's uplinks evenly."""
    return next(s for s in range(needed, uplinks + 1) if uplinks % s == 0)


def _upper_tiers(t1: int, tiers: int, k: int):
    """Fewest switches above t1 Tier 1 switches, as (counts by tier, pods).

    Every switch spreads its uplinks evenly over the switches above it, so counts step up in divisors of k/2.
    """
    half = k // 2
    if tiers == 1:
        return {}, 1
    if tiers == 2:
        return {2: _smallest_even_spread(half, -(-t1 // 2))}, 1
    # A pod is s Tier 1 and s Tier 2 switches. Tier 2 switch number j of every pod connects to Tier 3 group j.
    best = None
    for s in range(half, 0, -1):  # on a tie, larger pods win
        pods = -(-t1 // s)
        if half % s or pods > k:
            continue
        counts = {2: pods * s, 3: s * _smallest_even_spread(half, -(-pods // 2))}
        if best is None or sum(counts.values()) < sum(best[0].values()):
            best = counts, pods
    return best


def compute(p: FabricParams) -> FabricResult:
    p.validate()
    n = p.nics_per_server
    k = p.radix
    half = k // 2
    parallel = p.switch_ports * p.fabric_breakout // k  # links between the same two switches

    rails = p.rail_count
    max_servers = _max_servers(p, p.tiers)
    if rails and _rail_groups(p, p.tiers) == 0:
        raise FabricError(
            f"{rails} rails need {rails} Tier 1 switches, but {p.tiers} tiers of these switches connect only {_max_t1(p, p.tiers):,}. "
            + ("Use 3 tiers." if p.tiers == 2 and rails <= _max_t1(p, 3) else "Use fewer NICs per server.")
        )
    if rails and max_servers == 0:
        raise FabricError(
            f"A server has {n // rails} NIC links to each rail switch, which has only {_nic_ports(p, p.tiers)} NIC-facing ports. "
            "Use more rails, or switches with more ports."
        )
    if max_servers == 0:
        raise FabricError("This fabric is too small to connect even one server.")
    max_gpus = max_servers * p.gpus_per_server

    notes = []
    tiers, servers = p.tiers, max_servers
    needed = None if p.target_gpus is None else -(-p.target_gpus // p.gpus_per_server)
    target_met = needed is None or needed <= max_servers  # if not, show the full fabric
    fit = needed is not None and target_met
    if fit:
        servers = needed
        # Use only as many tiers as the target needs.
        tiers = next(t for t in range(1, p.tiers + 1) if servers <= _max_servers(p, t))
    down = _nic_ports(p, tiers)
    group_servers = _group_servers(p, tiers) if rails else 0
    groups = -(-servers // group_servers) if rails else 0
    if rails:
        t1 = groups * rails
    elif not fit:
        t1 = _max_t1(p, tiers)
    else:
        t1 = -(-servers * -(-p.links_per_server // p.planes) // down)
    upper, pods = _upper_tiers(t1, tiers, k)
    counts = {1: t1, **upper}
    links = {f"T{t}-T{t + 1}": counts[t] * half for t in range(1, tiers)}

    nics = servers * n
    nic_links = servers * p.links_per_server
    by_tier = {t: c * p.planes for t, c in counts.items()}
    links = {name: c * parallel * p.planes for name, c in links.items()}
    target_note = ""
    if not target_met:
        target_note = f"This fabric is below the target profile of {p.target_gpus:,} GPUs, by {p.target_gpus - max_gpus:,}."
    elif fit and servers < max_servers:
        full, total = compute(replace(p, target_gpus=None)).total_switches, sum(by_tier.values())
        saved = [f"{tiers} tier{'s' * (tiers > 1)} instead of {p.tiers}"] if tiers < p.tiers else []
        saved += [f"{total:,} switch{'es' * (total > 1)} instead of {full:,}"] if total < full else []
        target_note = (f"This fabric has been trimmed in size to meet the target profile of {p.target_gpus:,} GPUs"
                       + (": " + ", ".join(saved) if saved else "") + ".")
    oversub = 1.0
    if tiers > 1:
        oversub = float(down * p.nic_link_speed / (Fraction(p.switch_ports, 2) * p.port_speed))

    warnings = []
    if rails:
        spare = down - group_servers * (n // rails)
        if spare:
            notes.append(f"{spare} of the {down} NIC-facing ports on each Tier 1 switch stay unused, because a server needs {n // rails} on every rail.")
        if tiers == 1 and rails > 1:
            notes.append("With 1 tier the rails are not connected to each other. Traffic between rails has to cross inside a server.")
        lower = max(range(1, p.tiers + 1), key=lambda t: _max_servers(p, t))
        if lower < p.tiers and _max_servers(p, lower) > max_servers:
            warnings.append(
                f"With {rails} rail{'s' * (rails > 1)}, {lower} tier{'s' * (lower > 1)} would hold more GPUs than {p.tiers}: "
                f"{_max_servers(p, lower) * p.gpus_per_server:,}."
            )
    elif p.links_per_server % p.planes:
        unit = "NICs" if p.links_per_nic == 1 else "NIC links"
        warnings.append(f"{p.links_per_server} {unit} per server do not divide evenly over {p.planes} planes, so some planes are underused.")

    return FabricResult(
        params=asdict(p), nics_per_server=n,
        gpus_per_rack=p.gpus_per_server * p.servers_per_rack, nics_per_rack=n * p.servers_per_rack,
        max_gpus=max_gpus, gpus=servers * p.gpus_per_server, servers=servers,
        racks=-(-servers // p.servers_per_rack), nics=nics,
        tiers=tiers, tier_names={t: (RAIL_TIER_NAMES if rails else TIER_NAMES)[t] for t in counts},
        switches_per_plane=counts, switches_by_tier=by_tier, total_switches=sum(by_tier.values()),
        nic_links=nic_links, links_per_server=p.links_per_server,
        links_per_nic=p.links_per_nic, nic_link_speed=p.nic_link_speed, switch_links=links, total_switch_links=sum(links.values()),
        total_links=nic_links + sum(links.values()), pods_per_plane=pods, rails=rails, rail_groups=groups, rail_cluster_gpus=group_servers * p.gpus_per_server,
        leaf_oversubscription=oversub, target_met=target_met, target_note=target_note, warnings=warnings, notes=notes,
    )
