#!/usr/bin/env python3
"""Build the AI Fleet Fuel Checker n8n workflow JSON.

A small fleet (vans, trucks) pays for fuel on fuel cards and nobody
checks the transactions. Schedule Trigger (weekly, Mon 09:00) + Webhook
POST /fuel-check. Input: one week of fuel-card transactions per vehicle
(tank capacity, baseline consumption L/100km, date, odometer + previous
odometer, litres, price per litre, receipt ID). Deterministic Code
checks every transaction: consumption = litres / distance x 100;
>25% above baseline = CONSUMPTION_SPIKE (excess litres vs expected);
litres > tank capacity = IMPOSSIBLE_FILL (litres over capacity); same
receipt ID twice = DUPLICATE (second occurrence, full litres at stake);
missing/backwards odometer = UNKNOWN (excluded from totals, staff
review list, never guessed); otherwise OK. AI Agent + Groq writes the
manager brief ONLY for flagged transactions, in neutral non-accusatory
language, and never changes a number. No card blocked, no driver
messaged, no money moved. No Gmail/Sheets nodes. Demo fixtures verified
2026-12-14: total at stake 80 L = $128.00 at $1.60/L demo price.
"""
import json
import uuid

WORKFLOW_ID = "FleetFuelCheck15"
WORKFLOW_NAME = "AI Fleet Fuel Checker"
WEBHOOK_PATH = "fuel-check"
GROQ_CREDENTIAL_ID = "7JX1ltl0qs1xrSEY"
WEBHOOK_ID = "c7a1f3e2-5b4d-4a9c-8e6f-2d9b0a1c3e57"


def nid():
    return str(uuid.uuid4())


VALIDATE_JS = """const body = $json.body || $json;
// Schedule Trigger runs carry no batch: fall back to the demo batch so the
// weekly run is runnable as-is. In live use this is where the real
// fuel-card transaction export would be loaded instead.
const DEMO_TRANSACTIONS = [
  {vehicle: 'Van-1', tank_capacity_l: 70, baseline_l_per_100km: 10.0, date: '2026-12-08', prev_odometer_km: 10000, odometer_km: 10500, litres: 50, price_per_litre: 1.60, receipt_id: 'R-101'},
  {vehicle: 'Van-2', tank_capacity_l: 70, baseline_l_per_100km: 10.0, date: '2026-12-09', prev_odometer_km: 20000, odometer_km: 20400, litres: 60, price_per_litre: 1.60, receipt_id: 'R-205'},
  {vehicle: 'Truck-3', tank_capacity_l: 80, baseline_l_per_100km: 10.0, date: '2026-12-10', prev_odometer_km: 50000, odometer_km: 50950, litres: 95, price_per_litre: 1.60, receipt_id: 'R-310'},
  {vehicle: 'Van-4', tank_capacity_l: 70, baseline_l_per_100km: 10.0, date: '2026-12-11', prev_odometer_km: 30000, odometer_km: 30450, litres: 45, price_per_litre: 1.60, receipt_id: 'R-441'},
  {vehicle: 'Van-4', tank_capacity_l: 70, baseline_l_per_100km: 10.0, date: '2026-12-11', prev_odometer_km: 30450, odometer_km: 30900, litres: 45, price_per_litre: 1.60, receipt_id: 'R-441'},
  {vehicle: 'Van-5', tank_capacity_l: 70, baseline_l_per_100km: 10.0, date: '2026-12-12', prev_odometer_km: 15000, odometer_km: null, litres: 40, price_per_litre: 1.60, receipt_id: 'R-512'}
];
const week_ending = (body.week_ending || '2026-12-14').toString().trim();
const source = Array.isArray(body.transactions) ? 'webhook' : 'schedule-demo';
const transactions = Array.isArray(body.transactions) ? body.transactions : DEMO_TRANSACTIONS;
if (!transactions.length) throw new Error('Invalid batch: transactions must be a non-empty array');
transactions.forEach(function(t, i) {
  if (!t || !t.vehicle) throw new Error('Invalid batch: transaction #' + (i + 1) + ' needs a vehicle');
});
return [{json: {week_ending, source, transactions}}];
"""

