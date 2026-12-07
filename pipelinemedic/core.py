"""Execution never reads evaluation answers. Verification uses only source evidence."""
from __future__ import annotations
import copy
import itertools
import json
import re
from collections import Counter
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
import duckdb
from .data import DATE_COLUMNS, ISO, KEYS, TYPES, fingerprint, write_csv

class PipelineError(ValueError):
    pass

def _strict_date(value, fmt):
    if not value:
        return ""
    parsed = datetime.strptime(value, fmt)
    # strptime accepts some non-padded input. ISO canonicalization is intentional.
    return parsed.strftime(ISO)

# Candidate source formats the inference baseline and the verifier both consider
# when a contract's documented format is missing or stale. Day/month orderings
# are all included on purpose, so ambiguity is detected rather than guessed away.
DATE_CANDIDATES = [f"{d}{t}" for sep in ["-", "/", "."]
                   for d in [f"%Y{sep}%m{sep}%d", f"%d{sep}%m{sep}%Y", f"%m{sep}%d{sep}%Y"]
                   for t in [" %H:%M:%S", "T%H:%M:%S"]]

_TYPE_PATTERNS = {"integer": re.compile(r"-?\d+"), "decimal": re.compile(r"-?\d+(\.\d+)?"),
                  "timestamp": re.compile(r"[\dT:/.\- ]*\d[\dT:/.\- ]*")}

def type_ok(kind, value):
    if kind == "text":
        return True
    if kind == "timestamp" and value == "":
        return True
    return bool(_TYPE_PATTERNS[kind].fullmatch(value or ""))

def _table_rows(bundle, table):
    return [r for b in bundle["batches"] if b["table"] == table for r in b["rows"]]

def _present_columns(bundle, table):
    return list(dict.fromkeys(c for b in bundle["batches"] if b["table"] == table for r in b["rows"][:1] for c in r))

def _source_of(row, col, aliases):
    if col in row:
        return col
    hits = [a for a, target in aliases.items() if target == col and a in row]
    return hits[0] if len(hits) == 1 else None

def _column_values(bundle, table, col, aliases):
    values = []
    for r in _table_rows(bundle, table):
        src = _source_of(r, col, aliases)
        if src is None:
            return None
        values.append(r[src])
    return values

def _parses(values, fmt):
    try:
        return tuple(datetime.strptime(v, fmt).strftime(ISO) if v else "" for v in values)
    except ValueError:
        return None

def date_interpretations(values):
    """Map each distinct reading of the values to the candidate formats giving it."""
    readings = {}
    for fmt in DATE_CANDIDATES:
        parsed = _parses(values, fmt)
        if parsed is not None:
            readings.setdefault(parsed, []).append(fmt)
    return list(readings.values())

def unmapped_and_missing(bundle, table, aliases):
    """Columns present but not in the contract, and contract columns with no source."""
    contract = bundle["contracts"][table]
    present = _present_columns(bundle, table)
    mapped = {a for a, target in aliases.items() if a in present and target not in present}
    unmapped = [c for c in present if c not in contract["columns"] and c not in mapped]
    rows0 = {c: None for c in present}
    missing = [c for c in contract["columns"] if _source_of(rows0, c, aliases) is None]
    return unmapped, missing

def consistent_mappings(bundle, table, unmapped, missing):
    """Every injective mapping missing -> unmapped whose values all fit the documented types."""
    rows = _table_rows(bundle, table)
    fits = {(u, m): all(type_ok(TYPES.get(table, {}).get(m, "text"), r.get(u, "")) for r in rows)
            for u in unmapped for m in missing}
    return [dict(zip(missing, perm)) for perm in itertools.permutations(unmapped, len(missing))
            if all(fits[(u, m)] for m, u in zip(missing, perm))]

def _replay_ops(bundle):
    seen, replay = {}, False
    for b in bundle["batches"]:
        key = (b["table"], b["batch_id"])
        digest = fingerprint(b["rows"])
        if key in seen:
            if seen[key] != digest:
                return None, "Same batch ID has conflicting payloads"
            replay = True
        seen[key] = digest
    return ([{"op": "skip_replayed_batches"}] if replay else []), None

