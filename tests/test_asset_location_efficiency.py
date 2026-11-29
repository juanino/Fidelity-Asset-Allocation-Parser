"""Verify tax-efficiency reporting for account types."""

import re
import tempfile
import unittest
from pathlib import Path

from tests.report_test_utils import pdf_pages, run_report, write_config, write_nicknames


class AssetLocationEfficiencyTests(unittest.TestCase):
    """Exercise efficiency labels in console and PDF reports."""

    def efficiency_pdf_text(self, path, output):
        """Return the account-type efficiency text from a generated PDF."""
        report_name = re.search(r"PDF report successfully generated: (.+\.pdf)", output)
        if report_name is None:
            self.fail("PDF report was not generated")
        pages = pdf_pages(path, report_name.group(1))
        section = next(page for page in pages if b"(Asset Location by Account Type)" in page)
        section = section.split(b"(Asset Location by Account Type)", 1)[1]
        return re.findall(rb"\((.*?)\) Tj", section)

    def test_rounding_efficiency_threshold(self):
        """Classify small nonzero amounts using the displayed precision."""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            write_config(path)
            write_nicknames(path, {
                key: {"name": key, "type": "taxable"}
                for key in ("Tsmall", "Tlarge", "Tnone")
            })
            (path / "input.csv").write_text(
                "Symbol,Description,Account,Domestic Stock,Bonds,Total Value\n"
                "MIX,Example,Tsmall,99.951%,0.049%,$10000\n"
                "MIX,Example,Tlarge,99.949%,0.051%,$10000\n"
                "STOCK,Example,Tnone,100%,--,$10000\n"
                "MIX,Example,Usmall,99.951%,0.049%,$10000\n",
                encoding="utf-8"
            )
            for account, account_type, status, bonds in (
                ("Tsmall", "taxable", "Efficient", "$4.90"),
                ("Tlarge", "taxable", "0.1% Inefficient", "$5.10"),
                ("Tnone", "taxable", "N/A", "$0.00"),
                ("Usmall", "unknown", "Efficient", "$4.90"),
            ):
                with self.subTest(account=account):
                    result, output = run_report(path, ["--account", account])
                    self.assertEqual(result.returncode, 0, result.stderr)
                    section = output.split("Asset Location by Account Type:", 1)[1].split(
                        "Invested vs Not Invested:", 1
                    )[0]
                    self.assertRegex(section, rf"│\s*{account_type}\s*│[^\n]*{re.escape(status)}")
                    text = self.efficiency_pdf_text(path, output)
                    index = text.index(account_type.encode())
                    self.assertEqual(text[index + 2], bonds.encode())
                    self.assertEqual(text[index + 4], status.encode())

    def test_efficiency_by_account_type(self):
        """Check Roth, tax-deferred, taxable and unknown account labels."""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            write_config(path)
            write_nicknames(path, {
                "R1": {"name": "Roth", "type": "roth"},
                "R2": {"name": "Roth stocks", "type": "roth"},
                "D1": {"name": "Deferred", "type": "tax-deferred"},
                "T1": {"name": "Taxable", "type": "taxable"},
            })
            (path / "input.csv").write_text(
                "Symbol,Description,Account,Domestic Stock,Bonds,Short Term,Total Value\n"
                "MIX,Example,R1,80%,20%,--,$100.00\n"
                "MIX,Example,D1,80%,20%,--,$100.00\n"
                "MIX,Example,T1,80%,20%,--,$100.00\n"
                "MIX,Example,U1,80%,20%,--,$100.00\n"
                "STOCK,Example,R2,100%,--,--,$100.00\n"
                "SPAXX,Cash,R1,--,--,100%,$50.00\n",
                encoding="utf-8"
            )
            for args, expected in (
                ([], {"roth": "Efficient", "tax-deferred": "Efficient",
                      "taxable": "20.0% Inefficient", "unknown": "20.0% Inefficient"}),
                (["--account", "R2"], {"roth": "N/A"}),
            ):
                with self.subTest(args=args):
                    result, output = run_report(path, args)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    section = output.split("Asset Location by Account Type:", 1)[1].split(
                        "Invested vs Not Invested:", 1
                    )[0]
                    rows = re.findall(
                        r"│\s*(roth|tax-deferred|taxable|unknown)\s*│[^\n]*?│\s*"
                        r"(Efficient|N/A|[\d.]+% Inefficient)\s*│", section
                    )
                    self.assertEqual(dict(rows), expected)

                    text = self.efficiency_pdf_text(path, output)
                    for account_type, status in expected.items():
                        index = text.index(account_type.encode())
                        self.assertEqual(text[index + 4], status.encode())


if __name__ == "__main__":
    unittest.main()