NORMALISE_JS = """const d = $json;
function num(v) { return (typeof v === 'number' && isFinite(v)) ? v : null; }
const transactions = d.transactions.map(function(t, i) {
  return {
    txn_id: 'T' + (i + 1),
    vehicle: t.vehicle.toString().trim(),
    tank_capacity_l: num(t.tank_capacity_l),
    baseline_l_per_100km: num(t.baseline_l_per_100km),
    date: t.date ? t.date.toString().trim() : null,
    prev_odometer_km: num(t.prev_odometer_km),
    odometer_km: num(t.odometer_km),
    litres: num(t.litres),
    price_per_litre: num(t.price_per_litre) === null ? 1.60 : num(t.price_per_litre),
    receipt_id: t.receipt_id ? t.receipt_id.toString().trim() : null
  };
});
return [{json: Object.assign({}, d, {transactions})}];
"""

CHECK_JS = """const d = $json;
function r2(n) { return Math.round(n * 100) / 100; }
function r1(n) { return Math.round(n * 10) / 10; }
// Deterministic fuel checks - AI never touches these numbers.
// Precedence: DUPLICATE (same receipt ID seen earlier in the batch,
// second occurrence flagged, full litres at stake) > IMPOSSIBLE_FILL
// (litres > tank capacity, litres over capacity at stake) > UNKNOWN
// (missing/backwards odometer or missing litres/tank/baseline/receipt -
// refused to judge, excluded from totals, staff review list) >
// CONSUMPTION_SPIKE (consumption >25% above baseline, excess litres vs
// expected at stake) > OK. One item per transaction.
const seenReceipts = {};
return d.transactions.map(function(t) {
  const distance = (t.odometer_km !== null && t.prev_odometer_km !== null)
    ? t.odometer_km - t.prev_odometer_km : null;
  const consumption = (distance !== null && distance > 0 && t.litres !== null)
    ? r1(t.litres / distance * 100) : null;
  const base = Object.assign({}, t, {
    distance_km: distance, consumption_l_per_100km: consumption,
    litres_at_stake: 0, value_at_stake: 0, note: null, manager_brief: null
  });
  const isDuplicate = t.receipt_id !== null && seenReceipts[t.receipt_id] === true;
  if (t.receipt_id !== null) seenReceipts[t.receipt_id] = true;
  if (isDuplicate && t.litres !== null) {
    return {json: Object.assign({}, base, {
      status: 'DUPLICATE', litres_at_stake: r2(t.litres),
      value_at_stake: r2(t.litres * t.price_per_litre),
      note: 'Receipt ' + t.receipt_id + ' already appeared earlier in this batch - flagged for review, not assumed to be wrongdoing.'
    })};
  }
  if (t.litres !== null && t.tank_capacity_l !== null && t.litres > t.tank_capacity_l) {
    const over = r2(t.litres - t.tank_capacity_l);
    return {json: Object.assign({}, base, {
      status: 'IMPOSSIBLE_FILL', litres_at_stake: over,
      value_at_stake: r2(over * t.price_per_litre),
      note: t.litres + ' L billed into a ' + t.tank_capacity_l + ' L tank - ' + over + ' L over capacity. Check for a second vehicle, a container fill, or a keying error.'
    })};
  }
  const missing = [];
  if (t.receipt_id === null) missing.push('receipt_id');
  if (t.litres === null) missing.push('litres');
  if (t.tank_capacity_l === null) missing.push('tank_capacity_l');
  if (t.baseline_l_per_100km === null) missing.push('baseline_l_per_100km');
  if (t.odometer_km === null || t.prev_odometer_km === null) missing.push('odometer');
  else if (distance <= 0) missing.push('odometer went backwards or did not move');
  if (missing.length) {
    return {json: Object.assign({}, base, {
      status: 'UNKNOWN',
      note: 'Missing/unusable ' + missing.join(', ') + ' - refused to judge, excluded from totals. Staff review the receipt and odometer entry.'
    })};
  }
  const expectedLitres = t.baseline_l_per_100km * distance / 100;
  if (t.litres / distance * 100 > t.baseline_l_per_100km * 1.25) {
    const excess = r2(t.litres - expectedLitres);
    return {json: Object.assign({}, base, {
      status: 'CONSUMPTION_SPIKE', litres_at_stake: excess,
      value_at_stake: r2(excess * t.price_per_litre),
      note: consumption.toFixed(1) + ' L/100km vs baseline ' + t.baseline_l_per_100km.toFixed(1) + ' - ' + excess + ' L above the expected ' + r2(expectedLitres) + ' L for ' + distance + ' km. Check fill level, load, route and odometer entry.'
    })};
  }
  return {json: Object.assign({}, base, {status: 'OK'})};
});
"""

