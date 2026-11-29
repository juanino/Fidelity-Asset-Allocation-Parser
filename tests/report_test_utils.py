"""Helpers for running reports against temporary test data."""

import base64
import json
import re
import subprocess
import sys
import zlib
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "check_allocation.py"
ANSI = re.compile(r"\x1b\[[0-9;]*m")


def write_config(path, filename="input.csv"):
    """Write configuration for a synthetic input file."""
    (path / "config.json").write_text(json.dumps({
        "excel_filename": filename, "cash_symbols": ["SPAXX"]
    }), encoding="utf-8")


def write_nicknames(path, nicknames):
    """Write synthetic account nicknames."""
    (path / "account_nicknames.json").write_text(
        json.dumps({"nicknames": nicknames}), encoding="utf-8"
    )


def run_report(path, args=()):
    """Run the report in a temporary working directory."""
    result = subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=path, text=True, capture_output=True, check=False
    )
    return result, ANSI.sub("", result.stdout)


def pdf_pages(path, report_name=None):
    """Decode the generated report's page streams."""
    if report_name is None:
        pdf_path, = (path / "reports").glob("*.pdf")
    else:
        pdf_path = path / report_name
    streams = re.findall(rb"stream\r?\n(.*?)endstream", pdf_path.read_bytes(), re.S)
    return [zlib.decompress(base64.a85decode(stream, adobe=True)) for stream in streams]
