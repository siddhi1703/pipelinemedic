"""PipelineMedic web UI.

    .venv/bin/pip install -r requirements-ui.txt
    .venv/bin/streamlit run app.py

The UI calls the same functions as the CLI (fault injection, repair rules,
controller, verifier). It never edits data/. Controller events and budget
metadata are stored under artifacts/; uploaded raw rows stay in session memory.
"""
from __future__ import annotations

import base64
import json
import shutil
from pathlib import Path

import streamlit as st

from pipelinemedic.controller import EventLog, repair
from pipelinemedic.core import attempt, fixed_plan, infer_plan
from pipelinemedic.data import load_sample, split_bundle
from pipelinemedic.evaluate import NOOP, checker_challenges, run_heldout, run_pilot, run_underspecified
from pipelinemedic.heldout import inject_heldout
from pipelinemedic.scenarios import inject
from pipelinemedic.underspecified import inject_underspecified

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data" / "olist_5000"
ARTIFACTS = ROOT / "artifacts"
CHECK_NAMES = {
    "contract_amendments": "Contract amendments are backed by evidence",
    "schema": "Required columns present",
    "natural_keys": "No duplicate keys",
    "foreign_keys": "Every item/payment has its order",
    "source_coverage_and_values": "Every valid source record kept, unchanged",
    "replay_exclusion": "Replayed batches excluded",
    "report_invariants": "Report totals match source evidence",
}

# name -> (suite, injector, plain-English description)
FAULTS = {
    "replay": ("Pilot", inject, "The payments batch is loaded again (duplicate ingestion)."),
    "rename": ("Pilot", inject, "payment_value is renamed; the contract documents the alias."),
    "date": ("Pilot", inject, "Order dates switch to a documented non-ISO format."),
    "combined": ("Pilot", inject, "Rename + date format + replay, all at once."),
    "ambiguous": ("Pilot", inject, "Dates like 03/04 with no documented format: day or month first?"),
    "rename_items": ("Held-out", inject_heldout, "An items column is renamed (unseen alias)."),
    "date_items": ("Held-out", inject_heldout, "Item shipping dates use an unseen format."),
    "replay_orders": ("Held-out", inject_heldout, "The orders batch is replayed."),
    "rename_payments_alt": ("Held-out", inject_heldout, "payment_value renamed with an unseen alias."),
    "triple_items": ("Held-out", inject_heldout, "Three faults combined on the items table."),
    "ambiguous_estimated": ("Held-out", inject_heldout, "Ambiguous estimated-delivery dates."),
    "undoc_rename_payments": ("Under-specified", inject_underspecified, "payment_value renamed, and the contract does NOT say so."),
    "stale_date_orders": ("Under-specified", inject_underspecified, "Date format changed; the contract still lists the old one."),
    "undoc_rename_typed": ("Under-specified", inject_underspecified, "Two columns of different types renamed, undocumented."),
    "undoc_combined": ("Under-specified", inject_underspecified, "Undocumented rename + stale date format together."),
    "undoc_rename_item_pair": ("Under-specified", inject_underspecified, "price and freight both renamed: same type, so the data can't tell which is which."),
    "stale_date_mixed": ("Under-specified", inject_underspecified, "Mixed date formats where some values are ambiguous."),
}
METHODS = {
    "Documented rules": "Follow only what the source contract documents.",
    "Inference rules": "Propose a mapping or date format; the checker requires source evidence before acceptance.",
    "Retry + fallback controller (offline)": "Inference rules, then documented rules, then human review; logged to events.jsonl.",
    "Claude + controller (live API call)": "Claude proposes the plan, retries with verifier feedback, then falls back to the rules.",
}

st.set_page_config(page_title="PipelineMedic", page_icon="🩺", layout="wide")


@st.cache_resource(show_spinner="Loading the 5,000-order Olist sample…")
def clean_bundle(split):
    return split_bundle(load_sample(DATA), split)