PARSE_BRIEF_JS = """// AI Agent output {output: '<json>'} per flagged transaction - recover
// the manager brief and re-attach it to the checked transaction (matched
// by txn_id, because a DUPLICATE shares its receipt_id with the original).
// Every number and the status always come from Check Fuel Transactions,
// never the AI.
const checked = $('Check Fuel Transactions').all().map(function(i) { return i.json; });
function textOf(raw) {
  if (typeof raw === 'string') return raw.trim();
  if (raw && typeof raw === 'object') return (raw.output || raw.text || raw.message || '').toString().trim();
  return '';
}
let raw = textOf($json.output);
raw = raw.replace(/```json/gi, '').replace(/```/g, '').trim();
let parsed = null;
try { parsed = JSON.parse(raw); } catch (e) {
  const m = raw.match(/\\{[\\s\\S]*\\}/);
  if (m) { try { parsed = JSON.parse(m[0]); } catch (e2) { parsed = null; } }
}
const id = parsed && parsed.txn_id ? parsed.txn_id.toString().trim() : null;
const base = checked.find(function(t) { return t.txn_id === id; });
if (!base) throw new Error('Manager brief parse failed: AI output did not name a checked transaction: ' + raw.slice(0, 200));
const brief = parsed.manager_brief ? parsed.manager_brief.toString().trim() : '';
const fallback = base.vehicle + ' (' + base.receipt_id + '): ' + base.status + ' - ' + base.litres_at_stake + ' L / $' + base.value_at_stake.toFixed(2) + ' at stake. ' + (base.note || 'Flagged for a routine review of the receipt and odometer entry.');
return {json: Object.assign({}, base, {manager_brief: brief || fallback})};
"""

RANK_JS = """const meta = $('Validate Batch').first().json;
function r2(n) { return Math.round(n * 100) / 100; }
// Merge Results appends flagged (with AI manager briefs), OK and UNKNOWN
// branches. Dedupe by txn_id, rank by litres at stake descending,
// UNKNOWN last and unranked, excluded from totals.
const seen = {};
const transactions = [];
$input.all().forEach(function(i) {
  const t = i.json;
  if (t && t.txn_id && !seen[t.txn_id]) { seen[t.txn_id] = true; transactions.push(t); }
});
if (!transactions.length) throw new Error('Rank failed: no transactions reached the report');
transactions.sort(function(a, b) {
  if (a.status === 'UNKNOWN' && b.status === 'UNKNOWN') return a.txn_id.localeCompare(b.txn_id);
  if (a.status === 'UNKNOWN') return 1;
  if (b.status === 'UNKNOWN') return -1;
  return (b.litres_at_stake || 0) - (a.litres_at_stake || 0);
});
let rank = 0;
transactions.forEach(function(t) { t.rank = t.status === 'UNKNOWN' ? null : ++rank; });
const litres = r2(transactions.reduce(function(s, t) { return s + (t.litres_at_stake || 0); }, 0));
const value = r2(transactions.reduce(function(s, t) { return s + (t.value_at_stake || 0); }, 0));
return [{json: {
  week_ending: meta.week_ending,
  source: meta.source,
  transactions: transactions,
  ranking: transactions.map(function(t) { return t.txn_id; }),
  counts: {
    ok: transactions.filter(function(t) { return t.status === 'OK'; }).length,
    consumption_spike: transactions.filter(function(t) { return t.status === 'CONSUMPTION_SPIKE'; }).length,
    impossible_fill: transactions.filter(function(t) { return t.status === 'IMPOSSIBLE_FILL'; }).length,
    duplicate: transactions.filter(function(t) { return t.status === 'DUPLICATE'; }).length,
    unknown: transactions.filter(function(t) { return t.status === 'UNKNOWN'; }).length
  },
  total_litres_at_stake: litres,
  total_value_at_stake: value,
  review_list: transactions.filter(function(t) { return t.status === 'UNKNOWN'; })
    .map(function(t) { return t.txn_id + ' ' + t.vehicle + ' (' + (t.receipt_id || 'no receipt') + ')'; })
}}];
"""

