#!/bin/sh
set -eu

docker compose exec -T api python - <<'PY'
import json
from urllib.request import Request, urlopen

base = "http://frontend/api"

def get_json(path):
    with urlopen(base + path, timeout=15) as response:
        return json.load(response)

if get_json("/health")["status"] != "ok":
    raise SystemExit("GreenSpec API failed its liveness check")
if get_json("/ready")["status"] != "ready":
    raise SystemExit("GreenSpec has not loaded its data")

spec = get_json("/spec/example")
request = Request(
    base + "/evaluate",
    data=json.dumps(spec).encode(),
    headers={"Content-Type": "application/json"},
)
with urlopen(request, timeout=30) as response:
    report = json.load(response)

if report["status"] != "ok" or not report["budget"]["passed"] or not report["routing_yaml"].strip():
    raise SystemExit("The GreenSpec example spec did not produce a passing report")

with urlopen(base + "/metrics", timeout=15) as response:
    metrics = response.read().decode()
if "greenspec_specs_evaluated_total" not in metrics or "greenspec_co2_saved_kg" not in metrics:
    raise SystemExit("GreenSpec metrics are missing")
print("GreenSpec smoke test passed through nginx")
PY
