"""Command line: python3 -m fabric_modeler --tiers 2 --planes 8 --svg fabric.svg"""
import argparse
import sys
from dataclasses import fields

from . import FabricError, FabricParams, compute, render_svg

ap = argparse.ArgumentParser(prog="fabric_modeler", description="Size an AI fabric.")
for f in fields(FabricParams):
    if f.name == "xpu":  # a label for the page
        continue
    if f.name == "grow_fabric":
        ap.add_argument("--grow-fabric", action="store_true", help="let switch-to-switch subrating raise the maximum size")
        continue
    ap.add_argument("--" + f.name.replace("_", "-"), type={"nics_per_gpu": float, "striping": str}.get(f.name, int), default=f.default,
                    help=f"default {f.default}")
ap.add_argument("--svg", help="write the network diagram to this file")
args = vars(ap.parse_args())
svg = args.pop("svg")
try:
    r = compute(FabricParams(**args))
except FabricError as e:
    sys.exit(f"Error: {e}")

print(f"GPUs supported      {r.max_gpus:>12,}")
if r.params["target_gpus"]:
    print(f"GPUs in this design {r.gpus:>12,}")
print(f"Servers / racks     {r.servers:>12,} / {r.racks:,}")
print(f"NICs                {r.nics:>12,}")
for t, c in r.switches_by_tier.items():
    print(f"{r.tier_names[t] + ' switches':<20}{c:>12,}")
if r.rails:
    print(f"Rails / planes      {r.rails:>12,} / {r.params['planes']}")
    print(f"Rail cluster size   {r.rail_cluster_gpus:>12,}")
    print(f"Rail clusters       {r.rail_groups:>12,}")
print(f"Total switches      {r.total_switches:>12,}")
print(f"NIC-T1 links        {r.nic_links:>12,}")
for name, c in r.switch_links.items():
    print(f"{name} links         {c:>12,}")
print(f"Total links         {r.total_links:>12,}")
if r.target_note:
    print("Target:", r.target_note)
for note in r.notes:
    print("Note:", note)
for w in r.warnings:
    print("Warning:", w)
if svg:
    with open(svg, "w", encoding="utf-8") as fh:
        fh.write(render_svg(r))
    print("Diagram written to", svg)