def _review(reason):
    return {"operations": [], "human_review": True, "reason": reason}

def fixed_plan(bundle):
    """A strong deterministic baseline with the same documented evidence as the AI."""
    ops = []
    for t, contract in bundle["contracts"].items():
        present = set(_present_columns(bundle, t))
        for source, target in contract["aliases"].items():
            if source in present and target not in present:
                ops.append({"op": "rename_column", "table": t, "source": source, "target": target})
        for col, fmt in contract["date_formats"].items():
            if fmt is None:
                return _review(f"No trusted format for {col}")
            if fmt != ISO:
                ops.append({"op": "parse_date", "table": t, "column": col, "format": fmt})
    replay, conflict = _replay_ops(bundle)
    if conflict:
        return _review(conflict)
    return {"operations": ops + replay, "human_review": False, "reason": "Follow documented aliases, formats, and batch identities"}

def infer_plan(bundle):
    """Deterministic inference baseline for under-specified contracts.

    Uses documented aliases and formats first. Where the contract is silent or
    stale it infers only what the data determines uniquely: a column mapping
    that is the single type-consistent pairing, and a date format that is the
    single reading of every value among DATE_CANDIDATES. Anything else is
    escalated. It never uses column names to guess meaning.
    """
    ops = []
    for t, contract in bundle["contracts"].items():
        aliases = dict(contract["aliases"])
        present = set(_present_columns(bundle, t))
        for source, target in contract["aliases"].items():
            if source in present and target not in present:
                ops.append({"op": "rename_column", "table": t, "source": source, "target": target})
        unmapped, missing = unmapped_and_missing(bundle, t, aliases)
        if missing:
            options = consistent_mappings(bundle, t, unmapped, missing)
            if len(options) != 1:
                return _review(f"{t}: {len(options)} type-consistent mappings for {missing}; names alone cannot decide")
            for target, source in options[0].items():
                ops.append({"op": "rename_column", "table": t, "source": source, "target": target})
                aliases[source] = target
        for col, fmt in contract["date_formats"].items():
            values = _column_values(bundle, t, col, aliases)
            if values is None:
                return _review(f"{t}.{col} has no source column")
            if fmt is not None and _parses(values, fmt) is not None:
                chosen = fmt
            else:
                readings = date_interpretations(values)
                if len(readings) != 1:
                    return _review(f"{t}.{col}: {len(readings)} readings of the dates fit the data")
                chosen = ISO if ISO in readings[0] else readings[0][0]
            if chosen != ISO:
                ops.append({"op": "parse_date", "table": t, "column": col, "format": chosen})
    replay, conflict = _replay_ops(bundle)
    if conflict:
        return _review(conflict)
    return {"operations": ops + replay, "human_review": False, "reason": "Documented contract, plus mappings and formats the data determines uniquely"}

def validate_plan(plan):
    if not isinstance(plan, dict) or not isinstance(plan.get("operations"), list) or type(plan.get("human_review")) is not bool:
        raise PipelineError("Invalid repair plan schema")
    if len(plan["operations"]) > 20:
        raise PipelineError("Operation budget exceeded")
    for op in plan["operations"]:
        if not isinstance(op, dict):
            raise PipelineError("Each operation must be a JSON object")
        kind = op.get("op")
        if not isinstance(kind, str) or kind not in {"rename_column", "parse_date", "skip_replayed_batches"}:
            raise PipelineError("Operation is not approved")
        table = op.get("table")
        if kind != "skip_replayed_batches" and (not isinstance(table, str) or table not in KEYS):
            raise PipelineError("Unknown table")
        if op["op"] == "rename_column" and not all(isinstance(op.get(k), str) and op[k] for k in ("source", "target")):
            raise PipelineError("rename_column needs non-empty string source and target")
        if op["op"] == "parse_date":
            if op.get("column") not in DATE_COLUMNS[op["table"]]:
                raise PipelineError("Only declared date fields may be parsed")
            if not isinstance(op.get("format"), str) or not op["format"]:
                raise PipelineError("parse_date needs a non-empty string format")
    return plan

