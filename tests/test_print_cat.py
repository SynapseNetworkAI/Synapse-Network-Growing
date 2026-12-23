"""Verify the ASCII cat output and entry points."""

import subprocess
import sys
from pathlib import Path

import pytest

from examples.print_cat import print_cat


PROJECT_ROOT = Path(__file__).resolve().parents[1]
EXPECTED_OUTPUT = " /\\_/\\\n( o.o )\n > ^ <\n"


def test_print_cat_output(capsys: pytest.CaptureFixture[str]) -> None:
    print_cat()

    captured = capsys.readouterr()
    assert captured.out == EXPECTED_OUTPUT
    assert captured.err == ""


def test_print_cat_command_line() -> None:
    result = subprocess.run(
        [sys.executable, "examples/print_cat.py"],
        cwd=PROJECT_ROOT,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0
    assert result.stdout == EXPECTED_OUTPUT.encode("ascii")
    assert result.stderr == b""


def test_import_has_no_output() -> None:
    result = subprocess.run(
        [sys.executable, "-c", "import examples.print_cat"],
        cwd=PROJECT_ROOT,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0
    assert result.stdout == b""
    assert result.stderr == b""
