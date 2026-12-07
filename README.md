# PipelineMedic

**Bounded, independently‑verified repair of e‑commerce data pipelines.**

PipelineMedic investigates failures in e‑commerce data pipelines (renamed
columns, changed date formats, replayed ingestion batches, and combinations of
these), proposes a *bounded* repair plan, executes it on a sandboxed copy, and
gates every change behind a separate Python verifier so an automated fix can
never silently corrupt valid data.

Team: **Siddhi Sandip Kakani**, **Bernice Mercy Sharon Malaiarasu**.

![tests](https://github.com/siddhi1703/pipelinemedic/actions/workflows/tests.yml/badge.svg)

![A replayed payments batch doubles the payment total; PipelineMedic skips the exact replay and the verifier confirms all seven checks](docs/screenshots/2-repair.jpg)

*A replayed payments batch doubles the reported total without any error.
PipelineMedic skips the exact replay on a copy, and the independent verifier
confirms all seven checks before the repair is accepted.*

## Quick start (offline, about 2 minutes)

```bash
git clone https://github.com/siddhi1703/pipelinemedic.git
cd pipelinemedic
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt

./run_local.sh baseline              # clean report: 5,000 orders, 8.39% late
./run_local.sh demo --fault replay   # break the data, repair it, verify it
./run_local.sh dashboard             # then open artifacts/dashboard.html
```

No API key is needed for this: only the `live-*`, `candidate-experiment` and
`--agent` commands call Claude.

### Web UI

```bash
.venv/bin/pip install -r requirements-ui.txt
.venv/bin/streamlit run app.py       # opens http://localhost:8501
```

- **🔧 Live repair demo:** pick any of the 17 fault families and a repair method
  (documented rules, inference rules, the offline retry/fallback controller,
  or Claude when the `claude` CLI is installed). Then:
  1. Inject the fault and see what broke.
  2. See what the pipeline reports without repair (a crash or a wrong total).
  3. Run the repair and see the plan and each verifier check.
  4. Compare the repaired report with the clean one.
- **📊 Results:** scorecards for the pilot, held‑out and under‑specified suites,
  plus the verifier negative controls. One button re‑runs every offline
  evaluation.
- **🖥️ Monitoring dashboard:** the same dashboard as `./run_local.sh dashboard`,
  embedded.

The UI calls the same functions as the CLI and never edits `data/`.

| Inject a fault: see what broke and the wrong report | Results: documented rules vs. inference on undocumented faults |
|---|---|
| ![Live repair demo after injecting a replayed batch](docs/screenshots/1-fault.jpg) | ![Results tab showing the under-specified contract suite](docs/screenshots/3-results.jpg) |

---

## What works today

- Clean pipeline + reporting over a reproducible 5,000‑order Olist sample,
  split by a salted hash of `order_id` into a **dev split** (3,516 orders) and a
  disjoint **test split** (1,484 orders). Gold for each suite is computed only
  from its own split.
- Fixed‑rule repair controller for rename / date / replay / combined faults.
- **Inference baseline** for under‑specified contracts: infers a column mapping
  or date format only when the data determines it uniquely.
- Bounded, sandboxed executor (raw inputs are never mutated).
- Independent seven‑check verifier (contract amendments, schema, keys, foreign
  keys, record preservation, replay exclusion, report invariants). A plan that
  maps an undocumented column or overrides a stale date format is tested
  against every row: types must fit, the format must read every value, and the
  evidence must determine the claim uniquely, or the plan goes to human review
  with the plan attached as a suggestion.
- Live Claude CLI adapter returning strict‑JSON repair plans.
- 30‑scenario development pilot + hand‑built checker negative controls.
- **24‑scenario held‑out evaluation** on fault families disjoint from the pilot
  (unseen columns, formats, tables, and compositions) — tests generalization.
- **Under‑specified contract suite** (24 scenarios, 6 families): renames and
  date‑format changes the contract does **not** document.
- **Scaled live evaluation** (`live-eval`): Claude on every fault family of all
  three suites, budget‑capped and resumable, compared with both baselines.
- **Retry / fallback controller**: agent → retry with verifier feedback →
  inference rules → documented rules → human review; every step goes to
  `artifacts/events.jsonl`.
- **1‑vs‑N candidate experiment**: the agent draws N proposals and the verifier
  selects among them (it never sees gold).
- **Monitoring dashboard**: a static snapshot (`artifacts/dashboard.html`), or
  served live by `monitor` (rebuilt on every refresh), with runtime alerts on
  escalation rate, agent error rate, p95 latency and spend. Panels: scorecard,
  review queue, outcomes by family, under‑specified and live‑eval results,
  controller events, verifier controls, decision log.
- 54/54 unit tests pass.

Measured results are in the final report, which `make_final_report.py`
renders from the saved `artifacts/` (the PDF itself is not tracked in git).

### Headline results

| Suite (split) | Documented rules + verifier | Inference rules + verifier | Claude + verifier (live) | Wrong acceptances (verified) |
|---|---|---|---|---|
| Pilot (dev) | 24/24 repairs, 6/6 reviews | – | 10/10 cases | 0 |
| Held‑out (test) | 20/20 repairs, 4/4 reviews | – | 12/12 cases | 0 |
| Under‑specified (test) | **0/16** repairs, 0/8 reviews | 16/16 repairs, 8/8 reviews | 12/12 cases | 0 |

Claude **alone** accepted 2 plans that no evidence could confirm (two renamed
decimal columns). Both guesses were right, but a swapped mapping would pass
every type check. With the verifier they went to review with the plan
attached. The live run covered 34 cases and cost $0.99, with a mean latency of
4.9 s.

---

## Requirements

- **Python 3.11+**.
- Only dependency: `duckdb==1.5.6` (`requirements.txt`).
- **Optional:** the `claude` CLI (for the live integration). Everything except
  `live-pilot`, `live-eval`, `candidate-experiment` and `demo --agent` runs
  fully offline without it.
- **Optional:** `reportlab`, only to regenerate the PDF reports.

## Installation

```bash
cd pipelinemedic
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

`run_local.sh` runs `python -m pipelinemedic` with the first interpreter that
can import DuckDB: `$PIPELINEMEDIC_PYTHON` if set, then `.venv/bin/python`,
then `python3` on your `PATH`.

### Data

The 5,000‑order sample used for every result ships in `data/olist_5000/`
(about 2 MB, with `provenance.json` recording the seed and the SHA‑256 of each
source file). It is drawn from the
[Brazilian E‑Commerce Public Dataset by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce),
licensed CC BY‑NC‑SA 4.0. To rebuild it from the full Kaggle CSVs, run
`prepare` (command 0 below).

## Exact commands

```bash
# 0. (only if data/ is missing) rebuild the 5,000-order sample from raw Olist CSVs
./run_local.sh prepare --source /path/to/olist_csvs --size 5000

# 1. Clean baseline — order count, payment total, late-delivery rate (verified)
./run_local.sh baseline

# 2. 30-scenario development pilot (unrepaired / fixed-rules / fixed-rules+verifier)
./run_local.sh evaluate

# 3. Held-out evaluation on 24 UNSEEN fault families (test split by default)
./run_local.sh heldout

# 3b. Under-specified contracts: 24 undocumented faults (test split by default)
./run_local.sh underspecified

# 4. Checker negative controls — full verifier vs. weakened schema-only verifier
./run_local.sh checker-tests

# 5. Live Claude pilot (needs the claude CLI; makes real, budgeted API calls)
./run_local.sh live-pilot --max-cases 4

# 6. 1-vs-N candidate experiment (needs the claude CLI; N real calls per family)
./run_local.sh candidate-experiment --families date rename --n 3

# 6b. Scaled live evaluation: every family of all three suites (needs claude CLI)
./run_local.sh live-eval --variants 2 --max-usd 2    # resumable; stops at the cap

# 6c. One incident through retry + fallback (--offline skips the agent)
./run_local.sh repair --fault undoc_combined --offline

# 7. Monitoring dashboard: static snapshot, or a live local server
./run_local.sh dashboard          # writes artifacts/dashboard.html
./run_local.sh monitor            # http://127.0.0.1:8765/, refreshes every 5 s

# 8. Run the test suite (54 tests; no data/ needed)
.venv/bin/python -m unittest discover -s tests

# 9. Regenerate the PDFs from saved artifacts (needs: .venv/bin/pip install reportlab)
.venv/bin/python make_final_report.py   # final report
.venv/bin/python make_report.py         # progress report
```

Every evaluation command takes `--split dev|test|all`. The defaults are `dev`
for `evaluate`, `candidate-experiment` and `live-pilot`, `test` for `heldout`,
`underspecified` and `repair`, and `all` for `baseline` and `checker-tests`.
`live-eval` runs pilot families on dev and the other suites on test.

### Simple demo

```bash
# Inject a replayed payment batch and repair it with fixed rules
./run_local.sh demo --fault replay

# Same, but ask Claude for the plan (needs the claude CLI)
./run_local.sh demo --fault replay --agent
```

The demo injects a fault, proposes a bounded plan, executes it on a copy, runs
the verifier, and writes `artifacts/demo.json` (plan, decision, metrics,
ingestion ledger). Fault choices: `rename`, `date`, `replay`, `combined`,
`ambiguous`.

## Modules

| File | Responsibility |
|------|----------------|
| `pipelinemedic/data.py` | Reproducible sampling, source contracts and documented column types, dev/test split, CSV I/O, SHA‑256 fingerprints. |
| `pipelinemedic/core.py` | Documented and inference repair rules, plan validation, sandboxed execution, DuckDB reports, and the independent verifier with contract‑amendment checks (`full` and `schema_only`). |
| `pipelinemedic/agent.py` | Claude CLI adapter: sends only headers, contracts, value kinds, date samples and digit‑masked date shapes; enforces a JSON schema; disables tools/hooks/MCP; accepts verifier feedback for retries; records cost & usage. |
| `pipelinemedic/underspecified.py` | Under‑specified contract faults (undocumented renames, stale formats), each labelled *repair* or *review*. |
| `pipelinemedic/controller.py` | Retry / fallback controller and the append‑only event log. |
| `pipelinemedic/scenarios.py` | Controlled fault injection for the development pilot (**not** held‑out). |
| `pipelinemedic/heldout.py` | Held‑out fault families, disjoint from the pilot, for a generalization test. |
| `pipelinemedic/evaluate.py` | Pilot, held‑out and under‑specified runners, gold scoring (isolated from runtime), checker challenges, live pilot, scaled live evaluation, and the 1‑vs‑N candidate experiment. |
| `pipelinemedic/dashboard.py` | Builds the HTML dashboard from `artifacts/*.json` and `events.jsonl`, computes runtime alerts, and serves it live on localhost (read‑only; never an input to the agent or verifier). |
| `pipelinemedic/__main__.py` | CLI: `prepare`, `baseline`, `evaluate`, `heldout`, `underspecified`, `checker-tests`, `live-pilot`, `live-eval`, `candidate-experiment`, `repair`, `demo`, `dashboard`, `monitor`. |
| `tests/test_pipeline.py` | 23 core unit tests. |
| `tests/test_extensions.py` | 8 tests for held‑out faults and the candidate experiment. |
| `tests/test_dashboard.py` | 2 tests for dashboard rendering and script escaping. |
| `tests/test_completion.py` | 21 tests: splits, under‑specified faults and amendment checks, retry/fallback, live‑eval resume and budget, alerts. |
| `make_report.py` | Renders the progress PDF from `artifacts/*.json`. |
| `docs/screenshots/` | Screenshots of the web UI used in this README. |
| `app.py` | Streamlit web UI: live repair demo, results and the embedded dashboard (`tests/ui_smoke.py` checks it headlessly). |
| `make_final_report.py` | Renders the 3‑page final PDF from `artifacts/*.json`. |

### Outputs (`artifacts/`)

`baseline.json` / `baseline.duckdb`, `pilot_results.json`, `heldout_results.json`,
`underspecified_results.json`, `checker_challenges.json`,
`claude_pilot_results.json` + `claude_traces/`, `live_eval_results.json` +
`live_traces/`, `events.jsonl`, `repair.json`, `demo.json`,
`candidate_experiment.json`, `dashboard.html`, and
`evaluation_only/*_reference_metrics_<split>.json` (gold, **never** read by the
runtime agent, controller or verifier).

## Limitations

- The live Claude comparison is **4 smoke cases** and reuses one proposal for
  the paired run — preliminary, not a performance claim. The agent originally
  failed the `date` case: it read the contract's source format as the target
  and returned an empty plan (the verifier rejected it). The system prompt and
  evidence now state the ISO target explicitly; after that fix the agent
  passes 4/4 smoke cases, matching — not beating — the fixed‑rule baseline.
- The **1‑vs‑N candidate experiment** is preliminary. On the `date` fault all N
  samples failed identically, so best‑of‑N did **not** help — the failure was
  systematic, not sampling noise. After the prompt fix, 3/3 `date` and 3/3
  `rename` candidates are accepted and correct (N=3, ~$0.05). The verifier
  accepted zero wrong candidates in either run.
- The 4‑case live pilot and the 1‑vs‑N experiment ran on the full sample before
  the dev/test split existed; `live-eval` supersedes them.
- `live-eval` used 2 variants per family (34 cases): a broad check, not a
  precise estimate, and plans vary from run to run.
- On accuracy the agent **matches** the inference baseline and does not beat
  it. That follows from the design: the verifier only confirms what the
  evidence determines, and a deterministic search can find those repairs too.
  The agent adds value in the review queue: its plans for evidence‑ambiguous
  cases were right 2/2 times.
- A unique, type‑consistent mapping is accepted. If a real column were
  dropped and an unrelated column of the same type appeared, the verifier could
  accept the mapping. Amendments are recorded in every verdict for audit.
- The monitor binds to 127.0.0.1 only, and its alert thresholds are constants in
  `dashboard.py`.
- Ambiguous dates with no documented source format are escalated to human
  review by design — they are not auto‑resolved.

## Safety / ethics

Repairs are limited to three auditable operations on a deep copy; the verifier
must confirm every valid source record and report total is preserved before a
candidate is promoted; ambiguous cases go to a human; the model sees no customer
rows and executes no code; failed live calls are recorded as failures, never
replaced with fabricated successes.

## License

PipelineMedic source code is available under the [MIT License](LICENSE).
The bundled Olist sample remains under CC BY-NC-SA 4.0, separately from the
code. See [the data license](data/olist_5000/LICENSE.md) for attribution and terms.