@st.cache_data(show_spinner=False)
def clean_metrics(split):
    return attempt(clean_bundle(split), NOOP)["outcome"]["metrics"]


def money(value):
    return f"R$ {float(value):,.2f}" if value is not None else "–"


def pct(value):
    return f"{value:.2%}" if value is not None else "–"


def metric_row(metrics, reference=None):
    cols = st.columns([1, 1.9, 1.1, 1.2])
    rows = [("Orders", "order_count", str), ("Payment total", "payment_total", money),
            ("Late deliveries", "late_delivered_orders", str), ("Late delivery rate", "late_delivery_rate", pct)]
    for col, (label, key, fmt) in zip(cols, rows):
        value = metrics.get(key)
        delta = None
        if reference is not None and value is not None and reference.get(key) is not None:
            diff = float(value) - float(reference[key])
            if abs(diff) > 1e-9:
                delta = (money(diff) if key == "payment_total" else pct(diff) if key == "late_delivery_rate" else f"{diff:+,.0f}")
        col.metric(label, fmt(value), delta, delta_color="inverse" if delta else "off")


def what_changed(clean, broken):
    """Plain description of how the broken bundle differs from the clean one."""
    notes = []
    for table, contract in clean["contracts"].items():
        clean_cols = set(contract["columns"])
        broken_batches = [b for b in broken["batches"] if b["table"] == table]
        present = set().union(*(set(r) for b in broken_batches for r in b["rows"][:1])) if broken_batches else set()
        gone, new = sorted(clean_cols - present), sorted(present - clean_cols)
        if gone or new:
            notes.append(f"**{table}**: column(s) `{', '.join(gone)}` missing, new column(s) `{', '.join(new)}`")
        if len(broken_batches) > 1:
            notes.append(f"**{table}**: {len(broken_batches)} batches arrived with batch id `{broken_batches[0]['batch_id']}` (expected 1)")
        if broken_batches:
            clean_row, broken_row = clean_batch_row(clean, table), broken_batches[0]["rows"][0]
            for col in clean_cols & set(broken_row):
                if clean_row.get(col) != broken_row.get(col):
                    notes.append(f"**{table}.{col}**: `{clean_row.get(col)}` now arrives as `{broken_row.get(col)}`")
                    break
        bc, cc = broken["contracts"][table], contract
        if bc["aliases"] != cc["aliases"]:
            notes.append(f"**{table} contract** documents alias(es): `{bc['aliases']}`")
        for col, fmt in bc["date_formats"].items():
            if fmt != cc["date_formats"].get(col):
                notes.append(f"**{table} contract** says `{col}` uses format `{fmt}`" if fmt else f"**{table} contract** has no trusted format for `{col}`")
    return notes or ["Nothing visible at the row level; see the verifier."]


def clean_batch_row(bundle, table):
    return next(b for b in bundle["batches"] if b["table"] == table)["rows"][0]


def describe_op(op):
    if op["op"] == "rename_column":
        return f"Rename `{op['table']}.{op['source']}` → `{op['target']}`"
    if op["op"] == "parse_date":
        return f"Parse `{op['table']}.{op['column']}` from `{op['format']}` to ISO"
    return "Skip batches that are exact replays (same table, batch id and SHA-256)"


def show_plan(plan, title="Repair plan"):
    st.markdown(f"**{title}**")
    if not plan:
        st.write("No plan.")
        return
    if plan.get("human_review"):
        st.warning(f"Plan asks for human review: {plan.get('reason', '')}")
    for op in plan.get("operations", []):
        st.markdown(f"- {describe_op(op)}")
    if not plan.get("operations") and not plan.get("human_review"):
        st.write("No operations.")
    with st.expander("Plan JSON"):
        st.json(plan)


