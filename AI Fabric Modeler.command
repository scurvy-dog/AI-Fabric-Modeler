#!/bin/bash
# Runs the AI Fabric Modeler in this window and opens it in the default browser.
# Close this window, press Ctrl+C, or use "Stop server" on the page to stop it.
cd "$(dirname "$0")" || exit 1
URL="http://127.0.0.1:8770/"
up() { curl -s --max-time 1 "${URL}api/ping" | grep -q ai-fabric-modeler; }
printf '\033]0;AI Fabric Modeler\007'
if up; then echo "Already running."; open "$URL"; exit 0; fi

PY=""
for p in $(which -a python3 2>/dev/null) /opt/homebrew/bin/python3 /usr/local/bin/python3 /usr/bin/python3; do
  [ -x "$p" ] && "$p" -c "import sys; sys.exit(sys.version_info < (3, 8))" >/dev/null 2>&1 && { PY="$p"; break; }
done
[ -z "$PY" ] && { echo "Python 3.8 or later was not found. Install it from python.org."; read -r -p "Press Return to close."; exit 1; }

echo "AI Fabric Modeler: leave this window open while you use it."
( for _ in $(seq 1 40); do sleep 0.25; up && { open "$URL"; break; }; done ) &
"$PY" webapp/server.py || read -r -p "The modeler stopped with an error. Press Return to close."
