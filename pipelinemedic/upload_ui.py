"""Local upload checks, with an explicitly approved Claude proposal option."""
from __future__ import annotations

import copy
import io
import json
import zipfile
import uuid
from pathlib import Path

import streamlit as st

from .controller import repair
from .data import FILES, KEYS, fingerprint
from .uploads import UploadError, checked_copy, csv_bytes, inspect_csv, parse_csv

KINDS = {"General CSV": None, "Orders": "orders", "Order items": "items", "Payments": "payments"}
UPLOAD_LEDGER_DIR = Path(__file__).resolve().parent.parent / "artifacts/upload_budgets"


def detect_kind(name, columns):
    name = name.lower()
    if "payment_sequential" in columns or "payment" in name:
        return "Payments"
    if "order_item_id" in columns or "item" in name:
        return "Order items"
    if "order_status" in columns or "orders" in name:
        return "Orders"
    return "General CSV"


def example_zip(bundle):
    ids = {r["order_id"] for r in bundle["batches"][0]["rows"][:3]}
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        for batch in bundle["batches"]:
            table = batch["table"]
            rows = [dict(r) for r in batch["rows"] if r["order_id"] in ids]
            if table == "payments":
                rows.append(dict(rows[0]))
            archive.writestr(FILES[table], csv_bytes(bundle["contracts"][table]["columns"], rows))
        archive.writestr("README.txt", "Upload the three CSVs together. Payments includes one exact repeated row.\nRecord IDs: orders=order_id; items=order_id+order_item_id; payments=order_id+payment_sequential.\nSource: Olist, https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce\nData license: CC BY-NC-SA 4.0, https://creativecommons.org/licenses/by-nc-sa/4.0/\nThis example selects three orders and adds one repeated payment for testing.\n")
    return output.getvalue()


