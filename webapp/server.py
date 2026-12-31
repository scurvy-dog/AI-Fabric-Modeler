"""Local web server for the AI Fabric Modeler page. Standard library only.

Listens on this computer only, and stops by itself after 30 minutes without an open page.
"""
from __future__ import annotations

import hashlib
import json
import platform
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from fabric_modeler.engine import IMPLEMENTED, INTERFACES, RAIL_PLANES, subrates  # noqa: E402
from fabric_modeler.xpus import RENAMED, XPUS  # noqa: E402
from fabric_modeler import FabricError, FabricParams, compute, render_svg  # noqa: E402

PORT = 8770  # Scenario Tester uses 8765
IDLE_LIMIT = 1800  # seconds; browsers slow down timers in background tabs, so keep this long
SAVED = ROOT / "fabrics"
last_seen = time.monotonic()
# Identifies the code that is running, for exported profiles. It changes with every edit to the app.
BUILD = hashlib.sha256(b"".join(f.read_bytes() for f in sorted((ROOT / "fabric_modeler").glob("*.py"))
                                + [ROOT / "webapp" / "index.html", ROOT / "webapp" / "server.py"])).hexdigest()[:12]


def title_font():
    """The installed Cisco Sans file that suits headings best, or None."""
    found = []
    for folder in (Path.home() / "Library/Fonts", Path("/Library/Fonts")):
        try:
            found += [f for f in folder.rglob("*") if f.suffix.lower() in (".ttf", ".otf")
                      and re.match(r"cisco[ _-]?sans", f.name, re.I)
                      and not re.search(r"italic|oblique|condensed|thin|light|heavy", f.name, re.I)]
        except OSError:
            pass
    return min(found, key=lambda f: ("bold" not in f.name.lower(), len(f.name), f.name), default=None)


def saved_path(name: str) -> Path:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:80]
    if not slug:
        raise FabricError("Give the fabric a name with at least one letter or number.")
    return SAVED / f"{slug}.json"


def list_saved():
    out = []
    for f in sorted(SAVED.glob("*.json")):
        try:
            d = json.loads(f.read_text("utf-8"))
            params = dict(d["params"])
            if params.get("xpu") in RENAMED:
                params["xpu"] = RENAMED[params["xpu"]]
            out.append({"file": f.name, "name": str(d["name"]), "params": params})
        except (OSError, ValueError, KeyError, TypeError):
            print(f"Skipped unreadable file: {f.name}")
    return out


def save(body):
    name = str(body.get("name") or "").strip()
    path = saved_path(name)
    params = FabricParams.from_dict(body.get("params") or {})
    compute(params)  # never save a fabric that cannot be built
    if path.exists() and not body.get("overwrite"):
        return 409, {"exists": True, "name": name}
    SAVED.mkdir(exist_ok=True)
    path.write_text(json.dumps({"name": name, "params": vars(params)}, indent=2) + "\n", "utf-8")
    return 200, {"file": f"fabrics/{path.name}"}


def delete(body):
    # Only a file that is in the list right now, so that nothing outside the folder can be reached.
    f = next((f for f in SAVED.glob("*.json") if f.name == body.get("file")), None)
    if f is None:
        raise FabricError("That fabric is no longer saved.")
    f.unlink()
    return 200, {"ok": True}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def is_local(self):
        """Refuse other web pages that try to reach this server through the browser."""
        hosts = (f"127.0.0.1:{PORT}", f"localhost:{PORT}")
        origin = self.headers.get("Origin")
        if self.headers.get("Host") in hosts and (origin is None or origin in ["http://" + h for h in hosts]):
            return True
        self.reply(403, {"error": "Local requests only."})
        return False

    def do_GET(self):
        global last_seen
        if not self.is_local():
            return
        last_seen = time.monotonic()
        if self.path == "/":
            self.reply(200, (ROOT / "webapp" / "index.html").read_bytes(), "text/html; charset=utf-8")
        elif self.path == "/api/ping":
            self.reply(200, {"app": "ai-fabric-modeler"})
        elif self.path == "/title-font":
            font = title_font()
            if font:
                self.reply(200, font.read_bytes(), "font/" + font.suffix[1:].lower())
            else:
                self.reply(404, {"error": "Cisco Sans is not installed."})  # the page then uses Arial
        elif self.path == "/api/options":
            self.reply(200, {"subrates": {s: subrates(s) for s in INTERFACES}, "striping": IMPLEMENTED, "rail_planes": RAIL_PLANES,
                             "xpus": {name: {"nic_speed": speed, "nics_per_gpu": n} for name, (speed, n) in XPUS.items()},
                             "build": BUILD, "python": platform.python_version()})
        elif self.path == "/api/fabrics":
            self.reply(200, list_saved())
        else:
            self.reply(404, {"error": "Not found."})

    def do_POST(self):
        global last_seen
        if not self.is_local():
            return
        last_seen = time.monotonic()
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            if not isinstance(body, dict):
                raise ValueError("Expected a JSON object.")
            if self.path == "/api/compute":
                view = body.pop("view", None) or {}
                r = compute(FabricParams.from_dict(body))
                svg = render_svg(r, float(view.get("turn", 0)), float(view.get("tilt", 0)))
                self.reply(200, {"result": r.to_dict(), "svg": svg})
            elif self.path == "/api/save":
                self.reply(*save(body))
            elif self.path == "/api/delete":
                self.reply(*delete(body))
            elif self.path == "/api/shutdown":
                self.reply(200, {"ok": True})
                threading.Thread(target=self.server.shutdown, daemon=True).start()
            else:
                self.reply(404, {"error": "Not found."})
        except (FabricError, ValueError) as e:
            self.reply(400, {"error": str(e)})
        except OSError as e:
            self.reply(500, {"error": f"Could not change the file: {e}"})


def idle_watch(server):
    while time.monotonic() - last_seen < IDLE_LIMIT:
        time.sleep(15)
    print("No page open for a while, stopping.")
    server.shutdown()


if __name__ == "__main__":
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    threading.Thread(target=idle_watch, args=(server,), daemon=True).start()
    print(f"Running at http://127.0.0.1:{PORT}/")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    print("Stopped.")
