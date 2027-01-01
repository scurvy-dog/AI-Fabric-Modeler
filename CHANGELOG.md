# Change notes

## 2027-01-01: Multi-Rail + Multi-Planar

**Added**
- Plane striping option 5, "Multi-Rail + Multi-Planar". It builds on Rail + Spine: every plane is a complete Rail + Spine fabric.
- Each NIC is split into one sub-interface per plane. So the number of planes is 1, 2, 4 or 8, up to what one NIC can do: 2 for 200G, 4 for 400G and 8 for faster NICs.
- You choose 1, 2 or 4 rails. A server's NICs are shared evenly over them.
- The NIC and Tier 1 subrating towards hosts are set automatically and greyed out in this option.
- A rail has the same Tier 1 switch (leaf) number in every plane: each sub-interface of a NIC on rail 1 goes to leaf L1 of its plane.
- In its diagram the rails cross the planes, with a Tier 1 switch at every crossing. All planes have the same color, and the leaves and NIC links have the colors of the rails.
- "Single Rail" and "Single Plane" buttons above its diagram show only Rail 1 or only Plane 1. They work from every viewing angle.

## 2027-01-01: Rail + Spine

**Changed**
- Plane striping option 4 is now called "Rail + Spine". It has one plane, so the planes slider is shaded out.
- In option 4, Tier 2 is called "Spine" and Tier 3 "Super Spine", in the diagram and the results.
- In option 4, NIC subrating and T1 subrating towards hosts are greyed out. When the NICs are slower than the switch ports, the app splits the Tier 1 ports to match.
- An option 4 fabric saved with more planes opens with one. Its GPU count stays the same.

## 2027-01-01: Target GPUs and clearer names

**Changed**
- A target above what the fabric can hold no longer gives an error. The page shows the full fabric and a note that it is below the target.
- A target below the maximum still trims the fabric to the fewest tiers and switches that hold it. A note under the GPU count now says how much was trimmed.
- A single plane is drawn in the middle of the rack instead of at the front.
- Plane striping option 4 is now called "Rails + Planes".

**Fixed**
- The "Total switches" and "Total links" rows are bold again.

## 2026-12-31: XPU list and UI refinements

**Added**
- XPU drop-down list with 14 accelerators from Nvidia, AMD and Huawei. Picking one fills in its recommended NIC speed and NICs per GPU, and you can still change both. The list is in `fabric_modeler/xpus.py`.
- 200G as a NIC speed.
- A running total of NICs per server, under the boxes that set it.

**Changed**
- "Servers and Racks" is now "Server / XPU / NIC". GPUs per server, NICs per GPU and servers per rack start at 1.
- Servers per rack is a drop-down list from 1 to 21.
- The subrating options are always visible, each under its own checkbox: "Enable NIC subrating", "Enable switch fabric link subrating" and "Enable T1 subrating towards hosts".
- Switch fabric link subrating now always lets the fabric grow. A fabric saved when it only added links shows different numbers, and the page says so when you open it.

**Fixed**
- Rail labels no longer overlap in designs with more than 8 rails.

## 2026-12-31: First release

- Sizing for 1, 2 and 3 tier CLOS fabrics, four plane striping options, network diagrams, saved fabrics and JSON export.
