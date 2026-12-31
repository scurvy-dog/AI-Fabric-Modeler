"""Recommended scale-out NICs for each XPU, as (NIC speed in Gbps, NICs per XPU). To add an XPU, add a line."""

XPUS = {
    "Nvidia H100": (400, 1),
    "Nvidia H200": (400, 1),
    "Nvidia B200": (400, 1),
    "Nvidia GB200": (400, 1),
    "Nvidia B300": (800, 1),
    "Nvidia GB300": (800, 1),
    "Nvidia R200": (800, 2),
    "AMD MI300X": (400, 1),
    "AMD MI325X": (400, 1),
    "AMD MI355X": (400, 1),
    "AMD MI455X": (800, 3),
    "Huawei Ascend 910B": (200, 1),
    "Huawei Ascend 910C": (200, 2),
    "Huawei Ascend 950DT": (400, 1),
}

# Old name -> new name, so that fabrics saved before a name changed still open with the right XPU.
RENAMED = {"Nvidia Rubin": "Nvidia R200"}
