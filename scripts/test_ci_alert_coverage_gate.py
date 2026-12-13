"""ci_alert names a coverage-gate shortfall (added with the 99.5% gate).

When every test passes but --cov-fail-under does not, pytest-cov prints
"FAIL Required test coverage of 99.5% not reached". The alert must say
that, not leave the reader hunting for a failed test that does not exist.
Runs the REAL ci_alert.py by path, via the helper in
test_coverage_gaps_final, so coverage is credited to the real file.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))

from test_coverage_gaps_final import _clear_ci_alert, _import_ci_alert


@pytest.fixture(autouse=True)
def _restore_ci_alert():
    yield
    _clear_ci_alert()


def test_ci_alert_names_a_coverage_gate_shortfall(monkeypatch, tmp_path):
    output = ("FAIL Required test coverage of 99.5% not reached. "
              "Total coverage: 99.38%\n3749 passed\n")
    _mod, calls = _import_ci_alert(
        monkeypatch, tmp_path, output, "tok123", "abcdef123456")
    text = calls[0]["json"]["text"]
    assert "coverage is below the gate" in text
    assert "99.38%" in text


def test_ci_alert_ignores_the_gate_line_when_it_was_reached(monkeypatch,
                                                            tmp_path):
    output = ("FAILED scripts/test_x.py::test_a - AssertionError\n"
              "Required test coverage of 99.5% reached. "
              "Total coverage: 99.96%\n")
    _mod, calls = _import_ci_alert(
        monkeypatch, tmp_path, output, "tok123", "abcdef123456")
    text = calls[0]["json"]["text"]
    assert "below the gate" not in text
    assert "test_a" in text
