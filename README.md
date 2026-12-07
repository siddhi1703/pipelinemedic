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
are **historical replays**, not fresh model calls. An expired OAuth session
blocked the attempted new live study; authentication failures are not reported
as model-performance results.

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
published result files immediately; new local runs take precedence. Raw CSVs
are not modified by repair attempts.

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

The broader paired-study implementation covers six families and two variants
on the test split (12 pools, three proposals each). Fresh execution remains
pending. It does not substitute mocks or generated
numbers for live results.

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
.venv/bin/python scripts/run_research.py --allow-model-calls --max-usd 3 --variants 2
.venv/bin/python scripts/publish_results.py
.venv/bin/python scripts/verify_results.py
.venv/bin/python make_final_report.py
```

Both experiments share `artifacts/requests_budget.json`. Each request reserves
its configured maximum before invocation. Unknown-cost failures retain that
reservation. Reported overruns stop further requests. Costs are estimates, not
a provider billing guarantee. Authentication failures stop immediately and are
recorded as preflight failures rather than model outputs. Re-running preserves
history and reuses completed pools; different inputs/prompts require a new
output directory.

To replay a complete **fresh** published study with no model access:

```bash
./run_local.sh verifier-study --cached-only --output-dir results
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
