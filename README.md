# PipelineMedic

PipelineMedic repairs a bounded set of ecommerce pipeline faults on a copy of
Olist CSV data. A controller proposes a plan, Python executes approved
operations, and an independent verifier checks the evidence before accepting
it. Unsupported interpretations go to human review.

**Team:** Siddhi Sandip Kakani and Bernice Mercy Sharon Malaiarasu.

![tests](https://github.com/siddhi1703/pipelinemedic/actions/workflows/tests.yml/badge.svg)

## Submission files

- [Final report](docs/PipelineMedic_Final_Report.pdf), four pages, black and white.
- [Demo and presentation guide](docs/DEMO.md).
- [Published measurement evidence](results/) and its [integrity manifest](results/manifest.json).
- Presentation details are linked in the demo guide.

The report identifies the provenance of every model result. Archived model plans
remain **historical replays**, separate from the new Claude CLI experiments.
Failed calls remain in the evidence rather than being replaced by assumed plans.

## Quick start without a model login

```bash
git clone https://github.com/siddhi1703/pipelinemedic.git
cd pipelinemedic
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
./run_local.sh baseline
./run_local.sh demo --fault replay
./run_local.sh repair --fault undoc_combined --offline
./run_local.sh dashboard
```

The clean full-sample report contains 5,000 orders, recorded payments of
R$ 804,051.47, and 408 late deliveries among 4,864 eligible delivered orders
(8.39%). Replaying a complete payment batch doubles the uncorrected total;
exact batch replay exclusion restores it while keeping legitimate multiple
payments for one order.

For the web interface:

```bash
.venv/bin/pip install -r requirements-ui.txt
.venv/bin/streamlit run app.py
```

The UI uses the same executor and verifier as the CLI. It can display the
published result files immediately; select **Local runs** to inspect new local
evaluations. Published and local views stay separate. Raw CSVs
are not modified by repair attempts.

### Upload your own CSVs

The first tab, **Upload & check files**, accepts UTF-8 CSVs. It reports exact
repeated rows, repeated record IDs, conflicting values for the same ID, and
missing IDs within each file. Identical uploaded files are also flagged.
Choose the columns that identify one record; Olist payments use both
`order_id` and `payment_sequential`, preserving legitimate multiple payments.

After you confirm the record identifiers and accidental repeats, the app can
create a checked CSV copy for download. Its separate checks require every
distinct source record and value to remain unchanged, with complete, unique
IDs. Conflicting values or missing IDs require review. It never overwrites the
upload or automatically discards records based only on matching values.

Upload one orders, one items, and one payments CSV in the documented Olist
format to run the repair controller and independent verifier
on the uploaded data. The bundled clean sample is not used as a reference for
that decision. Other CSV formats support duplicate inspection and checked-copy
downloads, but need a confirmed source schema for the full ecommerce report.

The tab includes an example ZIP with three small CSVs and one repeated payment.
Duplicate inspection and the default report mode make no Claude calls. The
optional **Use Claude** mode previews the exact application request and requires
confirmation of data sharing and account usage coverage. It sends column names,
source contracts, counts, hashes, masked date shapes and locally computed format
checks, rather than raw cells. Column names and metadata may still be sensitive.
Changed data invalidates the reviewed request. Each click allows one request;
Python independently verifies the result and may use a checked offline fallback.
The UI shows which source produced the accepted plan.

Claude runs in an empty temporary directory with tools, hooks, MCP, project
settings and session persistence disabled. CLI authentication and service
metadata are outside the application-request preview. The session ledger records
budget metadata and enforces a $3 estimated limit, with $0.10 reserved per call;
these estimates are not a billing guarantee. No purchase is made by the app.
Uploaded rows stay in the current app session and are not saved to project files
or audit logs. Limits:
20 MB / 200,000 records per file, 10 files / 40 MB in total, 256 columns.

## Implemented system

- Reproducible Olist sample, source contracts, batch hashes and order-level split.
- Documented-rule and inference-proposal baselines.
- Claude CLI JSON adapter with tools, hooks and MCP disabled.
- Three approved operations: `rename_column`, `parse_date`,
  `skip_replayed_batches`; a 20-operation plan limit and execution on copies.
- Independent checks of contracts, schema, keys, relationships, source records,
  replay exclusion and report invariants.
- Retry/fallback controller, audit events, static dashboard and local monitor.
- Saved candidate pools reused across full/schema-only checkers and N=1/N=3.
- Persisted per-request reservations, fail-fast authentication handling, and
  retained failed-call history.
- Unit tests, UI smoke tests and GitHub Actions on Python 3.11 and 3.12.

### Verification policy

A documented source alias may justify a rename. An **undocumented rename
requires human review even if only one type-compatible mapping exists**. A
numeric column might be unrelated to the missing payment field. Types and
names alone do not prove meaning.

A stale date format may be amended only when the documented format fails and
all values have a single interpretation within the declared search. An
ambiguous date or mixed formats require review. Exact replay exclusion requires
matching table, batch identifier and payload hash. Changed contents under a
reused identifier require review.

## Measured offline results

| Suite | Checked controller | Correct recovery | Appropriate review | Unsafe acceptance |
|---|---|---|---|---|
| Development pilot | Documented rules | 24/24 | 6/6 | 0 |
| Other fault variations | Documented rules | 20/20 | 4/4 | 0 |
| Under-specified contracts | Documented rules | 0/4 | 0/20 | 0 |
| Under-specified contracts | Inference proposals | 4/4 | 20/20 | 0 |

These are 78 synthetic scenarios on real records. Development orders (3,516)
and test orders (1,484) do not overlap. The test partition has been revisited
during development, so the results are exploratory engineering measurements,
not an untouched external benchmark.

Under-specified cases now contain four repairable date cases and 20
review-required cases. This corrects the earlier policy that incorrectly
treated a unique type match as proof of column meaning. Review is not counted
as successful repair.

### Model evidence and candidate study

The repository retains four genuine archived Claude traces and two pools of
three archived proposals. Their original input observations are reconstructed
and their SHA-256 evidence hashes verified before replay. The historical date
proposal still fails; it is not replaced by an unverified success claim.

In the historical same-pool comparison, N=1 and N=3 each recover one of two
cases under both checkers. This small result demonstrates **no improvement**
from more candidates. Separate hand-constructed negative controls show that
the full checker rejects three corrupt outputs while schema-only checks accept
all three. These controls do not estimate how often an agent produces them.

The new paired study covers six families and two variants on the test split:
12 pools with three attempted draws each. One of 36 draws timed out; the failed
slot remains rejected. All four settings produced 8/8 correct repairs, 4/4
appropriate reviews and zero unsafe acceptances. More draws and the full checker
showed no outcome improvement on these particular model pools. The broader live
comparison is recorded separately in `live_eval_results.json` when complete.

The new live cohort attempted all 34 scenarios: 33 returned usable plans and
one timed out. Among those 33 completed cases, Claude alone, Claude plus the
checker, the retry/fallback controller and inference rules each achieved 20
correct repairs and 13 appropriate reviews, with no unsafe acceptances.
Documented rules achieved 18 repairs and four appropriate reviews on that same
subset. These are completed-case counts; the separate timeout remains a failure,
not a review or repair.

The public CSV backend and dashboard live checks also passed. The dashboard
detected one repeated payment, verified its removal, displayed the request
preview, required both confirmations, called the real Claude CLI and accepted
the date repair only after independent verification. Three orders reported
R$ 639.31 with no changed valid records. The headless UI harness simulates file
selection only; it does not simulate model responses. See
[the live dashboard record](results/upload_ui_smoke.json). These functional
checks reuse public sample records and are separate from the research benchmark.
Routine UI regressions still use mocked responses to avoid model calls in CI.

### Metric definitions

- **Correct recovery:** accepted records and reports match the independent clean reference.
- **Appropriate review:** an evidence-insufficient case is escalated.
- **Wrong-data acceptance:** an accepted output differs from the reference.
- **Unsupported acceptance:** a review-required interpretation is approved,
  even if its guess happens to match the reference.
- **Unsafe acceptance:** the union of the previous two events. The legacy JSON
  field `incorrect_acceptance` retains this union for compatibility.
- `valid_record_changes` is a symmetric record-multiset difference: replacing
  one record counts a removal and an addition.

## Reproduce and validate

```bash
# Executed unit tests and optional UI checks, with an actual test-results record
.venv/bin/python scripts/run_checks.py --ui

# Offline data and fault suites
./run_local.sh baseline
./run_local.sh evaluate
./run_local.sh heldout
./run_local.sh underspecified
./run_local.sh checker-tests

# Verify and replay the published historical plans; makes no model calls
.venv/bin/python scripts/replay_historical.py
.venv/bin/python scripts/verify_results.py --allow-historical

# Regenerate the PDF from published evidence
.venv/bin/pip install -r requirements-report.txt
.venv/bin/python make_final_report.py --allow-historical
```

`results/test_results.json` records actual executed tests and UI outcomes.
The report does not equate test discovery with test success.

For a **new live run**, first authenticate with `claude auth login` and confirm
your account's usage coverage and authorization, then:

```bash
.venv/bin/python scripts/run_research.py --allow-model-calls --max-usd 3 --variants 2 --output artifacts/new_live_run
# After research finishes, exercise the same backend used by the upload UI
.venv/bin/python scripts/check_live_upload.py --allow-model-calls --covered-usage --output artifacts/new_live_run
.venv/bin/python scripts/check_live_upload_ui.py --allow-model-calls --covered-usage --output artifacts/new_live_run
.venv/bin/python scripts/publish_results.py --model-source artifacts/new_live_run
.venv/bin/python scripts/verify_results.py
.venv/bin/python make_final_report.py
```

Both experiments and the upload smoke check share the selected live-run
directory's `requests_budget.json`. Run them sequentially. Each request reserves
its configured maximum before invocation. Unknown-cost failures retain that
reservation. Reported overruns stop further requests. Costs are estimates, not
a provider billing guarantee. Authentication failures stop immediately and are
recorded as preflight failures rather than model outputs. Re-running preserves
history and reuses completed pools; different inputs/prompts require a new
output directory.

To replay a complete **fresh** published study with no model access:

```bash
./run_local.sh verifier-study --cached-only --output-dir results
# Recompute in a temporary directory and compare with the published outcomes
.venv/bin/python scripts/replay_published_candidates.py
```

That command refuses missing pools. Use the historical replay command for the
currently published historical evidence.

## Data and dependencies

The 5,000-order sample is included under `data/olist_5000/`, with sample seed
and source hashes in `provenance.json`. Source: [Brazilian E-Commerce Public
Dataset by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce).
Use `./run_local.sh prepare --source /path/to/olist_csvs --size 5000` to rebuild.

Python 3.11+ and DuckDB are required. Streamlit and ReportLab are optional for
the UI and report generator. A Claude login is required only for new model
requests. Dependencies are listed in `requirements*.txt`.

## Limitations and ethical considerations

The prototype handles a bounded fault set and a finite date-format search.
Incorrect source contracts can still lead to incorrect decisions. Synthetic
faults and small candidate pools do not establish production reliability or
an accuracy advantage for the agent. Ambiguous interpretations need a person
with source knowledge. Repair operations use copies, decisions are audited,
and model requests omit customer rows and identifiers.

Both team members shared implementation, testing, analysis and writing equally.

## License

PipelineMedic source code is available under the [MIT License](LICENSE).
The bundled Olist sample remains under CC BY-NC-SA 4.0, separately from the
code. See [the data license](data/olist_5000/LICENSE.md) for attribution and terms.