BUILD_REPORT_JS = """const d = $json;
function fmt(v, suffix) { return v === null || v === undefined ? '-' : v + (suffix || ''); }
const rows = d.transactions.map(function(t) {
  const brief = t.manager_brief ? '<br><em>' + t.manager_brief + '</em>' : (t.note ? '<br><em>' + t.note + '</em>' : '');
  return '<tr><td>' + (t.rank === null ? '-' : t.rank) + '</td><td>' + t.vehicle + ' (' + fmt(t.receipt_id) + ')</td><td>' + fmt(t.distance_km, ' km') + '</td><td>' + fmt(t.litres, ' L') + '</td><td>' + (t.consumption_l_per_100km === null ? '-' : t.consumption_l_per_100km.toFixed(1)) + '</td><td>' + (t.baseline_l_per_100km === null ? '-' : t.baseline_l_per_100km.toFixed(1)) + '</td><td>' + t.status + '</td><td>' + t.litres_at_stake + ' L / $' + t.value_at_stake.toFixed(2) + brief + '</td></tr>';
}).join('');
const html = '<!DOCTYPE html><html><head><meta charset="utf-8"><title>Fleet Fuel Check - week ending ' + d.week_ending + '</title></head><body>'
  + '<h1>Fleet Fuel Check</h1>'
  + '<p>Week ending ' + d.week_ending + ' | OK: ' + d.counts.ok + ' | CONSUMPTION_SPIKE: ' + d.counts.consumption_spike + ' | IMPOSSIBLE_FILL: ' + d.counts.impossible_fill + ' | DUPLICATE: ' + d.counts.duplicate + ' | UNKNOWN: ' + d.counts.unknown + '</p>'
  + '<p><strong>At stake this week: ' + d.total_litres_at_stake + ' L / $' + d.total_value_at_stake.toFixed(2) + '</strong> (spike excess + litres over tank capacity + duplicate fills). UNKNOWN transactions are excluded from the total and listed for staff review: ' + (d.review_list.length ? d.review_list.join(', ') : 'none') + '.</p>'
  + '<table border="1" cellpadding="6"><tr><th>Rank</th><th>Vehicle (receipt)</th><th>Distance</th><th>Litres</th><th>L/100km</th><th>Baseline</th><th>Status</th><th>At stake / manager brief</th></tr>' + rows + '</table>'
  + '<p><small>Deterministic maths decides: consumption = litres / odometer distance x 100; more than 25% above the vehicle baseline = CONSUMPTION_SPIKE; more litres than the tank holds = IMPOSSIBLE_FILL; the same receipt ID twice = DUPLICATE (second occurrence); missing or backwards odometer = UNKNOWN, never guessed, excluded from totals. A flag means "check the receipt", never an accusation - fill levels, shared vehicles, container fills and odometer keying errors are common innocent causes. AI only writes the manager brief for flagged transactions; it never changes a number. No card is blocked, no driver is messaged and no money moves automatically - staff review first.</small></p>'
  + '</body></html>';
return [{json: Object.assign({}, d, {report_html: html})}];
"""

LOG_JS = """const d = $json;
return [{json: {
  logged: true,
  week_ending: d.week_ending,
  source: d.source,
  counts: d.counts,
  total_litres_at_stake: d.total_litres_at_stake,
  total_value_at_stake: d.total_value_at_stake,
  review_list: d.review_list,
  summary: 'Fuel check week ending ' + d.week_ending + ': ' + d.counts.ok + ' OK, ' + d.counts.consumption_spike + ' CONSUMPTION_SPIKE, ' + d.counts.impossible_fill + ' IMPOSSIBLE_FILL, ' + d.counts.duplicate + ' DUPLICATE, ' + d.counts.unknown + ' UNKNOWN. At stake ' + d.total_litres_at_stake + ' L / $' + d.total_value_at_stake.toFixed(2) + '.'
}}];
"""

BRIEF_PROMPT = (
    "={{ '<context>You write a short manager brief about one flagged fleet fuel-card transaction. The status and every number were decided by deterministic code - you did NOT decide them and must never change or restate them differently. A flag means check the receipt, never an accusation: fill levels, shared vehicles, container fills and odometer keying errors are common innocent causes.</context>'"
    " + '<task>Return ONLY one JSON object, no markdown, no fences, no commentary, with flat keys: txn_id, manager_brief.</task>'"
    " + '<input>Transaction: ' + $json.txn_id + ' | Vehicle: ' + $json.vehicle + ' | Receipt: ' + $json.receipt_id + ' | Date: ' + $json.date + ' | Status: ' + $json.status + ' | Distance: ' + $json.distance_km + ' km | Litres: ' + $json.litres + ' | Tank capacity: ' + $json.tank_capacity_l + ' L | Consumption: ' + $json.consumption_l_per_100km + ' L/100km | Baseline: ' + $json.baseline_l_per_100km + ' L/100km | Litres at stake: ' + $json.litres_at_stake + ' | Value at stake: $' + $json.value_at_stake + '</input>'"
    " + '<rules>txn_id must be exactly the transaction id given. manager_brief: under 60 words, neutral and factual, written for the fleet manager. Say what was flagged, the litres and value at stake, one or two innocent explanations worth checking first, and the next check to run. Never accuse or imply a driver stole fuel. Never use the words theft, fraud, stealing or dishonest about a person. Never invent a number, a date, or a policy.</rules>' }}"
)

