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


class AssetLocationEfficiencyTests(unittest.TestCase):
    def test_rounding_efficiency_threshold(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            (path / "config.json").write_text(json.dumps({
                "excel_filename": "input.csv", "cash_symbols": ["SPAXX"]
            }), encoding="utf-8")
            (path / "account_nicknames.json").write_text(json.dumps({
                "nicknames": {
                    key: {"name": key, "type": "taxable"}
                    for key in ("Tsmall", "Tlarge", "Tnone")
                }
            }), encoding="utf-8")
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
                    result = subprocess.run(
                        [sys.executable, str(SCRIPT), "--account", account],
                        cwd=path, text=True, capture_output=True, check=False
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    output = ANSI.sub("", result.stdout)
                    section = output.split("Asset Location by Account Type:", 1)[1].split(
                        "Invested vs Not Invested:", 1
                    )[0]
                    self.assertRegex(section, rf"│\s*{account_type}\s*│[^\n]*{re.escape(status)}")
                    report_name = re.search(r"PDF report successfully generated: (.+\.pdf)", output)
                    self.assertIsNotNone(report_name, result.stderr)
                    pdf = (path / report_name.group(1)).read_bytes()
                    streams = re.findall(rb"stream\r?\n(.*?)endstream", pdf, re.S)
                    pages = [zlib.decompress(base64.a85decode(stream, adobe=True)) for stream in streams]
                    section = next(page for page in pages if b"(Asset Location by Account Type)" in page)
                    section = section.split(b"(Asset Location by Account Type)", 1)[1]
                    text = re.findall(rb"\((.*?)\) Tj", section)
                    index = text.index(account_type.encode())
                    self.assertEqual(text[index + 2], bonds.encode())
                    self.assertEqual(text[index + 4], status.encode())

    def test_efficiency_by_account_type(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            (path / "config.json").write_text(json.dumps({
                "excel_filename": "input.csv", "cash_symbols": ["SPAXX"]
            }), encoding="utf-8")
            (path / "account_nicknames.json").write_text(json.dumps({
                "nicknames": {
                    "R1": {"name": "Roth", "type": "roth"},
                    "R2": {"name": "Roth stocks", "type": "roth"},
                    "D1": {"name": "Deferred", "type": "tax-deferred"},
                    "T1": {"name": "Taxable", "type": "taxable"},
                }
            }), encoding="utf-8")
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
                    result = subprocess.run(
                        [sys.executable, str(SCRIPT), *args],
                        cwd=path, text=True, capture_output=True, check=False
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    output = ANSI.sub("", result.stdout)
                    section = output.split("Asset Location by Account Type:", 1)[1].split(
                        "Invested vs Not Invested:", 1
                    )[0]
                    rows = re.findall(
                        r"│\s*(roth|tax-deferred|taxable|unknown)\s*│[^\n]*?│\s*"
                        r"(Efficient|N/A|[\d.]+% Inefficient)\s*│", section
                    )
                    self.assertEqual(dict(rows), expected)

                    report_name = re.search(r"PDF report successfully generated: (.+\.pdf)", output)
                    self.assertIsNotNone(report_name, result.stderr)
                    pdf = (path / report_name.group(1)).read_bytes()
                    streams = re.findall(rb"stream\r?\n(.*?)endstream", pdf, re.S)
                    pages = [zlib.decompress(base64.a85decode(stream, adobe=True)) for stream in streams]
                    section = next(page for page in pages if b"(Asset Location by Account Type)" in page)
                    section = section.split(b"(Asset Location by Account Type)", 1)[1]
                    text = re.findall(rb"\((.*?)\) Tj", section)
                    for account_type, status in expected.items():
                        index = text.index(account_type.encode())
                        self.assertEqual(text[index + 4], status.encode())


if __name__ == "__main__":
    unittest.main()