def show_verdict(verdict):
    decision = verdict.get("decision")
    if decision == "accept":
        st.success("✅ ACCEPTED: the verifier confirmed every check, so the repair is promoted.")
    elif decision == "human_review":
        st.warning("👤 HUMAN REVIEW: the evidence doesn't determine a safe repair, so nothing is changed.")
    else:
        st.error("❌ REJECTED: the repair would change valid data or break a check.")
    checks = verdict.get("checks")
    failures = verdict.get("failures", [])
    if checks:
        for key in checks:
            st.markdown(f"✅ {CHECK_NAMES.get(key, key)}")
    for f in failures:
        st.markdown(f"{'⚠️' if decision == 'human_review' else '❌'} {f}")
    for a in verdict.get("amendments") or []:
        st.caption(f"Contract amendment recorded for audit: {a}")


# ---------------------------------------------------------------- sidebar
st.sidebar.title("🩺 PipelineMedic")
st.sidebar.caption("Bounded, independently verified repair of e-commerce data pipelines.")
split = st.sidebar.selectbox("Demo data split", ["test", "dev", "all"], key="demo_split", help="Bundled demo only: test 1,484 orders · dev 3,516 · all 5,000. Uploaded files use all their records.")
if not DATA.exists():
    st.error(f"Data not found at `{DATA}`. Run `./run_local.sh prepare --source <olist csvs>`.")
    st.stop()
claude_available = shutil.which("claude") is not None
st.sidebar.markdown("**Claude CLI:** " + ("found ✅" if claude_available else "not installed (live mode off)"))
st.sidebar.divider()
st.sidebar.markdown("**Bundled demo reference** (" + split + " split)")
m = clean_metrics(split)
st.sidebar.markdown(f"- {m['order_count']:,} orders\n- {money(m['payment_total'])}\n- {pct(m['late_delivery_rate'])} late")

upload_tab, demo_tab, results_tab, dash_tab = st.tabs(["Upload & check files", "🔧 Live repair demo", "📊 Results", "🖥️ Monitoring dashboard"])

with upload_tab:
    from pipelinemedic.upload_ui import render_upload_page
    render_upload_page(clean_bundle("all"))

