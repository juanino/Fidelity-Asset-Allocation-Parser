import base64
import json
import re
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "check_allocation.py"
ANSI = re.compile(r"\x1b\[[0-9;]*m")


class AccountSummaryTests(unittest.TestCase):
    def test_grouped_accounts_in_console_and_pdf(self):
        for args in ([], ["--account", "A123"]):
            with self.subTest(args=args), tempfile.TemporaryDirectory() as directory:
                path = Path(directory)
                (path / "config.json").write_text(json.dumps({
                    "excel_filename": "input.csv", "cash_symbols": ["SPAXX"]
                }), encoding="utf-8")
                (path / "account_nicknames.json").write_text(json.dumps({
                    "nicknames": {
                        "A123": {"name": "First", "type": "taxable"},
                        "B234": {"name": "Second", "type": "taxable"},
                        "C345": {"name": "Third", "type": "roth"},
                    }
                }), encoding="utf-8")
                header = "Symbol,Description,Account,Domestic Stock,Total Value\n"
                rows = "".join(
                    f"FUND,Example,{account},100%,$100.00\n"
                    for account in ["A123", "A123", "B234", "C345", "D456"]
                )
                (path / "input.csv").write_text(header + rows, encoding="utf-8")
                result = subprocess.run(
                    [sys.executable, str(SCRIPT), *args],
                    cwd=path, text=True, capture_output=True, check=False
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                output = ANSI.sub("", result.stdout)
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

                pdf_path, = (path / "reports").glob("*.pdf")
                streams = re.findall(rb"stream\r?\n(.*?)endstream", pdf_path.read_bytes(), re.S)
                pages = [zlib.decompress(base64.a85decode(stream, adobe=True)) for stream in streams]
                account_pages = [page for page in pages if b"(Available Accounts)" in page]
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

    def test_long_account_list_can_span_pdf_pages(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            (path / "config.json").write_text(json.dumps({
                "excel_filename": "input.csv", "cash_symbols": ["SPAXX"]
            }), encoding="utf-8")
            header = "Symbol,Description,Account,Domestic Stock,Total Value\n"
            rows = "".join(
                f"FUND,Example,A{number:04d},100%,$100.00\n"
                for number in range(30)
            )
            (path / "input.csv").write_text(header + rows, encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(SCRIPT)], cwd=path, text=True,
                capture_output=True, check=False
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            pdf_path, = (path / "reports").glob("*.pdf")
            streams = re.findall(rb"stream\r?\n(.*?)endstream", pdf_path.read_bytes(), re.S)
            pages = [zlib.decompress(base64.a85decode(stream, adobe=True)) for stream in streams]
            grouped_pages = [page for page in pages if b"(Accounts by Type)" in page]
            self.assertGreater(len(grouped_pages), 1)
            self.assertIn(b"(A0000)", grouped_pages[0])
            self.assertIn(b"(A0029)", grouped_pages[-1])


if __name__ == "__main__":
    unittest.main()