def execute(bundle, plan, db_path=None):
    """Apply bounded operations to a deep copy, then construct reports in DuckDB."""
    started = perf_counter()
    validate_plan(plan)
    if plan["human_review"]:
        return {"status": "human_review", "reason": plan.get("reason", "Evidence needed"), "seconds": perf_counter()-started}
    working = copy.deepcopy(bundle)
    for op in plan["operations"]:
        if op["op"] == "skip_replayed_batches":
            continue
        for b in working["batches"]:
            if b["table"] != op["table"]:
                continue
            for row in b["rows"]:
                if op["op"] == "rename_column":
                    src, dst = op.get("source"), op.get("target")
                    if src not in row or dst in row:
                        raise PipelineError("Column mapping missing or collides with an existing field")
                    row[dst] = row.pop(src)
                else:
                    col = op["column"]
                    if col not in row:
                        raise PipelineError("Date column missing")
                    row[col] = _strict_date(row[col], op["format"])
    tables = {t: [] for t in KEYS}
    skip = any(op["op"] == "skip_replayed_batches" for op in plan["operations"])
    seen, ledger = {}, []
    for b in working["batches"]:
        key = (b["table"], b["batch_id"])
        digest = fingerprint(b["rows"])
        if skip and key in seen:
            if seen[key] != digest:
                raise PipelineError("Batch ID reused with different contents; human review required")
            ledger.append({"table": key[0], "batch_id": key[1], "decision": "skipped_exact_replay", "sha256": digest})
            continue
        seen[key] = digest
        tables[b["table"]].extend(b["rows"])
        ledger.append({"table": key[0], "batch_id": key[1], "decision": "ingested", "sha256": digest})
    for t, rows in tables.items():
        expected = set(bundle["contracts"][t]["columns"])
        for row in rows:
            if not expected.issubset(row):
                raise PipelineError(f"Missing required {t} columns: {sorted(expected-set(row))}")
            for c in DATE_COLUMNS[t]:
                if row[c]:
                    _strict_date(row[c], ISO)
            numeric = ["price", "freight_value"] if t == "items" else ["payment_value"] if t == "payments" else []
            for c in numeric:
                try:
                    if not Decimal(row[c]).is_finite() or Decimal(row[c]) < 0:
                        raise PipelineError(f"Invalid {t}.{c}")
                except InvalidOperation as e:
                    raise PipelineError(f"Invalid number in {t}.{c}") from e
    metrics = make_reports(tables, db_path)
    return {"status": "candidate", "tables": tables, "metrics": metrics, "ledger": ledger, "plan": copy.deepcopy(plan), "seconds": perf_counter()-started}

def make_reports(tables, db_path=None):
    if db_path:
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="pipelinemedic_") as tmp:
        con = duckdb.connect(str(db_path) if db_path else ":memory:")
        try:
            for t in KEYS:
                path = Path(tmp) / f"{t}.csv"
                write_csv(path, tables[t])
                con.execute(f"CREATE OR REPLACE TABLE {t} AS SELECT * FROM read_csv(?, all_varchar=true)", [str(path)])
            con.execute("""CREATE OR REPLACE TABLE order_report AS
                WITH i AS (SELECT order_id, sum(CAST(price AS DECIMAL(18,2))) AS item_total FROM items GROUP BY order_id),
                p AS (SELECT order_id, sum(CAST(payment_value AS DECIMAL(18,2))) AS payment_total FROM payments GROUP BY order_id)
                SELECT o.*, coalesce(i.item_total,0) AS item_total, coalesce(p.payment_total,0) AS payment_total
                FROM orders o LEFT JOIN i USING(order_id) LEFT JOIN p USING(order_id)""")
            count, total = con.execute("SELECT count(*), sum(payment_total) FROM order_report").fetchone()
            eligible, late = con.execute("""SELECT count(*), count(*) FILTER (WHERE CAST(order_delivered_customer_date AS TIMESTAMP) > CAST(order_estimated_delivery_date AS TIMESTAMP))
                FROM orders WHERE order_status='delivered' AND order_delivered_customer_date <> '' AND order_estimated_delivery_date <> ''""").fetchone()
            return {"order_count": count, "payment_total": str(total or Decimal("0.00")), "eligible_delivered_orders": eligible, "late_delivered_orders": late, "late_delivery_rate": late/eligible if eligible else None}
        finally:
            con.close()

