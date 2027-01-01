# AI Fabric Modeler

Sizes a 1, 2 or 3 tier CLOS network for GPU servers and draws it. Needs only Python 3.8 or later.

**Start it:** open `AI Fabric Modeler.app`. Drag it to the Dock to keep the icon there. It must stay in this folder.
**Stop it:** press "Stop server" on the page or close the Terminal window. It also stops after 30 minutes without an open page.

| Path | What it is |
|---|---|
| `fabric_modeler/engine.py` | Sizing rules and formulas |
| `fabric_modeler/xpus.py` | The XPU list: recommended NIC speed and NICs per XPU |
| `fabric_modeler/diagram.py` | SVG network diagram |
| `fabric_modeler/diagram_rails.py` | The same for rail designs (options 4 and 5) |
| `webapp/` | Local web page and server (port 8770) |
| `fabrics/` | Fabrics you saved |
| `designs/` | Test drawings of rail designs, and the scripts that made them |
| `tests/` | Run with `python3 -m unittest tests.test_engine` |

Drag the diagram on the page to rotate it. "Download Diagram" and "Download SVG" save it as shown.

To delete a saved fabric, pick it in the list at the top of the page and press "Delete". This removes its file for good.

"Export JSON" saves a profile for troubleshooting: the settings, results, any error and the version of the app. To open one,
copy it into `fabrics/` and reload the page.

Command line: `python3 -m fabric_modeler --tiers 3 --planes 8 --svg fabric.svg` (`--help` lists every setting).