STICKY = """## AI Fleet Fuel Checker (demo - 5 vehicles, 6 transactions)
The truck took 95 litres. Its tank holds 80. Weekly (Schedule Trigger Mon 09:00) or on a manual batch (Webhook POST /fuel-check: {week_ending, transactions:[{vehicle, tank_capacity_l, baseline_l_per_100km, date, prev_odometer_km, odometer_km, litres, price_per_litre, receipt_id}]}), deterministic Code checks every fuel-card transaction: consumption = litres / odometer distance x 100; >25% above baseline = CONSUMPTION_SPIKE (excess litres); litres > tank = IMPOSSIBLE_FILL (litres over capacity); same receipt ID twice = DUPLICATE (second one, full litres); missing/backwards odometer = UNKNOWN (excluded from totals, staff review list, never guessed); otherwise OK. AI (Groq) writes the manager brief ONLY for flagged transactions, in neutral language - a flag means check the receipt, never an accusation - and never changes a number. Ranked report + litres/value at stake. No card blocked, no driver messaged, no money moved. Schedule runs use the demo batch until a real fuel-card export is connected."""


def switch_rule(status):
    return {
        "conditions": {
            "options": {"caseSensitive": True, "leftValue": "",
                        "typeValidation": "loose", "version": 2},
            "conditions": [{
                "id": str(uuid.uuid4()),
                "leftValue": "={{ $json.status }}",
                "rightValue": status,
                "operator": {"type": "string", "operation": "equals"},
            }],
            "combinator": "and",
        },
        "renameOutput": True,
        "outputKey": status,
    }


def node(name, ntype, version, x, y, params, extra=None):
    n = {"id": nid(), "name": name, "type": ntype, "typeVersion": version,
         "position": [x, y], "parameters": params}
    if extra:
        n.update(extra)
    return n


