"""Monitoring dashboard built from the JSON artifacts and the runtime event log.

Read-only reporting: it never runs repairs and is never an input to the agent or
the verifier. ``build`` writes one self-contained HTML file with the data
embedded, so it opens from disk with no server or network access. ``serve``
rebuilds the page on every request and has the browser reload it, so it shows
new evaluation results and controller events while they are written (live
monitoring). Alerts use only runtime signals (escalations, agent errors,
latency, spend), never gold answers.
"""
from __future__ import annotations
import json
from datetime import datetime, timezone
from pathlib import Path

SOURCES = {
    "baseline": "baseline.json",
    "pilot": "pilot_results.json",
    "heldout": "heldout_results.json",
    "checker": "checker_challenges.json",
    "live": "claude_pilot_results.json",
    "candidates": "candidate_experiment.json",
    "demo": "demo.json",
    "under": "underspecified_results.json",
    "live_eval": "live_eval_results.json",
    "repair": "repair.json",
    "quality": "verifier_quality_results.json",
    "historical_live": "historical_live_replay.json",
    "historical_quality": "historical_quality_replay.json",
}

# Alert thresholds over the most recent WINDOW finished incidents.
WINDOW = 50
THRESHOLDS = {"escalation_rate": 0.40, "agent_error_rate": 0.20, "p95_latency_seconds": 60.0, "spend_usd": 5.0}


def read_events(artifacts, limit=1000):
    path = Path(artifacts) / "events.jsonl"
    if not path.exists():
        return []
    events = []
    for line in path.read_text(encoding="utf-8").splitlines()[-limit:]:
        try:
            events.append(json.loads(line))
        except ValueError:
            continue  # a partially written last line is skipped, not fatal
    return events


def alerts(events):
    """Runtime health checks; each alert names the signal, its value and the limit."""
    finals = [e for e in events if e.get("stage") == "final"][-WINDOW:]
    agent = [e for e in events if e.get("stage") == "agent"][-WINDOW:]
    out = []

    def check(name, value, label):
        limit = THRESHOLDS[name]
        if value is not None and value > limit:
            out.append({"signal": name, "value": value, "limit": limit, "message": label})

    if finals:
        check("escalation_rate", sum(e["decision"] != "accept" for e in finals) / len(finals),
              "Many incidents are going to human review")
        lat = sorted(e.get("seconds") or 0 for e in finals)
        check("p95_latency_seconds", lat[min(len(lat) - 1, int(0.95 * len(lat)))], "Incidents are slow to resolve")
    if agent:
        check("agent_error_rate", sum(e["decision"] == "error" for e in agent) / len(agent),
              "Agent calls are failing; fallbacks are carrying the load")
    check("spend_usd", sum(e.get("cost_usd") or 0 for e in events if e.get("stage") == "agent"), "Agent spend is over budget")
    return out


