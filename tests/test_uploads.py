import copy
import unittest
from unittest.mock import patch

from pipelinemedic.uploads import UploadError, checked_copy, csv_bytes, inspect_csv, parse_csv, verify_copy

PAYMENTS = b"order_id,payment_sequential,payment_value\na,1,10.00\na,2,10.00\na,1,10.00\n"
KEYS = ["order_id", "payment_sequential"]


class UploadTests(unittest.TestCase):
    def test_multiple_payments_are_valid_and_only_exact_copies_are_flagged(self):
        parsed = parse_csv(PAYMENTS)
        report = inspect_csv(parsed, KEYS)
        self.assertEqual(report["row_count"], 3)
        self.assertEqual(report["exact_duplicate_rows"], 1)
        self.assertEqual(report["duplicate_key_groups"], 1)
        self.assertEqual(report["conflicting_key_groups"], 0)
        result = checked_copy(parsed, KEYS, confirmed=True)
        self.assertEqual(result["verdict"]["decision"], "accept")
        self.assertEqual([r["payment_sequential"] for r in result["rows"]], ["1", "2"])
        self.assertEqual(len(parsed["rows"]), 3)  # original upload unchanged

    def test_conflicting_records_require_review_even_with_exact_duplicates(self):
        parsed = parse_csv(PAYMENTS + b"a,1,99.00\n")
        report = inspect_csv(parsed, KEYS)
        self.assertEqual(report["conflicting_key_groups"], 1)
        result = checked_copy(parsed, KEYS, confirmed=True)
        self.assertEqual(result["verdict"]["decision"], "human_review")
        self.assertIsNone(result["rows"])
        self.assertEqual(result["removed_rows"], 0)

    def test_missing_record_ids_block_copy(self):
        parsed = parse_csv(b"id,value\n,10\n,10\n")
        self.assertEqual(inspect_csv(parsed, ["id"])["missing_key_rows"], 2)
        self.assertEqual(checked_copy(parsed, ["id"], confirmed=True)["verdict"]["decision"], "human_review")

    def test_key_choice_and_confirmation_are_required(self):
        parsed = parse_csv(PAYMENTS)
        with self.assertRaises(UploadError):
            checked_copy(parsed, KEYS)
        self.assertEqual(checked_copy(parsed, [], confirmed=True)["verdict"]["decision"], "human_review")
        with self.assertRaises(UploadError):
            inspect_csv(parsed, ["missing_id"])

    def test_verifier_rejects_lost_changed_added_and_retained_duplicate_records(self):
        parsed = parse_csv(PAYMENTS)
        rows = checked_copy(parsed, KEYS, confirmed=True)["rows"]
        altered = copy.deepcopy(rows)
        altered[0]["payment_value"] = "100.00"
        for candidate in [rows[:1], altered, rows + [rows[0]], rows + [{**rows[0], "order_id": "unknown"}], [None]]:
            with self.subTest(candidate=candidate):
                self.assertEqual(verify_copy(parsed, candidate, KEYS)["decision"], "reject")

    def test_bom_quoted_values_and_csv_export_preserve_strings(self):
        parsed = parse_csv('\ufeffid,note\n001,"a,b"\n002,"line1\nline2"\n'.encode())
        self.assertEqual(parsed["rows"][0], {"id": "001", "note": "a,b"})
        exported = parse_csv(csv_bytes(parsed["columns"], parsed["rows"]))
        self.assertEqual(exported["rows"], parsed["rows"])

    def test_repeated_preview_preserves_columns_named_like_the_count(self):
        for header in ['id,value', 'id,Copies in file', 'id,Copies in file,Copies in file (2)']:
            with self.subTest(header=header):
                columns = header.split(',')
                values = ['a'] + [f'original-{i}' for i in range(1, len(columns))]
                line = ','.join(values)
                parsed = parse_csv(f'{header}\n{line}\n{line}\n'.encode())
                report = inspect_csv(parsed, ['id'])
                preview = report['repeated_preview'][0]
                for column, value in zip(columns, values):
                    self.assertEqual(preview[column], value)
                extra_columns = set(preview) - set(columns)
                self.assertEqual(len(extra_columns), 1)
                count_column = extra_columns.pop()
                self.assertEqual(preview[count_column], 2)
                result = checked_copy(parsed, ['id'], confirmed=True)
                exported = parse_csv(csv_bytes(columns, result['rows']))
                self.assertEqual(exported['rows'], [dict(zip(columns, values))])

    def test_invalid_headers_rows_and_encoding_have_clear_errors(self):
        for payload in [b"", b"id,id\n1,2\n", b"id,\n1,2\n", b"id,value\n1\n", b"id,value\n1,2,3\n", b"id\n", b"id\n\xff\n", b"id\n\0\n", b'id\n"unterminated']:
            with self.subTest(payload=payload), self.assertRaises(UploadError):
                parse_csv(payload)

    def test_file_and_record_limits_are_enforced(self):
        with patch("pipelinemedic.uploads.MAX_FILE_BYTES", 2), self.assertRaises(UploadError):
            parse_csv(PAYMENTS)
        with patch("pipelinemedic.uploads.MAX_ROWS", 2), self.assertRaises(UploadError):
            parse_csv(PAYMENTS)
