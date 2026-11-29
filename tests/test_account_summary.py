"""Verify grouped account summaries in console and PDF reports."""

import re
import tempfile
import unittest
from pathlib import Path

from tests.report_test_utils import pdf_pages, run_report, write_config, write_nicknames


class AccountSummaryTests(unittest.TestCase):
    """Exercise account grouping and PDF pagination."""

    def assert_grouped_pdf(self, path):
        """Check grouped account names and counts on the account page."""
        account_pages = [page for page in pdf_pages(path) if b"(Available Accounts)" in page]
        self.assertEqual(len(account_pages), 1)
        page = account_pages[0]
        self.assertIn(b"(Accounts by Type)", page)
        summary_pdf = page.split(b"(Accounts by Type)", 1)[1]
        text = re.findall(rb"\((.*?)\) Tj", summary_pdf)
        expected = [
            b"Type", b"Account", b"Count",
            b"roth", b"1", b"Third \\(C345\\) [roth]",
            b"taxable", b"2", b"First \\(A123\\) [taxable]",
            b"Second \\(B234\\) [taxable]", b"unknown", b"1", b"D456",
            b"TOTAL", b"4",
        ]
        remaining = iter(text)
        for item in expected:
            self.assertIn(item, remaining)
        for name in (b"First \\(A123\\) [taxable]", b"Second \\(B234\\) [taxable]",
                     b"Third \\(C345\\) [roth]", b"D456"):
            self.assertEqual(text.count(name), 2)

    def test_grouped_accounts_in_console_and_pdf(self):
        """Count and display each account once per type, even when filtered."""
        for args in ([], ["--account", "A123"]):
            with self.subTest(args=args), tempfile.TemporaryDirectory() as directory:
                path = Path(directory)
                write_config(path)
                write_nicknames(path, {
                    "A123": {"name": "First", "type": "taxable"},
                    "B234": {"name": "Second", "type": "taxable"},
                    "C345": {"name": "Third", "type": "roth"},
                })
                header = "Symbol,Description,Account,Domestic Stock,Total Value\n"
                rows = "".join(
                    f"FUND,Example,{account},100%,$100.00\n"
                    for account in ["A123", "A123", "B234", "C345", "D456"]
                )
                (path / "input.csv").write_text(header + rows, encoding="utf-8")
                result, output = run_report(path, args)
                self.assertEqual(result.returncode, 0, result.stderr)
                summary = output.split("Accounts by Type:", 1)[1].split(
                    "Asset Location (Tax Efficiency Planning):", 1
                )[0]
                rows = re.findall(r"│\s*([^│]*?)\s*│\s*([^│]*?)\s*│\s*([^│]*?)\s*│", summary)
                self.assertEqual(rows, [
                    ("roth", "", "1"),
                    ("", "Third (C345)", ""),
                    ("taxable", "", "2"),
                    ("", "First (A123)", ""),
                    ("", "Second (B234)", ""),
                    ("unknown", "", "1"),
                    ("", "D456", ""),
                    ("TOTAL", "", "4"),
                ])

                self.assert_grouped_pdf(path)

    def test_long_account_list_can_span_pdf_pages(self):
        """Allow long account lists to continue across PDF pages."""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            write_config(path)
            header = "Symbol,Description,Account,Domestic Stock,Total Value\n"
            rows = "".join(
                f"FUND,Example,A{number:04d},100%,$100.00\n"
                for number in range(30)
            )
            (path / "input.csv").write_text(header + rows, encoding="utf-8")
            result, _ = run_report(path)
            self.assertEqual(result.returncode, 0, result.stderr)
            grouped_pages = [page for page in pdf_pages(path) if b"(Accounts by Type)" in page]
            self.assertGreater(len(grouped_pages), 1)
            self.assertIn(b"(A0000)", grouped_pages[0])
            self.assertIn(b"(A0029)", grouped_pages[-1])

    def test_cash_tables_use_account_display_name(self):
        """Show the configured account name in both cash tables."""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            write_config(path)
            write_nicknames(path, {"R123": {"name": "Wallet", "type": "taxable"}})
            (path / "input.csv").write_text(
                "Symbol,Description,Account,Domestic Stock,Short Term,Total Value\n"
                "STOCK,Example,R123,100%,--,$100.00\n"
                "SPAXX,Cash,R123,--,100%,$50.00\n",
                encoding="utf-8"
            )
            result, _ = run_report(path)
            self.assertEqual(result.returncode, 0, result.stderr)
            cash_page = next(page for page in pdf_pages(path) if b"(Cash Analysis)" in page)
            self.assertEqual(cash_page.count(b"Wallet \\(R123\\) [taxable]"), 2)


if __name__ == "__main__":
    unittest.main()