def _evidence_rows(bundle):
    """Independent source projection. No agent plan or hidden gold is an input.

    Date values are checked against the declared source format; replay exclusion
    is justified by both batch identity and exact payload fingerprint.
    """
    expected = {t: [] for t in KEYS}
    seen = {}
    for b in bundle["batches"]:
        t = b["table"]
        contract = bundle["contracts"][t]
        key = (t, b["batch_id"])
        digest = fingerprint(b["rows"])
        if key in seen:
            if seen[key] != digest:
                return None, "Conflicting payloads share a batch ID"
            continue
        seen[key] = digest
        for raw in b["rows"]:
            projected = {}
            for col in contract["columns"]:
                sources = ([col] if col in raw else []) + [a for a, target in contract["aliases"].items() if target == col and a in raw]
                if len(sources) != 1:
                    return None, f"Missing or conflicting source mapping for {t}.{col}"
                value = raw[sources[0]]
                if col in DATE_COLUMNS[t] and value:
                    fmt = contract["date_formats"].get(col)
                    if fmt is None:
                        return None, f"No trusted date interpretation for {t}.{col}"
                    try:
                        value = datetime.strptime(value, fmt).strftime(ISO)
                    except ValueError:
                        return None, f"Date violates the source contract: {t}.{col}"
                projected[col] = value
            expected[t].append(projected)
    return expected, None

def amend_contracts(bundle, plan):
    """Check a plan's interpretation against trusted source evidence.

    A plan may rename a column the contract never documented, or parse a date
    with a format other than the documented one (only when the documented one
    demonstrably fails on the data). Each such claim is checked here without
    gold. Types can disprove a rename but cannot establish its meaning: every
    undocumented rename requires review, even if there is only one type match.
    A replacement date format must read every value with a unique reading.
    Returns (amended bundle, amendments, failures, review_reason).
    """
    contracts = copy.deepcopy(bundle["contracts"])
    amendments, failures, review = [], [], None
    ops = (plan or {}).get("operations", [])
    renamed = {}
    for op in ops:
        if op.get("op") != "rename_column":
            continue
        t, src, dst = op["table"], op.get("source"), op.get("target")
        c = contracts[t]
        if c["aliases"].get(src) == dst:
            continue
        if dst not in c["columns"] or src in c["columns"] or src in c["aliases"]:
            failures.append(f"{t}: rename {src}->{dst} conflicts with the contract")
            continue
        c["aliases"][src] = dst
        renamed.setdefault(t, {})[dst] = src
        amendments.append({"kind": "alias", "table": t, "source": src, "target": dst})
    for t, claimed in renamed.items():
        documented = bundle["contracts"][t]["aliases"]
        unmapped, missing = unmapped_and_missing(bundle, t, documented)
        options = consistent_mappings(bundle, t, unmapped, missing)
        relevant = [o for o in options if all(o.get(m) == u for m, u in claimed.items())]
        if not relevant:
            failures.append(f"{t}: values of {sorted(claimed.values())} do not fit the documented types of {sorted(claimed)}")
        else:
            review = review or (
                f"{t}: undocumented mapping {claimed} requires trusted source evidence; "
                f"{len(options)} type-consistent mapping(s) do not establish column meaning")
    for op in ops:
        if op.get("op") != "parse_date":
            continue
        t, col, fmt = op["table"], op["column"], op.get("format")
        c = contracts[t]
        documented = c["date_formats"].get(col)
        if documented == fmt or documented is None:
            continue  # documented, or untrusted: _evidence_rows escalates the latter
        values = _column_values(bundle, t, col, c["aliases"])
        if values is None:
            continue  # the coverage check reports the missing source
        if _parses(values, documented) is not None:
            failures.append(f"{t}.{col}: data matches the documented format; reinterpreting it with {fmt} is not allowed")
            continue
        if _parses(values, fmt) is None:
            failures.append(f"{t}.{col}: proposed format {fmt} does not read every value")
            continue
        readings = date_interpretations(values)
        if len(readings) > 1:
            review = review or f"{t}.{col}: {len(readings)} readings of the dates fit the data; {fmt} cannot be confirmed"
        c["date_formats"][col] = fmt
        amendments.append({"kind": "date_format", "table": t, "column": col, "documented": documented, "format": fmt})
    return {**bundle, "contracts": contracts}, amendments, failures, review