def render_upload_page(source_bundle):
    st.header("Upload your files and check for duplicates")
    st.write("Upload CSV files to inspect repeated rows and record IDs. Your original files stay unchanged.")
    st.caption("Duplicate checks run locally. Claude is optional for the three-file pipeline, with a request preview before sending. UTF-8 CSV, up to 20 MB per file and 40 MB in total.")
    with st.expander("Try an example first"):
        st.write("Download and unzip these three small Olist CSVs. The payment file contains one repeated row.")
        st.download_button("Download example CSVs", example_zip(source_bundle), "PipelineMedic_example.zip", "application/zip", key="upload_example")
    files = st.file_uploader("Choose CSV files", type=["csv"], accept_multiple_files=True, max_upload_size=20, key="upload_files")
    if not files:
        st.info("Choose a CSV above. You can check one file, or upload orders, items and payments together for an ecommerce report.")
        return
    if len(files) > 10 or sum(f.size if hasattr(f, "size") else len(f.getvalue()) for f in files) > 40 * 1024 * 1024:
        st.error("Upload at most 10 files and 40 MB in total.")
        return
    entries = []
    for index, file in enumerate(files):
        st.subheader(file.name)
        try:
            parsed = parse_csv(file.getvalue())
        except UploadError as exc:
            st.error(str(exc))
            continue
        token = f"{index}_{parsed['sha256'][:12]}"
        guessed = detect_kind(file.name, parsed["columns"])
        kind = st.selectbox("File type", list(KINDS), index=list(KINDS).index(guessed), key=f"upload_kind_{token}")
        table = KINDS[kind]
        default_keys = [k for k in KEYS.get(table, []) if k in parsed["columns"]]
        keys = st.multiselect("Columns that uniquely identify a record", parsed["columns"], default=default_keys,
                              key=f"upload_keys_{token}_{kind}", help="Choose a record identifier such as transaction_id. For Olist payments, use order_id AND payment_sequential. One order can have several legitimate payments.")
        st.caption(f"{len(parsed['rows']):,} rows, {len(parsed['columns'])} columns. Preview shows up to 10 rows.")
        st.dataframe(parsed["rows"][:10], hide_index=True, width="stretch")
        entries.append({"name": file.name, "parsed": parsed, "keys": keys, "table": table, "token": token})
    if len(entries) != len(files):
        st.warning("Fix the file errors above before checking this upload.")
        return
    identity = fingerprint([(e["name"], e["parsed"]["sha256"], e["keys"], e["table"]) for e in entries])
    if st.button("Check uploaded files", key="upload_check", type="primary"):
        st.session_state["upload_checked"] = identity
        st.session_state["upload_copies"] = {}
        st.session_state.pop("upload_pipeline", None)
    if st.session_state.get("upload_checked") != identity:
        st.info("Click Check uploaded files to see the results for this selection.")
        return
    identical = {}
    for entry in entries:
        identical.setdefault(entry["parsed"]["sha256"], []).append(entry["name"])
    for names in identical.values():
        if len(names) > 1:
            st.warning("Identical file contents: " + ", ".join(names) + ". Matching contents alone do not prove that separate batches are accidental replays.")
    reports = {}
    for entry in entries:
        token, parsed, keys = entry["token"], entry["parsed"], entry["keys"]
        report = inspect_csv(parsed, keys)
        reports[token] = report
        st.subheader("Check results: " + entry["name"])
        cols = st.columns(4)
        for col, label, value in zip(cols, ["Rows", "Exact repeated copies", "Repeated ID groups", "Conflicting ID groups"],
                                     [report["row_count"], report["exact_duplicate_rows"], report["duplicate_key_groups"] if keys else "Not checked", report["conflicting_key_groups"] if keys else "Not checked"]):
            col.metric(label, value)
        if report["repeated_preview"]:
            st.warning(f"Found {report['exact_duplicate_rows']} extra exact copy/copies of rows.")
            st.dataframe(report["repeated_preview"], hide_index=True, width="stretch")
        if report["conflicting_key_groups"]:
            st.error("Human review needed: the same record ID has different values. The app will not choose which value is correct.")
            st.dataframe(report["conflict_preview"], hide_index=True, width="stretch")
        if report["missing_key_rows"]:
            st.error(f"{report['missing_key_rows']} record(s) have missing IDs. Fill or confirm them before making a checked copy.")
        if not keys:
            prefix = "No exact repeated rows found. " if not report["exact_duplicate_rows"] else "Exact row repetition was checked. "
            st.info(prefix + "Choose record ID columns to also check conflicting records and create a verified copy.")
        elif not report["exact_duplicate_rows"] and not report["duplicate_key_groups"] and not report["missing_key_rows"]:
            st.success("No duplicate rows or record IDs found in this file.")
        if report["exact_duplicate_rows"] and keys and not report["conflicting_key_groups"] and not report["missing_key_rows"]:
            confirmed = st.checkbox("I confirm these columns uniquely identify a record and repeated copies are accidental", key=f"upload_confirm_{identity}_{token}")
            if not confirmed:
                st.session_state.get("upload_copies", {}).pop(token, None)
                st.session_state.pop("upload_pipeline", None)
            if st.button("Create checked copy", key=f"upload_copy_{token}", disabled=not confirmed):
                result = checked_copy(parsed, keys, confirmed=confirmed)
                st.session_state["upload_copies"][token] = result
                st.session_state.pop("upload_pipeline", None)
        result = st.session_state.get("upload_copies", {}).get(token)
        if result and result["verdict"]["decision"] == "accept":
            st.success(f"Copy checks passed. Removed {result['removed_rows']} exact repeated copy/copies; every distinct record and value is preserved.")
            with st.expander("Copy verification checks"):
                for check in result["verdict"]["checks"]:
                    st.write(check)
            st.download_button("Download checked CSV", csv_bytes(parsed["columns"], result["rows"]),
                               f"checked_{Path(entry['name']).name}", "text/csv", key=f"upload_download_{token}")
    _uploaded_report(entries, reports, identity, source_bundle)