def build():
    nodes = [
        node("README Note", "n8n-nodes-base.stickyNote", 1, 0, 0,
             {"color": 4, "content": STICKY, "height": 400, "width": 680}),
        node("Weekly Schedule (Mon 09:00)", "n8n-nodes-base.scheduleTrigger", 1.2, 0, 460,
             {"rule": {"interval": [{"field": "cronExpression",
                                     "expression": "0 9 * * 1"}]}},
             {"notes": "Weekly fleet fuel check, Monday 09:00. Runs the demo batch until a real fuel-card transaction export is connected."}),
        node("Fuel Check Webhook", "n8n-nodes-base.webhook", 2, 0, 680,
             {"httpMethod": "POST", "options": {}, "path": WEBHOOK_PATH,
              "responseMode": "responseNode"},
             {"notes": "POST a transactions batch here (JSON): {week_ending: '2026-12-14', transactions: [{vehicle: 'Truck-3', tank_capacity_l: 80, baseline_l_per_100km: 10.0, date: '2026-12-10', prev_odometer_km: 50000, odometer_km: 50950, litres: 95, price_per_litre: 1.60, receipt_id: 'R-310'}, ...]}. odometer_km null = not recorded (UNKNOWN, never guessed, excluded from totals).",
              "webhookId": WEBHOOK_ID}),
        node("Validate Batch", "n8n-nodes-base.code", 2, 280, 560,
             {"jsCode": VALIDATE_JS}),
        node("Normalise Transactions", "n8n-nodes-base.code", 2, 520, 560,
             {"jsCode": NORMALISE_JS}),
        node("Check Fuel Transactions", "n8n-nodes-base.code", 2, 760, 560,
             {"jsCode": CHECK_JS}),
        node("Route by Status", "n8n-nodes-base.switch", 3.2, 1000, 560,
             {"mode": "rules",
              "rules": {"values": [switch_rule("CONSUMPTION_SPIKE"), switch_rule("IMPOSSIBLE_FILL"),
                                   switch_rule("DUPLICATE"), switch_rule("OK"),
                                   switch_rule("UNKNOWN")]},
              "options": {"fallbackOutput": "extra",
                          "renameFallbackOutput": True,
                          "fallbackOutputKey": "UNKNOWN"}}),
        node("Flagged Transactions", "n8n-nodes-base.merge", 3, 1240, 300,
             {"mode": "append", "numberInputs": 3, "options": {}}),
        node("AI Manager Brief", "@n8n/n8n-nodes-langchain.agent", 3.1, 1480, 300,
             {"promptType": "define", "text": BRIEF_PROMPT,
              "options": {"systemMessage": "You write one short, neutral manager brief per flagged fuel transaction. A flag means check the receipt, never an accusation. Return ONLY the JSON object - no markdown, no fences, no extra commentary."}}),
        node("Parse Manager Brief", "n8n-nodes-base.code", 2, 1720, 300,
             {"jsCode": PARSE_BRIEF_JS, "mode": "runOnceForEachItem"}),
        node("Merge Results", "n8n-nodes-base.merge", 3, 1960, 560,
             {"mode": "append", "numberInputs": 3, "options": {}}),
        node("Rank & Total At Stake", "n8n-nodes-base.code", 2, 2200, 560,
             {"jsCode": RANK_JS}),
        node("Build Fuel Report", "n8n-nodes-base.code", 2, 2440, 560,
             {"jsCode": BUILD_REPORT_JS}),
        node("Respond — Fuel Report", "n8n-nodes-base.respondToWebhook", 1.1, 2680, 560,
             {"respondWith": "text",
              "responseBody": "={{ JSON.stringify($json) }}",
              "options": {"responseHeaders": {"entries": [
                  {"name": "Content-Type", "value": "application/json; charset=utf-8"}]}}}),
        node("Log Run Summary", "n8n-nodes-base.code", 2, 2920, 560,
             {"jsCode": LOG_JS}),
        node("Groq Chat Model", "@n8n/n8n-nodes-langchain.lmChatGroq", 1, 1480, 60,
             {"model": "openai/gpt-oss-120b",
              "options": {"temperature": 0.3, "maxTokensToSample": 8000}},
             {"credentials": {"groqApi": {"id": GROQ_CREDENTIAL_ID, "name": "Groq account"}}}),
    ]

    connections = {}
    for src, dst, inp in [
        ("Weekly Schedule (Mon 09:00)", "Validate Batch", 0),
        ("Fuel Check Webhook", "Validate Batch", 0),
        ("Validate Batch", "Normalise Transactions", 0),
        ("Normalise Transactions", "Check Fuel Transactions", 0),
        ("Check Fuel Transactions", "Route by Status", 0),
        ("Flagged Transactions", "AI Manager Brief", 0),
        ("AI Manager Brief", "Parse Manager Brief", 0),
        ("Parse Manager Brief", "Merge Results", 0),
        ("Merge Results", "Rank & Total At Stake", 0),
        ("Rank & Total At Stake", "Build Fuel Report", 0),
        ("Build Fuel Report", "Respond — Fuel Report", 0),
        ("Respond — Fuel Report", "Log Run Summary", 0),
    ]:
        connections.setdefault(src, {"main": [[]]})
        connections[src]["main"][0].append({"index": inp, "node": dst, "type": "main"})
    # Switch: CONSUMPTION_SPIKE + IMPOSSIBLE_FILL + DUPLICATE -> AI brief
    # branch; OK bypasses AI; UNKNOWN (+ fallback) bypasses, excluded.
    connections["Route by Status"] = {"main": [
        [{"index": 0, "node": "Flagged Transactions", "type": "main"}],
        [{"index": 1, "node": "Flagged Transactions", "type": "main"}],
        [{"index": 2, "node": "Flagged Transactions", "type": "main"}],
        [{"index": 1, "node": "Merge Results", "type": "main"}],
        [{"index": 2, "node": "Merge Results", "type": "main"}],
        [{"index": 2, "node": "Merge Results", "type": "main"}],
    ]}
    connections["Groq Chat Model"] = {"ai_languageModel": [
        [{"index": 0, "node": "AI Manager Brief", "type": "ai_languageModel"}],
    ]}

    return {"id": WORKFLOW_ID, "active": True, "connections": connections,
            "name": WORKFLOW_NAME, "nodes": nodes, "pinData": {},
            "settings": {"executionOrder": "v1"}}


if __name__ == "__main__":
    wf = build()
    out = "/home/hatch/workspace/projects/ai-fleet-fuel-checker/fuel.json"
    with open(out, "w") as f:
        json.dump(wf, f, indent=1, ensure_ascii=False)
    print("wrote", out, "nodes:", len(wf["nodes"]), "id:", wf["id"])
    print("webhookId:", WEBHOOK_ID)
