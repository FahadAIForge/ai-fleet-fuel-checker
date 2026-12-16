#!/bin/bash
set -u
DIR="$(cd "$(dirname "$0")" && pwd)"
URL="${FUEL_URL:-http://localhost:5678/webhook/fuel-check}"
run_one() {
  local key="$1"; local payload="$DIR/tests/test-${key}.json"; local out="$DIR/tests/test-${key}-response.json"
  echo "=== TEST $key $(TZ=America/Los_Angeles date '+%H:%M:%S PST') ==="
  local code start end elapsed
  start=$(date +%s)
  code=$(curl -s -o "$out" -w "%{http_code}" --max-time 240 -X POST "$URL" -H "Content-Type: application/json" --data @"$payload")
  end=$(date +%s); elapsed=$((end - start))
  echo "HTTP $code in ${elapsed}s"
  if [ "$code" = "200" ]; then python3 - "$out" <<'PYEOF'
import json, sys
d = json.load(open(sys.argv[1]))
print("ranking:", d.get("ranking"), "counts:", d.get("counts"), "litres_at_stake:", d.get("total_litres_at_stake"), "value_at_stake:", d.get("total_value_at_stake"), "review:", d.get("review_list"))
for t in d.get("transactions", []):
    print(" ", t["txn_id"], t["vehicle"], t.get("receipt_id"), t.get("distance_km"), "km", t.get("litres"), "L", t.get("consumption_l_per_100km"), "L/100km", t.get("status"), t.get("litres_at_stake"), "L/$", t.get("value_at_stake"), "rank", t.get("rank"), "| brief:", (t.get("manager_brief") or "-")[:220])
PYEOF
  else echo "FAILED - see $out"; head -c 500 "$out"; echo; fi
}
if [ $# -gt 0 ]; then for k in "$@"; do run_one "$k"; done; else
run_one T2; sleep 75; run_one T1; sleep 75; run_one T3; sleep 75; run_one T4; sleep 75; run_one T5
fi
