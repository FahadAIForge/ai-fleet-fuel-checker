# AI Fleet Fuel Checker — live tests

Workflow `FleetFuelCheck15`, active, 16 nodes (incl. sticky + Groq model),
Weekly Schedule (Mon 09:00) + webhook POST `/fuel-check` (tested on
localhost `http://localhost:5678/webhook/fuel-check`; public tunnel
`https://chuck-jumbo-compress.ngrok-free.dev/` GET HTTP 200 at build
time, but a public POST from the build session was blocked by that
session's egress policy — HTTP 403 `proactivity_read_only_preparation`,
not a workflow fault. The prep / 21:00 PST publish run must re-verify
one public webhook call before posting).
Built early 2026-12-15 morning per standing order; NOT published to
LinkedIn/GitHub — tonight's 21:00 PST run does that.
DB backup before import: `~/workspace/n8n-stack/database.sqlite.bak-2026-12-15-fuel`.
CLI import left activeVersionId NULL + no published-version/webhook rows
(known issue) — fixed (activeVersionId ca6dbdf1-b48e-404e-892d-ae414b08cd7d,
published-version + webhook rows inserted, pathLength 10, triggerCount 2),
verified after restart. Note: restarting n8n from the restricted build
session poisoned its proxy env (Groq POST 403, tunnel relay reset);
the watchdog repair restored STACK OK with proper env by 08:05 PST and
all tests below ran after that. One T4 attempt at 08:09:15 PST hit
HTTP 503 "Database is not ready!" during an n8n restart and was re-run
clean at 08:10:20 PST.

## Status: 5/5 PASS live (incl. AI manager briefs), screenshot PENDING

Screenshot not taken in this session (no live-browser access in the
build subagent) — the prep / 21:00 PST run must take the single wide
white/light editor shot, tight-cropped 2922x1080, saved as
`~/workspace/linkedin/staged/2026-12-15-fleet-fuel-checker/fuel-wide-1080.jpg`
(+ copy to `~/workspace/projects/ai-fleet-fuel-checker/`), and eye-check
it before publishing. Do not publish without it.
Editor: open the workflow on the tunnel URL, zoom-to-fit, browser
screenshot (PDF page-save crops — avoid).

## Results (2026-12-15, PST)

| Test | Time | HTTP | Result |
|---|---|---|---|
| T2 all OK (run first, no AI) | 08:05:18, 1s | 200 | PASS: Van-1 500 km / 50 L = 10.0 L/100km OK; Van-6 400 km / 40 L = 10.0 OK. Counts ok 2, at stake 0 L / $0. No AI branch. |
| T1 full batch A–E | 08:06:34, 7s | 200 | PASS exact vs preview: Van-1 10.0 OK; Van-2 400 km / 60 L = 15.0 L/100km, 50% above baseline, CONSUMPTION_SPIKE 20 L excess / $32.00; Truck-3 95 L into 80 L tank IMPOSSIBLE_FILL 15 L over / $24.00; Van-4 receipt R-441 first OK, second DUPLICATE 45 L / $72.00; Van-5 odometer missing UNKNOWN, unranked, review list. Counts 2/1/1/1/1. **Total at stake 80 L / $128.00.** Ranking T5>T2>T3>T1>T4>T6. AI manager briefs for the 3 flagged, neutral, numbers correct. |
| T3 spike + boundary | 08:07:58, 2s | 200 | PASS: Van-2 CONSUMPTION_SPIKE 20 L / $32.00; Van-7 400 km / 50 L = 12.5 L/100km, exactly +25% above baseline → OK (rule is strictly more than 25%). At stake 20 L / $32.00. AI brief correct. |
| T4 duplicate + backwards odometer | 08:10:20, 2s (re-run after 503) | 200 | PASS: R-441 second occurrence DUPLICATE 45 L / $72.00; first OK; Van-8 odometer 70000 → 69800 UNKNOWN, unranked, excluded, review list. At stake 45 L / $72.00. AI brief correct. |
| T5 impossible fill + OK | 08:11:38, 3s | 200 | PASS: Truck-3 IMPOSSIBLE_FILL 15 L over / $24.00; Van-1 OK. At stake 15 L / $24.00. AI brief correct. |

Groq calls spaced 75s+ between tests. Expected values recomputed
offline (Node validation of all Code nodes + parse-brief harness)
before import; all matched live. No corrections vs preview.
Rules: consumption = litres / odometer distance × 100; >25% above
baseline = CONSUMPTION_SPIKE (excess litres); litres > tank =
IMPOSSIBLE_FILL (litres over capacity); same receipt ID twice =
DUPLICATE (second occurrence, full litres); missing/backwards
odometer = UNKNOWN excluded from totals + review list. Precedence:
DUPLICATE > IMPOSSIBLE_FILL > UNKNOWN > CONSUMPTION_SPIKE > OK.
AI briefs checked: neutral language, innocent explanations first, no
accusation, no changed numbers.

Post text: `post-text-fuel.txt` in the staged folder and here
(hook "The truck took 95 litres. Its tank holds 80.", CTA DM "FUEL";
FreightWaves + Motive survey ~55% / 49% estimate 1%–5% framing only).
