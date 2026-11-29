"""Verify account matching in CSV and legacy Excel reports."""

import tempfile
import unittest
from pathlib import Path

import pandas as pd

from tests.report_test_utils import run_report as execute_report, write_config, write_nicknames


class AccountMatchingTests(unittest.TestCase):
    """Exercise account matching and filtering using synthetic data."""

    def run_report(self, accounts, nicknames, *args):
        """Create a CSV fixture and run the report."""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            write_config(path)
            write_nicknames(path, nicknames)
            header = "Symbol,Description,Account,Domestic Stock,Foreign Stock,Bonds,Short Term,Other,Preferred,Convertible,Total Value\n"
            rows = "".join(
                f"FUND,Example,{account},100%,--,--,--,--,--,--,$100.00\n"
                for account in accounts
            )
            (path / "input.csv").write_text(header + rows, encoding="utf-8")
            result, output = execute_report(path, args)
            return result.returncode, output, result.stderr

    def test_masked_nicknames_and_types_match_full_csv_accounts(self):
        """Resolve masked and exact nicknames and account types."""
        code, output, error = self.run_report(
            ["X123407826", "00004398", "A11111111"],
            {
                "*****07826": {"name": "Brokerage", "type": "taxable"},
                "*4398": {"name": "Retirement", "type": "roth"},
                "A11111111": "Exact",
            },
        )
        self.assertEqual(code, 0, error)
        self.assertIn("Brokerage (X123407826)", output)
        self.assertIn("Retirement (4398)", output)
        self.assertIn("Exact (A11111111)", output)
        self.assertIn("taxable", output)
        self.assertIn("roth", output)

    def test_masked_and_numeric_account_filter_match_csv_suffix(self):
        """Accept both masked and numeric suffixes for account filters."""
        for account_filter in ("*****07826", "07826"):
            with self.subTest(account_filter=account_filter):
                code, output, error = self.run_report(
                    ["X123407826", "A11111111"], {}, "--account", account_filter
                )
                self.assertEqual(code, 0, error)
                self.assertIn("$100.00", output)
                self.assertNotIn("$200.00", output)
                self.assertIn("PDF report successfully generated", output)

    def test_ambiguous_masked_nickname_is_rejected(self):
        """Reject a nickname that matches multiple accounts."""
        code, _, error = self.run_report(
            ["X123407826", "Y999907826"], {"*****07826": "Brokerage"}
        )
        self.assertNotEqual(code, 0)
        self.assertIn("ambiguous", error.lower())

    def test_ambiguous_account_filter_is_rejected(self):
        """Reject an account filter that matches multiple accounts."""
        code, _, error = self.run_report(
            ["X123407826", "Y999907826"], {}, "--account", "07826"
        )
        self.assertNotEqual(code, 0)
        self.assertIn("ambiguous", error.lower())

    def test_conflicting_nickname_entries_are_rejected(self):
        """Reject multiple nickname entries for one account."""
        code, _, error = self.run_report(
            ["X123407826"], {"*****07826": "One", "X123407826": "Two"}
        )
        self.assertNotEqual(code, 0)
        self.assertIn("multiple", error.lower())

    def test_masked_suffix_preserves_leading_zero(self):
        """Distinguish a suffix's leading zero from other digits."""
        code, output, error = self.run_report(
            ["X123407826", "Y123497826"], {"*****07826": "Match"}
        )
        self.assertEqual(code, 0, error)
        self.assertIn("Match (X123407826)", output)
        self.assertNotIn("Match (Y123497826)", output)

    def test_unknown_account_filter_is_reported(self):
        """Report an account filter with no match."""
        code, _, error = self.run_report(["X123407826"], {}, "--account", "9999")
        self.assertNotEqual(code, 0)
        self.assertIn("not found", error.lower())

    def test_numeric_csv_accounts_preserve_leading_zeroes(self):
        """Read all-numeric account IDs without losing leading zeroes."""
        code, output, error = self.run_report(
            ["00123456", "00998765"], {"*****3456": "First"}, "--account", "00123456"
        )
        self.assertEqual(code, 0, error)
        self.assertIn("First (123456)", output)
        self.assertNotIn("$200.00", output)

    def test_legacy_excel_account_matching_is_unchanged(self):
        """Preserve masked account matching for legacy Excel files."""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            write_config(path, "input.xlsx")
            write_nicknames(path, {"*****07826": {"name": "Legacy", "type": "roth"}})
            pd.DataFrame([
                ["As of date", None, None, None],
                ["Symbol", "Description", "Account", "Domestic Stock"],
                ["FUND", "Example", "*****07826", 100],
            ]).to_excel(path / "input.xlsx", index=False, header=False)
            result, output = execute_report(path, ["--account", "07826"])
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Legacy (7826)", output)
            self.assertIn("roth", output)


if __name__ == "__main__":
    unittest.main()
