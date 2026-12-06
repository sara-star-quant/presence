"""The README test count is a claim; pin it to the number pytest collects."""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.docs_facts

REPO_ROOT = Path(__file__).resolve().parent.parent
WINDOW = 150  # claim is a floor; it may trail the real count by less than this


def test_readme_test_count_matches_collected():
    claim = re.search(r"Over ([\d,]+) tests", (REPO_ROOT / "README.md").read_text(encoding="utf-8"))
    assert claim, "README no longer states a test count"
    floor = int(claim.group(1).replace(",", ""))
    out = subprocess.run(  # noqa: PLW1510  the parse below is the check
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider", str(REPO_ROOT / "tests")],
        capture_output=True, text=True, cwd=REPO_ROOT, timeout=120,
    ).stdout
    found = re.search(r"(\d+) tests? collected", out)
    assert found, f"could not read the collected count from: {out[-200:]}"
    collected = int(found.group(1))
    assert floor <= collected < floor + WINDOW, (
        f"README says over {floor:,} tests, pytest collects {collected:,}; set it to the hundred below {collected:,}"
    )