# ---------------------------------------------------------------- demo
def demo_page():
    st.header("Break the data, repair it, verify it")
    left, right = st.columns([2, 1])
    suites = ["Pilot", "Held-out", "Under-specified"]
    suite = left.radio("Fault suite", suites, horizontal=True, key="demo_suite")
    names = [k for k, v in FAULTS.items() if v[0] == suite]
    fault = left.selectbox("Fault", names, format_func=lambda k: f"{k}: {FAULTS[k][2]}", key="demo_fault")
    variant = right.number_input("Variant", 1, 4, 1, key="demo_variant", help="Each fault has variants with different aliases, formats or repeat counts.") - 1
    methods = list(METHODS) if claude_available else list(METHODS)[:3]
    method = right.selectbox("Repair with", methods, key="demo_method", help="\n\n".join(f"**{k}**: {v}" for k, v in METHODS.items()))
    st.caption(METHODS[method])

    key = (split, fault, variant)
    if st.button("💥 1. Inject the fault", type="primary", key="demo_inject"):
        st.session_state["broken"] = (key, FAULTS[fault][1](clean_bundle(split), fault, variant))
        st.session_state.pop("result", None)

    broken_state = st.session_state.get("broken")
    if not broken_state or broken_state[0] != key:
        st.info("Pick a fault and click **Inject the fault**.")
        return
    broken = broken_state[1]
    clean = clean_bundle(split)
    reference = clean_metrics(split)

    st.subheader("What broke")
    for note in what_changed(clean, broken):
        st.markdown(f"- {note}")

    st.subheader("Without PipelineMedic")
    raw = attempt(broken, NOOP, checker=False)
    if raw["outcome"].get("status") == "error":
        st.error(f"The pipeline crashes: `{raw['outcome']['reason']}`")
    else:
        st.warning("The pipeline runs without an error, but the report is wrong:")
        metric_row(raw["outcome"]["metrics"], reference)

    if st.button("🩺 2. Diagnose, repair and verify", key="demo_repair"):
        with st.spinner("Repairing on a copy and running the verifier…"):
            if method == "Documented rules":
                plan = fixed_plan(broken)
                st.session_state["result"] = (key, method, {"plan": plan, "run": attempt(broken, plan)})
            elif method == "Inference rules":
                plan = infer_plan(broken)
                st.session_state["result"] = (key, method, {"plan": plan, "run": attempt(broken, plan)})
            else:
                proposer = None
                if method.startswith("Claude"):
                    from pipelinemedic.agent import propose
                    proposer = lambda b, feedback=None: propose(b, ARTIFACTS / "ui_trace.json", feedback=feedback)
                res = repair(broken, f"ui-{fault}-{variant + 1:02d}", proposer, retries=1,
                             log=EventLog(ARTIFACTS / "events.jsonl"))
                st.session_state["result"] = (key, method, {"controller": res})

    result = st.session_state.get("result")
    if not result or result[0] != key or result[1] != method:
        return
    payload = result[2]

    st.subheader("Repair and verification")
    a, b = st.columns(2)
    if "controller" in payload:
        res = payload["controller"]
        with a:
            show_plan(res["plan"] or res["suggested_plan"], "Accepted plan" if res["plan"] else "Suggested plan (for the reviewer)")
            st.markdown("**Controller trail**")
            st.dataframe([{"stage": s["stage"], "attempt": s["attempt"], "decision": s["decision"],
                           "detail": s["detail"], "seconds": round(s["seconds"], 2), "cost $": s["cost_usd"]}
                          for s in res["trail"]], hide_index=True, width="stretch")
            st.caption(f"Final source: {res['source']} · {res['seconds']:.1f} s · ${res['cost_usd'] or 0:.3f}")
        run = res["run"]
        with b:
            if run:
                show_verdict(run["verdict"])
            else:
                show_verdict({"decision": "human_review", "failures": res["reasons"]})
    else:
        run = payload["run"]
        with a:
            show_plan(payload["plan"])
        with b:
            show_verdict(run["verdict"])

    if run and run["verdict"]["decision"] == "accept":
        st.subheader("Repaired report")
        metric_row(run["outcome"]["metrics"], reference)
        same = all(str(run["outcome"]["metrics"][k]) == str(reference[k]) for k in reference)
        (st.success if same else st.error)(
            "Matches the clean report exactly." if same else "Differs from the clean report.")
        st.caption("The comparison with the clean report is evaluation only; the verifier never sees it.")


with demo_tab:
    demo_page()


# ---------------------------------------------------------------- results
def load(name):
    source = ARTIFACTS if st.session_state.get('results_source') == 'Local runs' else ROOT/'results'
    path = source / name
    return json.loads(path.read_text()) if path.exists() else None


LABELS = {"unrepaired": "No repair", "fixed_rules": "Documented rules", "fixed_rules_with_verifier": "Documented rules + verifier",
          "inferring_rules": "Inference rules", "inferring_rules_with_verifier": "Inference rules + verifier"}
SHORT = {"unrepaired": "No repair", "fixed_rules": "Rules", "fixed_rules_with_verifier": "Rules + verifier",
         "inferring_rules": "Inference", "inferring_rules_with_verifier": "Inference + verifier"}