def collect(artifacts):
    artifacts = Path(artifacts)
    data = {}
    for key, name in SOURCES.items():
        path = artifacts / name
        published=Path(__file__).resolve().parent.parent/'results'/name
        if not path.exists() and artifacts.resolve()==(Path(__file__).resolve().parent.parent/'artifacts').resolve() and published.exists():
            path=published
        try:
            data[key] = json.loads(path.read_text()) if path.exists() else None
        except ValueError:
            data[key] = None
    data["events"] = read_events(artifacts)
    data["alerts"] = alerts(data["events"])
    data["thresholds"] = THRESHOLDS
    data["generated_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    return data


def render(artifacts="artifacts", refresh=None):
    payload = json.dumps(collect(artifacts), default=str).replace("</", "<\\/")
    head = f'<meta http-equiv="refresh" content="{int(refresh)}">' if refresh else ""
    return TEMPLATE.replace("__REFRESH__", head).replace("__DATA__", payload)


def build(artifacts="artifacts", output=None):
    output = Path(output) if output else Path(artifacts) / "dashboard.html"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(render(artifacts), encoding="utf-8")
    return output


def serve(artifacts="artifacts", port=8765, refresh=5):
    """Serve the live dashboard on localhost only; every request re-reads artifacts."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path.split("?")[0] == "/alerts.json":
                body, kind = json.dumps(alerts(read_events(artifacts))).encode(), "application/json"
            elif self.path.split("?")[0] in {"/", "/index.html"}:
                body, kind = render(artifacts, refresh).encode(), "text/html; charset=utf-8"
            else:
                self.send_error(404); return
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"Monitoring http://127.0.0.1:{port}/ (refresh every {refresh}s; Ctrl-C to stop)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


TEMPLATE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
__REFRESH__
<title>PipelineMedic Monitor</title>
<style>
:root{--bg:#f7f7f5;--card:#fff;--ink:#1d1d1b;--muted:#6b6b66;--line:#e4e3de;
--ok:#2f7d4f;--ok-bg:#e3f1e8;--warn:#9a6a00;--warn-bg:#fbf0d6;--bad:#b3362c;--bad-bg:#f8e1de;--accent:#2b5c9e}
@media (prefers-color-scheme:dark){:root{--bg:#141413;--card:#1e1e1c;--ink:#ecebe6;--muted:#9c9b94;--line:#33322f;
--ok:#6cc48f;--ok-bg:#1d3326;--warn:#e0b450;--warn-bg:#3a2f14;--bad:#ef8a80;--bad-bg:#3d1f1c;--accent:#7fa8e0}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
main{max-width:1180px;margin:0 auto;padding:24px 16px 64px}
h1{font-size:22px;margin:0}h2{font-size:15px;margin:0 0 12px}
.sub{color:var(--muted);font-size:13px}
header{display:flex;justify-content:space-between;align-items:flex-end;gap:12px;flex-wrap:wrap;margin-bottom:20px}
.grid{display:grid;gap:12px}.kpis{grid-template-columns:repeat(auto-fit,minmax(180px,1fr));margin-bottom:12px}
.two{grid-template-columns:repeat(auto-fit,minmax(min(420px,100%),1fr))}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px;min-width:0}
.kpi .v{font-size:24px;font-weight:600;font-variant-numeric:tabular-nums}.kpi .l{color:var(--muted);font-size:12px;text-transform:uppercase;letter-spacing:.04em}
section{margin-top:12px}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
th,td{text-align:left;padding:7px 8px;overflow-wrap:break-word;word-break:normal;border-bottom:1px solid var(--line);vertical-align:top}
th{color:var(--muted);font-weight:500;font-size:12px}
.scroll{overflow-x:auto}.tall{max-height:420px;overflow:auto}
.pill{display:inline-block;padding:1px 8px;border-radius:99px;font-size:12px;font-weight:500;white-space:nowrap}
.accept{color:var(--ok);background:var(--ok-bg)}.human_review{color:var(--warn);background:var(--warn-bg)}
.reject,.error{color:var(--bad);background:var(--bad-bg)}
.empty{color:var(--muted);font-style:italic}
.bar{display:flex;height:14px;border-radius:4px;overflow:hidden;background:var(--line);min-width:120px}
.bar span{display:block;height:100%}
.legend{display:flex;gap:14px;font-size:12px;color:var(--muted);margin-bottom:8px;flex-wrap:wrap}
.legend i{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:5px;vertical-align:-1px}
.filters{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:10px}
select{background:var(--card);color:var(--ink);border:1px solid var(--line);border-radius:6px;padding:4px 8px;font:inherit}
code{font-size:12px}
.small{font-size:12px;color:var(--muted)}
.alert{border:1px solid var(--bad);background:var(--bad-bg);color:var(--bad);border-radius:10px;padding:10px 14px;margin-bottom:12px}
.allclear{border:1px solid var(--line);background:var(--ok-bg);color:var(--ok);border-radius:10px;padding:8px 14px;margin-bottom:12px;font-size:13px}
</style>
</head>
<body>
<main>
<header>
  <div><h1>PipelineMedic Monitor</h1><div class="sub">Repair decisions, review queue and verifier health from <code>artifacts/</code></div></div>
  <div class="sub" id="gen"></div>
</header>
<div id="alerts"></div>
<div class="grid kpis" id="kpis"></div>
<section class="card"><h2>Scorecard</h2><div class="scroll" id="score"></div></section>
<section class="grid two">
  <div class="card"><h2>Human-review queue</h2><div class="tall" id="queue"></div></div>
  <div class="card"><h2>Outcomes by fault family</h2><div class="scroll" id="families"></div></div>
</section>
<section class="grid two">
  <div class="card"><h2>Live agent</h2><div class="scroll" id="live"></div></div>
  <div class="card"><h2>1-vs-N candidates</h2><div class="scroll" id="cands"></div></div>
</section>
<section class="card"><h2>Under-specified contracts</h2><div class="scroll" id="under"></div></section>
<section class="card"><h2>Scaled live evaluation</h2><div class="scroll" id="liveeval"></div></section>
<section class="card"><h2>Controller events (retry &amp; fallback)</h2><div class="scroll tall" id="events"></div></section>
<section class="card"><h2>Verifier negative controls</h2><div class="scroll" id="checker"></div></section>
<section class="card"><h2>All decisions</h2>
  <div class="filters" id="filters"></div><div class="scroll tall" id="decisions"></div></section>
</main>
<script id="data" type="application/json">__DATA__</script>
<script>
const D = JSON.parse(document.getElementById('data').textContent);
const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const pill = d => `<span class="pill ${esc(d)}">${esc(String(d).replace('_',' '))}</span>`;
const missing = cmd => `<p class="empty">Not run yet: <code>./run_local.sh ${cmd}</code></p>`;
const pct = (a, b) => b ? `${a}/${b}` : '—';
const money = v => v == null ? '—' : 'R$ ' + Number(v).toLocaleString('en-US', {minimumFractionDigits: 2, maximumFractionDigits: 2});
const usd = v => v == null ? '—' : '$' + Number(v).toFixed(3);
const table = (head, rows) => rows.length
  ? `<table><thead><tr>${head.map(h => `<th>${h}</th>`).join('')}</tr></thead><tbody>${rows.map(r => `<tr>${r.map(c => `<td>${c}</td>`).join('')}</tr>`).join('')}</tbody></table>`
  : '<p class="empty">Nothing to show.</p>';

$('gen').textContent = 'Generated ' + D.generated_at;

// KPIs
(() => {
  const m = D.baseline?.metrics, v = D.baseline?.verdict?.decision;
  const live = (D.live?.cases || []).reduce((s, c) => s + (c.estimated_cost_usd || 0), 0)
    + (D.candidates?.results || []).reduce((s, r) => s + (r.total_cost_usd || 0), 0) + (D.live_eval?.spent_usd || 0);
  const wrong = ['pilot', 'heldout'].reduce((s, k) => s + (D[k]?.summary?.fixed_rules_with_verifier?.incorrect_acceptances || 0), 0)
    + (D.under?.summary?.inferring_rules_with_verifier?.incorrect_acceptances || 0)
    + (D.live_eval?.summary?.all?.agent_with_verifier?.incorrect_acceptances || 0)
    + (D.live_eval?.summary?.all?.controller?.incorrect_acceptances || 0);
  const k = [
    ['Orders', m ? m.order_count.toLocaleString() : '—'],
    ['Payment total', m ? money(m.payment_total) : '—'],
    ['Late delivery rate', m?.late_delivery_rate != null ? (m.late_delivery_rate * 100).toFixed(2) + '%' : '—'],
    ['Baseline verdict', v ? pill(v) : '—'],
    ['Unsafe acceptances (verified)', String(wrong)],
    ['Live agent spend', usd(live)],
  ];
  $('kpis').innerHTML = k.map(([l, v]) => `<div class="card kpi"><div class="l">${l}</div><div class="v">${v}</div></div>`).join('');
})();

// Scorecard
(() => {
  const rows = [];
  const names = {unrepaired: 'Unrepaired', fixed_rules: 'Fixed rules', fixed_rules_with_verifier: 'Fixed rules + verifier'};
  for (const [key, label] of [['pilot', 'Development pilot'], ['heldout', 'Held-out']]) {
    const s = D[key]?.summary; if (!s) continue;
    for (const [m, x] of Object.entries(s))
      rows.push([label, names[m] || m, pct(x.correct_recoveries, x.repairable_cases), pct(x.appropriate_reviews, x.review_cases),
        x.incorrect_acceptances ? `<b style="color:var(--bad)">${x.incorrect_acceptances}</b>` : '0', x.mean_runtime_seconds.toFixed(2) + 's']);
  }
  for (const [label, run] of [['Agent alone', 'agent_alone'], ['Agent + verifier', 'agent_with_verifier']]) {
    const cs = (D.live?.cases || []).filter(c => c.runs);
    if (!cs.length) continue;
    const rep = cs.filter(c => c.family !== 'ambiguous'), rev = cs.filter(c => c.family === 'ambiguous');
    const wrong = cs.filter(c => c.runs[run].incorrect_acceptance).length;
    rows.push(['Live smoke cases', label, pct(rep.filter(c => c.runs[run].correct_recovery).length, rep.length),
      pct(rev.filter(c => c.runs[run].appropriate_review).length, rev.length),
      wrong ? `<b style="color:var(--bad)">${wrong}</b>` : '0', '—']);
  }
  $('score').innerHTML = rows.length ? table(['Suite', 'Method', 'Correct recoveries', 'Appropriate reviews', 'Unsafe acceptances', 'Mean runtime'], rows) : missing('evaluate');
})();

// Human-review queue
(() => {
  const q = [];
  for (const [key, label] of [['pilot', 'Pilot'], ['heldout', 'Held-out']])
    for (const c of D[key]?.cases || [])
      if (c.method === 'fixed_rules_with_verifier' && c.decision === 'human_review')
        q.push([label, esc(c.scenario), esc((c.failures || [])[0] || '—')]);
  for (const c of D.live?.cases || [])
    if (c.runs?.agent_with_verifier?.decision === 'human_review')
      q.push(['Live agent', esc(c.family), esc(c.plan?.reason || (c.runs.agent_with_verifier.failures || [])[0] || '—')]);
  if (D.demo?.decision?.decision === 'human_review')
    q.push(['Demo', esc(D.demo.fault), esc((D.demo.decision.failures || [])[0] || D.demo.plan?.reason || '—')]);
  $('queue').innerHTML = (D.pilot || D.heldout || D.live)
    ? `<p class="small">${q.length} item${q.length === 1 ? '' : 's'} escalated instead of auto-repaired.</p>` + table(['Source', 'Case', 'Reason'], q)
    : missing('evaluate');
})();

// Outcomes by family
(() => {
  const colors = {accept: 'var(--ok)', human_review: 'var(--warn)', reject: 'var(--bad)'};
  const out = [];
  for (const [key, label] of [['pilot', 'Pilot'], ['heldout', 'Held-out']]) {
    const cases = D[key]?.cases || [];
    const fams = [...new Set(cases.map(c => c.family))];
    for (const f of fams) for (const m of ['unrepaired', 'fixed_rules_with_verifier']) {
      const sel = cases.filter(c => c.family === f && c.method === m);
      const n = {accept: 0, human_review: 0, reject: 0};
      sel.forEach(c => n[c.decision] = (n[c.decision] || 0) + 1);
      const bar = Object.entries(n).filter(([, v]) => v).map(([d, v]) => `<span title="${d}: ${v}" style="width:${100 * v / sel.length}%;background:${colors[d]}"></span>`).join('');
      out.push([`${label} · ${esc(f)}`, m === 'unrepaired' ? 'unrepaired' : 'verified', `<div class="bar">${bar}</div>`]);
    }
  }
  $('families').innerHTML = out.length
    ? `<div class="legend"><span><i style="background:var(--ok)"></i>accept</span><span><i style="background:var(--warn)"></i>human review</span><span><i style="background:var(--bad)"></i>reject</span></div>` + table(['Family', 'Run', 'Decisions'], out)
    : missing('evaluate');
})();

// Live agent
(() => {
  const historical = !D.live?.cases && D.historical_live?.cases;
  const cs = D.live?.cases || D.historical_live?.cases;
  if (!cs) { $('live').innerHTML = missing('live-pilot'); return; }
  $('live').innerHTML = (historical ? '<p>Historical trace replay; no new model calls. The archived date proposal fails.</p>' : '') + table(['Fault', 'Agent alone', 'With verifier', 'Correct', 'Latency', 'Cost'], cs.map(c => c.runs ? [
    esc(c.family), pill(c.runs.agent_alone.decision), pill(c.runs.agent_with_verifier.decision),
    (c.family === 'ambiguous' ? c.runs.agent_with_verifier.appropriate_review : c.runs.agent_with_verifier.correct_recovery) ? '✓' : '✗',
    (c.claude_seconds ?? c.original_model_seconds ?? 0).toFixed(1) + 's', usd(c.estimated_cost_usd ?? c.reported_original_cost_usd)] : [esc(c.family), pill('error'), '', esc(c.error), '', '']));
})();

// Candidates
(() => {
  const quality = D.quality && D.quality?.complete_pools === D.quality?.expected_pools && !D.quality?.stopped ? D.quality : D.historical_quality;
  if (quality?.summary) {
    $('cands').innerHTML = '<p>' + esc(quality.status) + '</p>' + table(['Checker / N', 'Cases', 'Correct recoveries', 'Correct reviews', 'Unsafe acceptances'],
      Object.entries(quality.summary).map(([k,r]) => [esc(k),r.cases,r.correct_recoveries,r.appropriate_reviews ?? 'n/a',r.unsafe_acceptances]));
    return;
  }
  const rs = D.candidates?.results;
  if (!rs) { $('cands').innerHTML = missing('candidate-experiment'); return; }
  $('cands').innerHTML = table(['Fault', 'N', 'Candidates', '1 candidate', 'Best of N', 'Distinct plans', 'Cost'], rs.map(r => [
    esc(r.family), r.n, r.candidates.map(c => pill(c.decision)).join(' '),
    r.one_candidate.correct ? '✓' : '✗', r.best_of_n.correct ? '✓' : '✗', r.distinct_plans, usd(r.total_cost_usd)]));
})();

// Checker
(() => {
  const cs = D.checker?.cases;
  if (!cs) { $('checker').innerHTML = missing('checker-tests'); return; }
  $('checker').innerHTML = `<p class="small">Hand-built bad candidates. The full verifier should reject every one.</p>` +
    table(['Corruption', 'Full verifier', 'Schema-only', 'Caught by'], cs.map(c => [
      esc(c.challenge), pill(c.full.decision), pill(c.schema_only.decision), esc(c.full.failures.join('; '))]));
})();

// All decisions with filters
(() => {
  const all = [];
  for (const [key, label] of [['pilot', 'Pilot'], ['heldout', 'Held-out']])
    for (const c of D[key]?.cases || []) all.push({suite: label, ...c});
  if (!all.length) { $('decisions').innerHTML = missing('evaluate'); return; }
  const opts = k => ['all', ...new Set(all.map(r => r[k]))];
  const keys = ['suite', 'method', 'decision'];
  $('filters').innerHTML = keys.map(k => `<select data-k="${k}">${opts(k).map(o => `<option>${esc(o)}</option>`).join('')}</select>`).join('');
  const render = () => {
    const f = Object.fromEntries([...document.querySelectorAll('#filters select')].map(s => [s.dataset.k, s.value]));
    const rows = all.filter(r => keys.every(k => f[k] === 'all' || r[k] === f[k]));
    $('decisions').innerHTML = `<p class="small">${rows.length} of ${all.length} runs</p>` + table(['Suite', 'Scenario', 'Method', 'Decision', 'Correct', 'Detail'], rows.map(r => [
      r.suite, esc(r.scenario), esc(r.method), pill(r.decision),
      r.correct_recovery || r.appropriate_review ? '✓' : (r.incorrect_acceptance ? '<b style="color:var(--bad)">wrong</b>' : ''),
      `<span class="small">${esc((r.failures || [])[0] || '')}</span>`]));
  };
  document.querySelectorAll('#filters select').forEach(s => s.addEventListener('change', render));
  render();
})();

// Alerts
(() => {
  const a = D.alerts || [];
  const fmt = (s, v) => s.endsWith('rate') ? (v * 100).toFixed(0) + '%' : s.endsWith('usd') ? usd(v) : v.toFixed(1) + 's';
  if (!(D.events || []).length) { $('alerts').innerHTML = ''; return; }
  $('alerts').innerHTML = a.length
    ? a.map(x => `<div class="alert"><b>${esc(x.message)}</b> · ${esc(x.signal)} ${fmt(x.signal, x.value)} (limit ${fmt(x.signal, x.limit)})</div>`).join('')
    : `<div class="allclear">All runtime signals within limits over the last ${(D.events || []).filter(e => e.stage === 'final').length} incidents.</div>`;
})();

// Under-specified
(() => {
  const u = D.under;
  if (!u) { $('under').innerHTML = missing('underspecified'); return; }
  const names = {unrepaired: 'Unrepaired', fixed_rules_with_verifier: 'Documented rules + verifier', inferring_rules: 'Inference rules', inferring_rules_with_verifier: 'Inference rules + verifier'};
  const rows = Object.entries(u.summary).map(([m, x]) => [names[m] || esc(m), pct(x.correct_recoveries, x.repairable_cases), pct(x.appropriate_reviews, x.review_cases),
    x.incorrect_acceptances ? `<b style="color:var(--bad)">${x.incorrect_acceptances}</b>` : '0']);
  $('under').innerHTML = `<p class="small">Faults the contract does not document; ${esc(u.data_split?.split || '')} split (${u.data_split?.orders ?? '?'} orders). Expected handling: ${Object.entries(u.expected_handling).map(([f, e]) => `${esc(f)} → ${esc(e)}`).join(', ')}.</p>` +
    table(['Method', 'Correct recoveries', 'Appropriate reviews', 'Unsafe acceptances'], rows);
})();

// Scaled live evaluation
(() => {
  const L = D.live_eval;
  if (!L) { $('liveeval').innerHTML = missing('live-eval'); return; }
  const names = {agent_alone: 'Agent alone', agent_with_verifier: 'Agent + verifier', controller: 'Agent + retry/fallback', inferring_rules_with_verifier: 'Inference rules + verifier', fixed_rules_with_verifier: 'Documented rules + verifier'};
  const rows = [];
  for (const [suite, s] of Object.entries(L.summary || {})) for (const [m, x] of Object.entries(s))
    rows.push([esc(suite), names[m] || esc(m), pct(x.correct_recoveries, x.repairable_cases), pct(x.appropriate_reviews, x.review_cases),
      x.incorrect_acceptances ? `<b style="color:var(--bad)">${x.incorrect_acceptances}</b>` : '0']);
  const errs = (L.cases || []).filter(c => c.error).length;
  $('liveeval').innerHTML = `<p class="small">${(L.cases || []).length} live cases · spent ${usd(L.spent_usd)} of ${usd(L.max_usd)} · ${errs} failed calls${L.stopped ? ' · ' + esc(L.stopped) : ''} · escalated plans that would have been right: ${pct(L.suggestions?.plan_would_have_been_correct || 0, L.suggestions?.escalated_with_plan || 0)}</p>` +
    table(['Suite', 'Method', 'Correct recoveries', 'Appropriate reviews', 'Unsafe acceptances'], rows);
})();

// Controller events
(() => {
  const ev = (D.events || []).slice(-200).reverse();
  if (!ev.length) { $('events').innerHTML = `<p class="empty">No events yet: <code>./run_local.sh repair --fault undoc_combined --offline</code> or <code>live-eval</code>, then <code>./run_local.sh monitor</code>.</p>`; return; }
  $('events').innerHTML = `<p class="small">Newest first; ${(D.events || []).length} events in <code>artifacts/events.jsonl</code>.</p>` +
    table(['Time', 'Case', 'Stage', 'Decision', 'Detail', 'Latency', 'Cost'], ev.map(e => [
      esc(e.ts), esc(e.case), esc(e.stage) + (e.source ? ' · ' + esc(e.source) : ''), pill(e.decision), `<span class="small">${esc(e.detail || '')}</span>`,
      e.seconds != null ? Number(e.seconds).toFixed(1) + 's' : '—', usd(e.cost_usd)]));
})();
</script>
</body>
</html>
"""
