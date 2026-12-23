"""九九乘法表内容、格式及独立运行行为测试。"""

import subprocess
import sys
from pathlib import Path

from demos.multiplication_table_demo import generate_multiplication_table


REPO_ROOT = Path(__file__).resolve().parents[1]
DEMO_PATH = REPO_ROOT / "demos" / "multiplication_table_demo.py"


def test_multiplication_table_content() -> None:
    rows = generate_multiplication_table().split("\n")
    assert len(rows) == 9

    expression_count = 0
    for n, row in enumerate(rows, start=1):
        expressions = row.split("\t")
        assert len(expressions) == n
        for i, expression in enumerate(expressions, start=1):
            assert expression == f"{i} × {n} = {i * n}"
        expression_count += len(expressions)

    assert expression_count == 45


def test_multiplication_table_boundaries() -> None:
    rows = generate_multiplication_table().split("\n")
    assert len(rows) == 9
    assert rows[0] == "1 × 1 = 1"
    assert rows[-1] == (
        "1 × 9 = 9\t2 × 9 = 18\t3 × 9 = 27\t4 × 9 = 36\t5 × 9 = 45\t"
        "6 × 9 = 54\t7 × 9 = 63\t8 × 9 = 72\t9 × 9 = 81"
    )
    for n, row in enumerate(rows, start=1):
        assert row
        assert row == row.strip()
        assert row.count("\t") == n - 1
        assert row.split("\t") == [f"{i} × {n} = {i * n}" for i in range(1, n + 1)]


def test_demo_entrypoint() -> None:
    result = subprocess.run(
        [sys.executable, str(DEMO_PATH)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == generate_multiplication_table() + "\n"
    assert result.stderr == ""


def test_import_has_no_output() -> None:
    result = subprocess.run(
        [sys.executable, "-c", "import demos.multiplication_table_demo"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == ""
    assert result.stderr == ""