with results_tab:
    st.header("Evaluation results")
    if st.button("▶️ Re-run offline evaluations"):
        with st.spinner("Running pilot, held-out, under-specified and checker controls…"):
            full = load_sample(DATA)
            run_pilot(split_bundle(full, "dev"), ARTIFACTS, "dev")
            run_heldout(split_bundle(full, "test"), ARTIFACTS, "test")
            run_underspecified(split_bundle(full, "test"), ARTIFACTS, "test")
            checker_challenges(full, ARTIFACTS)
        st.success("Done: artifacts/ updated.")
        st.session_state['results_source'] = 'Local runs'

    st.selectbox('Show evaluation evidence', ['Published results', 'Local runs'], key='results_source')
    st.caption('Published results show the saved repository evidence. Local runs show evaluations generated on this computer. The two views are kept separate.')

    for title, name in [("Development pilot", "pilot_results.json"), ("Held-out faults", "heldout_results.json"),
                        ("Under-specified contracts", "underspecified_results.json")]:
        data = load(name)
        split_info = (data or {}).get("data_split")
        split_name = split_info.get("split") if isinstance(split_info, dict) else split_info
        st.subheader(title + (f" ({split_name} split)" if split_name else ""))
        if not data:
            st.info("Not run yet: click the button above.")
            continue
        rows = [{"Method": LABELS.get(k, k),
                 "Correct repairs": f"{s['correct_recoveries']}/{s['repairable_cases']}",
                 "Correct reviews": f"{s['appropriate_reviews']}/{s['review_cases']}",
                 "Unsafe acceptances": s["incorrect_acceptances"],
                 "Mean seconds": round(s["mean_runtime_seconds"], 3)} for k, s in data["summary"].items()]
        st.dataframe(rows, hide_index=True, width="stretch")
        st.bar_chart({SHORT.get(k, k): s["correct_recoveries"] / max(s["repairable_cases"], 1) for k, s in data["summary"].items()},
                     horizontal=True, height=200, x_label="", y_label="Share of repairable cases recovered")

    controls = load("checker_challenges.json")
    if controls:
        st.subheader("Verifier negative controls")
        st.caption(controls.get("status", ""))
        st.dataframe([{"Constructed wrong repair": c["challenge"], "Full verifier": c["full"]["decision"],
                       "Schema-only checks": c["schema_only"]["decision"]} for c in controls["cases"]],
                     hide_index=True, width="stretch")

    quality=load('verifier_quality_results.json')
    if not quality or quality.get('stopped') or quality.get('complete_pools')!=quality.get('expected_pools'):
        quality=load('historical_quality_replay.json')
    if quality:
        st.subheader('Paired candidate and checker study')
        st.caption(quality['status'])
        st.dataframe([{'Checker / N':k,'Cases':s['cases'],'Correct recoveries':s['correct_recoveries'],
            'Correct reviews':s.get('appropriate_reviews','n/a'),'Unsafe acceptances':s['unsafe_acceptances']}
            for k,s in quality['summary'].items()],hide_index=True,width='stretch')

    live=load('live_eval_results.json')
    if live:
        st.subheader('Live Claude comparison')
        st.caption(f"{live.get('completed_cases',0)}/{live.get('expected_cases',0)} completed cases; {live.get('failed_cases',0)} failed cases. Performance counts cover completed cases only. Failed attempts remain in the audit history.")
        if live.get('stopped'):
            st.warning(live['stopped'])
        live_labels={'fixed_rules_with_verifier':'Documented rules + checker',
            'inferring_rules_with_verifier':'Inference rules + checker',
            'agent_alone':'Claude plan alone','agent_with_verifier':'Claude plan + checker',
            'controller':'Retry and checked fallback'}
        rows=[{'Method':live_labels.get(k,k),
               'Correct repairs':f"{s['correct_recoveries']}/{s['repairable_cases']}",
               'Correct reviews':f"{s['appropriate_reviews']}/{s['review_cases']}",
               'Unsafe acceptances':s['incorrect_acceptances']}
              for k,s in live.get('summary',{}).get('all',{}).items()]
        if rows:st.dataframe(rows,hide_index=True,width='stretch')

# ---------------------------------------------------------------- dashboard
with dash_tab:
    from pipelinemedic.dashboard import render
    st.caption("The project's monitoring dashboard, built from artifacts/ (same as `./run_local.sh dashboard`).")
    # A data: URL gives the iframe its own opaque origin, isolated from the app.
    html = base64.b64encode(render(ARTIFACTS).encode()).decode()
    st.iframe(f"data:text/html;base64,{html}", height=1400)
