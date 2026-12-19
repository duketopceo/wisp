#!/bin/sh
set -x
cd ~/src/whisper.cpp

espeak-ng -w /tmp/wisp-test.wav "open terminal"

TRANSCRIPT=$(./build/bin/whisper-cli -m models/ggml-base.en.bin -nt -f /tmp/wisp-test.wav | tr -s ' \n' ' ')
echo "TRANSCRIPT=$TRANSCRIPT"

python3 - "$TRANSCRIPT" <<'EOF'
import json, sys, pathlib, urllib.request
key = [l.split("=",1)[1].strip() for l in (pathlib.Path.home()/".config/wisp/.env").read_text().splitlines() if l.startswith("OPENROUTER_API_KEY=")][0]
sys.path.insert(0, str(pathlib.Path.home()/".local/opt/wisp"))
import importlib.util
spec = importlib.util.spec_from_file_location("wispd", pathlib.Path.home()/".local/opt/wisp/wispd")
d = importlib.util.module_from_spec(spec); spec.loader.exec_module(d)
payload = {"model": "~typesafe/jev-latest", "state": sys.argv[1], "questions": d.JEV_QUESTIONS}
req = urllib.request.Request(d.JEV_ENDPOINT, data=json.dumps(payload).encode(),
    headers={"Authorization": "Bearer "+key, "Content-Type": "application/json"})
print(json.dumps(json.loads(urllib.request.urlopen(req, timeout=30).read()), indent=2))
EOF

export HYPRLAND_INSTANCE_SIGNATURE=$(ls $XDG_RUNTIME_DIR/hypr | head -1)
hyprctl eval 'hl.dsp.exec_cmd("ghostty")' && echo "LAUNCH OK"