def _bag(rows, columns):
    return Counter(tuple(r.get(c, "<MISSING>") for c in columns) for r in rows)

def verify(bundle, outcome, mode="full"):
    """Full checks or deliberately weak schema-only checks for an ablation."""
    if outcome.get("status") != "candidate":
        return {"decision": "human_review", "failures": [outcome.get("reason", "No candidate")]}
    tables = outcome["tables"]
    failures = []
    for t, contract in bundle["contracts"].items():
        if any(not set(contract["columns"]).issubset(r) for r in tables[t]):
            failures.append(f"{t}: schema mismatch")
    if mode == "schema_only":
        return {"decision": "reject" if failures else "accept", "failures": failures}
    if mode != "full":
        raise ValueError("Unknown verification mode")
    bundle, amendments, amend_failures, review = amend_contracts(bundle, outcome.get("plan"))
    if amend_failures:
        return {"decision": "reject", "failures": amend_failures, "amendments": amendments}
    if review:
        return {"decision": "human_review", "failures": [review], "amendments": amendments, "suggested_plan": outcome.get("plan")}
    expected, uncertain = _evidence_rows(bundle)
    if uncertain:
        return {"decision": "human_review", "failures": [uncertain], "amendments": amendments}
    order_ids = {r["order_id"] for r in tables["orders"]}
    for t, contract in bundle["contracts"].items():
        keys = [tuple(r.get(c) for c in KEYS[t]) for r in tables[t]]
        if len(keys) != len(set(keys)):
            failures.append(f"{t}: duplicate natural keys")
        if t != "orders" and any(r.get("order_id") not in order_ids for r in tables[t]):
            failures.append(f"{t}: orphan order reference")
        if _bag(tables[t], contract["columns"]) != _bag(expected[t], contract["columns"]):
            failures.append(f"{t}: source record coverage or values changed")
    # Independently recompute aggregate invariants without DuckDB or agent outputs.
    expected_total = sum((Decimal(r["payment_value"]) for r in expected["payments"]), Decimal(0))
    if Decimal(outcome["metrics"]["payment_total"]) != expected_total:
        failures.append("payment total does not match source evidence")
    eligible = [r for r in expected["orders"] if r["order_status"] == "delivered" and r["order_delivered_customer_date"] and r["order_estimated_delivery_date"]]
    late = sum(r["order_delivered_customer_date"] > r["order_estimated_delivery_date"] for r in eligible)
    if outcome["metrics"]["order_count"] != len(expected["orders"]) or outcome["metrics"]["eligible_delivered_orders"] != len(eligible) or outcome["metrics"]["late_delivered_orders"] != late:
        failures.append("report counts violate source evidence")
    return {"decision": "reject" if failures else "accept", "failures": failures, "amendments": amendments,
            "checks": ["contract_amendments", "schema", "natural_keys", "foreign_keys", "source_coverage_and_values", "replay_exclusion", "report_invariants"]}

def attempt(bundle, plan, checker=True, mode="full", db_path=None):
    start = perf_counter()
    try:
        result = execute(bundle, plan)
        verdict = verify(bundle, result, mode) if checker else {"decision": "human_review" if result["status"] == "human_review" else "accept", "failures": []}
        if db_path and verdict["decision"] == "accept":
            # Only a verified candidate can be promoted through the checked path.
            make_reports(result["tables"], db_path)
        return {"outcome": result, "verdict": verdict, "seconds": perf_counter()-start}
    except (ValueError, KeyError, TypeError, duckdb.Error) as e:
        return {"outcome": {"status": "error", "reason": str(e)}, "verdict": {"decision": "reject", "failures": [str(e)]}, "seconds": perf_counter()-start}
