# PipelineMedic demo and submission guide

The default demo uses the bundled public Olist sample and makes no model calls.
Run commands from the repository root. Python 3.11+ is required.

## Setup

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt -r requirements-ui.txt
```

## Five-minute demonstration

For a demonstration with actual file inputs, start the Streamlit app and open
**Upload & check files**:

1. Expand **Try an example first**, download the ZIP, and unzip it.
2. Upload its three CSV files and click **Check uploaded files**.
3. The payment file contains one exact repeated row. Review its record ID
   columns, confirm that repeated copies are accidental, and click **Create
   checked copy**. Download the checked CSV if wanted.
4. Click **Build checked ecommerce report**. The independent checker must
   accept it before report metrics and the JSON download appear.

Use your own CSVs in the same way. A single file supports duplicate checks;
the full report requires all three Olist tables with their documented columns.
Conflicting or missing record IDs require source confirmation. Uploaded files
are never overwritten. The default mode makes no model calls.

To demonstrate the optional AI path, use the public example files, enable
**Use Claude**, and inspect **Exact application request sent to Claude**.
Confirm both data sharing and account usage coverage before building the report.
The request contains schema and aggregate format evidence, without raw cells;
column names and metadata can still be sensitive. Changed inputs require a new
review. One click permits one model request, with no automatic AI retry. Show
the displayed plan source: an accepted offline fallback is not an AI success.
The independent checker must accept either source before metrics are shown.

The original controlled-fault demonstration remains under **Live repair demo**:

1. Establish the clean report.

   ```bash
   ./run_local.sh baseline
   ```

   Expected: 5,000 orders, payment total `804051.47`, and 408 late deliveries
   out of 4,864 eligible delivered orders. Late delivery excludes orders
   without a delivered status or valid actual and estimated dates.

2. Show an exact replay and its repair.

   ```bash
   ./run_local.sh demo --fault replay
   ```

   Expected: the unrepaired payment batch is duplicated. Excluding the exact
   replay returns the total to `804051.47`. The checked repair is accepted.
   Explain that multiple legitimate payments for an order remain in the data.
   Replay detection uses table, batch identifier and payload hash together.

3. Show why a plausible repair sometimes needs review.

   ```bash
   ./run_local.sh repair --fault undoc_combined --offline
   ```

   Expected: `human_review`. The source contract does not confirm the new
   column meanings. The system keeps the original data and records its reasons.
   This command defaults to the test split, so its totals need not match the
   full-sample baseline. Review is a separate outcome from successful recovery.

4. Open the interface.

   ```bash
   .venv/bin/streamlit run app.py
   ```

   Use Live repair demo for repair examples, and Results for the published
   measurements. A fresh clone loads `results/` when local `artifacts/` files
   are absent. Choose **Published results** or **Local runs** explicitly. Keep historical model replay
   separate from newly generated model outputs when presenting the results.

## Tests and independent evidence

```bash
.venv/bin/python scripts/run_checks.py --ui
.venv/bin/python scripts/verify_results.py --allow-historical
.venv/bin/python scripts/replay_historical.py --archive results/historical_traces --output artifacts/replayed
```

The test runner records actual execution. Evidence validation checks file
hashes and experiment labels. Historical replay reconstructs original model
inputs and verifies their hashes before executing the saved plans. It needs
no login. It does not measure a new model's performance.

## Presentation

The final presentation has six slides in total, including the title, and is saved
in the connected Slides viewer as **PipelineMedic Presentation — Reviewed**.
It contains speaker notes explaining
each result. Download a PowerPoint copy using the viewer's export control.
Its measurements come from the published result JSON files. The older
[build_presentation.mjs](build_presentation.mjs) retains the earlier ten-slide
layout for reference; it is not the six-slide submission deck.

Saved presentation page: `page_6404d5498c6c81918dad6fc4c820fe1e`.

The six slides cover the problem, dataset, method and architecture, verification,
results, and findings with future work. Source references appear in the notes
and in the [four-page report](PipelineMedic_Final_Report.pdf).

## Live-model evaluation and reproduction

Fresh evidence and historical replays are stored separately. The twelve-pool
paired study has 36 attempted draws, including one timeout. All four settings
recover eight cases and appropriately review four; three draws show no gain
over one on these pools. This does not establish an agent advantage over rules.
The broader comparison and the public CSV integration check have their own
result files. Earlier authentication failures remain historical evidence.

The live cohort attempted 34 scenarios: 33 completed and one timed out without
a retry. The comparison table covers those 33 completed cases; the timeout is
retained separately. Both public CSV upload checks passed, including a headless
dashboard run with a real Claude response. Only browser file selection was
simulated. The actual controls detected the repeated payment, required both
confirmations, sent the reviewed metadata, and showed the independently verified
report: three orders and R$ 639.31. This is a functional check on public example
records, not a new independent benchmark. Routine CI tests use mocked responses.

After `claude auth login` succeeds and usage coverage and execution permission
are confirmed:

```bash
.venv/bin/python scripts/run_research.py --allow-model-calls --max-usd 3 --variants 2 --output artifacts/new_live_run
.venv/bin/python scripts/check_live_upload.py --allow-model-calls --covered-usage --output artifacts/new_live_run
.venv/bin/python scripts/check_live_upload_ui.py --allow-model-calls --covered-usage --output artifacts/new_live_run
.venv/bin/python scripts/publish_results.py --model-source artifacts/new_live_run
.venv/bin/python scripts/verify_results.py
.venv/bin/python scripts/replay_published_candidates.py
.venv/bin/python make_final_report.py
```

The shared ledger reserves estimated usage before each request. The configured
budget may stop a run before completion. Authentication errors stop immediately.
Run the commands sequentially, with a new output directory for changed inputs
or prompts. Review actual outcomes before publishing. Refresh the presentation
from those same result files. Never replace failures with assumed success.

## Submission checklist

- Submit `docs/PipelineMedic_Final_Report.pdf` as the final report, keeping its
  limitations and failure counts intact.
- Export the saved six-slide deck from the viewer for presentation.
- Include the repository URL: https://github.com/siddhi1703/pipelinemedic.
- Verify that the team names and shared contributions are accurate.
- Retain all failures, review outcomes and evidence labels when describing results.

Both team members shared implementation, testing, analysis and writing equally.
