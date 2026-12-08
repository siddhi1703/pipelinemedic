"""Local CSV inspection and checked copies; original uploads are never written."""
from __future__ import annotations

import csv
import hashlib
import io
from collections import Counter, defaultdict

MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_ROWS = 200_000
MAX_COLUMNS = 256


class UploadError(ValueError):
    pass


def parse_csv(payload):
    if len(payload) > MAX_FILE_BYTES:
        raise UploadError("Each CSV must be 20 MB or smaller.")
    try:
        text = payload.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise UploadError("Save this file as a UTF-8 CSV, then upload it again.") from exc
    if "\0" in text:
        raise UploadError("The file contains null bytes and cannot be read as a text CSV.")
    try:
        reader = csv.reader(io.StringIO(text, newline=""), strict=True)
        columns = next(reader, None)
        if not columns or any(not c.strip() for c in columns):
            raise UploadError("The CSV needs a header with a name for every column.")
        if len(columns) != len(set(columns)):
            raise UploadError("Column names must be unique; the header contains duplicate names.")
        if len(columns) > MAX_COLUMNS:
            raise UploadError(f"The CSV has more than {MAX_COLUMNS} columns.")
        rows = []
        for values in reader:
            if not values:  # ignore empty physical lines, not records with empty cells
                continue
            if len(values) != len(columns):
                raise UploadError(f"CSV line {reader.line_num} has {len(values)} cells; expected {len(columns)}.")
            rows.append(dict(zip(columns, values)))
            if len(rows) > MAX_ROWS:
                raise UploadError(f"Each file must have at most {MAX_ROWS:,} records.")
    except csv.Error as exc:
        raise UploadError(f"Invalid CSV: {exc}") from exc
    if not rows:
        raise UploadError("The file has column names but no records.")
    return {"columns": columns, "rows": rows, "sha256": hashlib.sha256(payload).hexdigest()}


def inspect_csv(parsed, key_columns=()):
    columns, rows = parsed["columns"], parsed["rows"]
    keys = list(key_columns)
    if len(keys) != len(set(keys)) or any(k not in columns for k in keys):
        raise UploadError("Record ID columns must be distinct columns in this file.")
    counts = Counter(tuple(r[c] for c in columns) for r in rows)
    count_column, suffix = "Copies in file", 2
    while count_column in columns:
        count_column = f"Copies in file ({suffix})"
        suffix += 1
    repeated = [{**dict(zip(columns, values)), count_column: count}
                for values, count in counts.items() if count > 1]
    groups = defaultdict(list)
    missing = 0
    if keys:
        for row in rows:
            identity = tuple(row[c] for c in keys)
            if any(not v.strip() for v in identity):
                missing += 1
            groups[identity].append(row)
    duplicate_groups = [rs for rs in groups.values() if len(rs) > 1]
    conflicts = [rs for rs in duplicate_groups if len({tuple(r[c] for c in columns) for r in rs}) > 1]
    return {
        "row_count": len(rows), "column_count": len(columns), "key_columns": keys,
        "exact_duplicate_rows": sum(n - 1 for n in counts.values()),
        "unique_rows": len(counts), "duplicate_key_groups": len(duplicate_groups),
        "conflicting_key_groups": len(conflicts), "missing_key_rows": missing,
        "repeated_preview": repeated[:50],
        "conflict_preview": [r for group in conflicts[:10] for r in group[:5]][:50],
    }


def verify_copy(original, candidate_rows, key_columns):
    """Check preservation against the user's declared unique record identifiers.

    No model or hidden clean dataset participates. Conflicting values for an ID
    and missing IDs require review, even when some exact repeated rows exist.
    """
    report = inspect_csv(original, key_columns)
    reasons = []
    if not key_columns:
        reasons.append("Choose the columns that uniquely identify a record.")
    if report["missing_key_rows"]:
        reasons.append("Some records have missing IDs.")
    if report["conflicting_key_groups"]:
        reasons.append("The same record ID has different values; source confirmation is needed.")
    if reasons:
        return {"decision": "human_review", "failures": reasons}
    columns = original["columns"]
    if not all(isinstance(r, dict) and set(r) == set(columns) and
               all(isinstance(r[c], str) for c in columns) for r in candidate_rows):
        return {"decision": "reject", "failures": ["Copy changed the column definitions or value types."]}
    expected = {tuple(row[c] for c in columns) for row in original["rows"]}
    actual = Counter(tuple(row[c] for c in columns) for row in candidate_rows)
    if set(actual) != expected or any(n != 1 for n in actual.values()):
        return {"decision": "reject", "failures": ["Copy lost or changed a unique source record, or retained a duplicate."]}
    ids = [tuple(row[c] for c in key_columns) for row in candidate_rows]
    if len(ids) != len(set(ids)):
        return {"decision": "reject", "failures": ["Copy still has repeated record IDs."]}
    return {"decision": "accept", "failures": [], "checks": [
        "Every distinct source record preserved", "All original values unchanged",
        "Record IDs complete and unique", "Only exact repeated copies removed"]}


def checked_copy(parsed, key_columns, *, confirmed=False):
    if not confirmed:
        raise UploadError("Confirm that the selected columns uniquely identify each record before removing repeats.")
    seen, rows = set(), []
    for row in parsed["rows"]:
        signature = tuple(row[c] for c in parsed["columns"])
        if signature not in seen:
            rows.append(dict(row))
            seen.add(signature)
    verdict = verify_copy(parsed, rows, key_columns)
    return {"rows": rows if verdict["decision"] == "accept" else None, "verdict": verdict,
            "removed_rows": len(parsed["rows"]) - len(rows) if verdict["decision"] == "accept" else 0}


def csv_bytes(columns, rows):
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=columns, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue().encode("utf-8")