def _uploaded_report(entries, reports, identity, source_bundle):
    mapped = {}
    for entry in entries:
        if entry["table"]:
            mapped.setdefault(entry["table"], []).append(entry)
    st.divider()
    st.subheader("Olist ecommerce pipeline report")
    st.caption("This report expects the documented Olist columns. Use the example download to try the complete flow.")
    if set(mapped) != set(KEYS) or any(len(es) != 1 for es in mapped.values()):
        st.info("For an ecommerce report, upload exactly one Orders, one Order items and one Payments CSV. Single files can still be checked and downloaded above.")
        return
    tables = {}
    for table, matches in mapped.items():
        entry = matches[0]
        report = reports[entry["token"]]
        missing = sorted(set(source_bundle["contracts"][table]["columns"]) - set(entry["parsed"]["columns"]))
        if missing:
            st.warning(f"Human review needed: {table} is missing documented columns: {', '.join(missing)}. Confirm column meanings before running the report.")
            return
        if set(entry["keys"]) != set(KEYS[table]):
            st.warning(f"Use the documented record ID columns for {table}: {', '.join(KEYS[table])}.")
            return
        result = st.session_state.get("upload_copies", {}).get(entry["token"])
        verified_copy = result and result["verdict"]["decision"] == "accept"
        if report["missing_key_rows"] or report["conflicting_key_groups"] or (report["exact_duplicate_rows"] and not verified_copy):
            st.warning("Resolve conflicting/missing IDs and create checked copies of repeated rows before running the ecommerce report.")
            return
        tables[table] = result["rows"] if verified_copy else entry["parsed"]["rows"]
    bundle = {"contracts": copy.deepcopy(source_bundle["contracts"]),
              "batches": [{"table": t, "batch_id": f"uploaded-{t}", "rows": rows} for t, rows in tables.items()]}
    use_claude = st.checkbox("Use Claude CLI for the repair proposal", key="upload_use_claude")
    reviewed_request, approved = None, True
    if use_claude:
        from .agent import prepare_request
        reviewed_request = prepare_request(bundle)
        request_id = fingerprint(reviewed_request)
        st.caption("This sends schema names, types, masked shapes, format-check results and hashes to Anthropic. Raw CSV cell values are omitted. Metadata can still be sensitive; review it below.")
        with st.expander("Exact application request sent to Claude", expanded=True):
            st.json({"model": reviewed_request["model"], "system_prompt": reviewed_request["system_prompt"], "prompt": reviewed_request["prompt"]})
        consent = st.checkbox("I reviewed this request and allow sending this metadata to Claude", key=f"upload_consent_{request_id}")
        covered = st.checkbox("My account or organization covers this Claude Code usage", key="upload_usage_covered")
        st.caption("One reviewed request per click, with no automatic AI retry. The session has a $3 estimated-usage limit; this is not a purchase or billing guarantee.")
        approved = consent and covered
    run_identity = fingerprint([identity, use_claude, reviewed_request])
    if st.button("Build checked ecommerce report", key="upload_run_pipeline", disabled=not approved):
        with st.spinner("Running the pipeline and independent checks on a copy…"):
            if use_claude:
                from .uploaded_agent import repair_uploaded
                from .core import PipelineError
                session_id = st.session_state.setdefault("upload_budget_id", uuid.uuid4().hex)
                ledger = UPLOAD_LEDGER_DIR / f"{session_id}.json"
                try:
                    result = repair_uploaded(bundle, reviewed_request, ledger, consent=consent, usage_covered=covered)
                except PipelineError as exc:
                    st.error(str(exc))
                    return
            else:
                result = repair(bundle, case="uploaded-csvs", proposer=None, backoff=0)
        st.session_state["upload_pipeline"] = (run_identity, result)
    saved = st.session_state.get("upload_pipeline")
    if not saved or saved[0] != run_identity:
        return
    result = saved[1]
    st.caption(f"Plan source: {result['source']}" + (f". Session estimated usage: ${result['accounted_session_usd']:.3f}" if "accounted_session_usd" in result else ". Offline rules; no Claude call."))
    if result["decision"] != "accept":
        st.warning("Human review needed. The uploaded files did not produce a verified report.")
        for reason in result["reasons"]:
            st.write(reason)
        return
    st.success("Uploaded pipeline report accepted by the independent checker.")
    metrics = result["run"]["outcome"]["metrics"]
    st.dataframe([{"Metric": k.replace("_", " ").title(), "Value": ("Not available" if v is None else f"{v:.2%}") if k == "late_delivery_rate" else str(v)} for k, v in metrics.items()], hide_index=True, width="stretch")
    st.caption("Late delivery uses delivered orders with valid actual and estimated dates. Report checks use uploaded source evidence, not the bundled clean dataset.")
    with st.expander("Pipeline repair and verification details"):
        st.json({"plan": result["plan"], "verifier": result["run"]["verdict"], "source": result["source"]})
    st.download_button("Download report JSON", json.dumps(metrics, indent=2), "PipelineMedic_uploaded_report.json", "application/json", key="upload_report_download")
