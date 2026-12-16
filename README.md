# AI Fleet Fuel Checker

An n8n workflow that checks a small fleet's fuel-card transactions every
week, one by one, and flags the ones worth a second look.

## The problem

Nobody checks fuel-card transactions individually — there are too many,
and each one looks ordinary. A FreightWaves + Motive survey of fleet
operators found nearly 55% say they struggle to detect fuel-card fraud,
and 49% estimate 1%–5% of their fuel spend is fraudulent (survey
estimates, not promises). The gap is the same either way: the checking
never happens.

## How it works

- **Triggers:** Weekly Schedule (Mon 09:00) + Webhook `POST /fuel-check`
  (schedule runs use the demo batch until a real fuel-card export is
  connected).
- **Input:** `{week_ending, transactions: [{vehicle, tank_capacity_l,
  baseline_l_per_100km, date, prev_odometer_km, odometer_km, litres,
  price_per_litre, receipt_id}]}`. `odometer_km: null` = not recorded.
- **Deterministic Code decides every number** (never AI arithmetic):
  consumption = litres / odometer distance × 100.
- **Statuses:** `CONSUMPTION_SPIKE` (consumption >25% above the vehicle
  baseline, excess litres at stake), `IMPOSSIBLE_FILL` (litres > tank
  capacity, litres over capacity at stake), `DUPLICATE` (same receipt
  ID twice, second occurrence flagged, full litres at stake), `UNKNOWN`
  (missing/backwards odometer or missing data — never guessed, excluded
  from totals, staff review list), and `OK`.
- **AI (Groq) only writes the manager brief** for flagged transactions,
  in neutral language. A flag means "check the receipt" — fill levels,
  shared vehicles, container fills and odometer keying errors are common
  innocent causes. It never accuses a driver and never changes a number.
- **Output:** ranked HTML report + JSON with total litres/value at stake
  and the review list. No card is blocked, no driver is messaged and no
  money moves automatically — staff review first.

## Live tests — 5/5 PASS

Tested live on the production webhook 2026-12-15 (see `fuel-TESTS.md`
and `tests/`):

- Full batch (5 vehicles, 6 transactions): Van-1 500 km / 50 L = 10.0
  L/100km OK; Van-2 400 km / 60 L = 15.0 L/100km CONSUMPTION_SPIKE, 20 L
  excess; Truck-3 95 L into an 80 L tank IMPOSSIBLE_FILL, 15 L over;
  Van-4 receipt R-441 twice, second DUPLICATE 45 L / $72.00; Van-5
  odometer missing UNKNOWN, excluded. **Total at stake 80 L / $128.00**
  at the $1.60/L demo price.
- All-OK batch, spike + exact +25% boundary (12.5 L/100km left OK),
  duplicate + backwards-odometer UNKNOWN, and impossible-fill + OK
  cases all exact.

## Files

- `fuel.json` — importable n8n workflow (16 nodes incl. sticky note and
  Groq model)
- `build-fuel.py` — regenerates `fuel.json`
- `run-fuel-tests.sh` — re-runs the 5 live tests (75s spacing for the
  Groq free tier)
- `tests/` — 5 payloads + 5 live responses
- `post-text-fuel.txt` — the LinkedIn post for this build
- `fuel-wide-1080.jpg` — single wide editor screenshot (added at
  publish time)
