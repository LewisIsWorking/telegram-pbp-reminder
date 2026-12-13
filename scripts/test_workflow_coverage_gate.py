"""The CI coverage gate must stay wired: floor on the command line,
and the same floor in .coveragerc.

Split from test_workflow_cannot_post_from_a_pr.py when that file hit
the 200-line limit. The floor itself is proven in the other direction
by running pytest-cov below 99.5% and watching it exit 1; this file
guards the wiring so the gate cannot silently vanish in a tidy.
"""

import os

import pytest

try:
    import yaml
except ImportError:  # pragma: no cover - CI installs pyyaml
    yaml = None

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_WF = os.path.join(_ROOT, ".github", "workflows", "pbp-reminder.yml")


def _workflow() -> dict:
    if yaml is None:  # pragma: no cover
        pytest.skip("pyyaml not installed")
    with open(_WF, encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def _test_command() -> str:
    for step in _workflow()["jobs"]["test"]["steps"]:
        if "python -m pytest" in str(step.get("run", "")):
            return step["run"]
    raise AssertionError("no step in the test job invokes pytest")


class TestTheCoverageGateExists:
    def test_the_pytest_command_carries_the_floor(self):
        # ⭐ The floor must be on the command line, not only in
        # .coveragerc, or a config tidy can remove the gate without
        # touching this workflow and nobody notices until drift lands.
        assert "--cov-fail-under=99.5" in _test_command(), (
            "the CI pytest command has no --cov-fail-under, so a "
            "coverage shortfall passes the job green")

    def test_the_coveragerc_floor_matches_the_command(self):
        # Can-fail counterpart: the two floors must agree, or local
        # reports and CI enforce different standards.
        with open(os.path.join(_ROOT, ".coveragerc"),
                  encoding="utf-8") as handle:
            config = handle.read()
        assert "fail_under = 99.5" in config, (
            ".coveragerc has no fail_under = 99.5, so local coverage "
            "reports silently allow drift CI would catch")

    def test_the_step_propagates_the_exit_code(self):
        # A gate that prints FAIL but exits 0 is not a gate. The step
        # captures PIPESTATUS and exits with it; without that, a
        # shortfall leaves the job green.
        assert "exit $EXIT_CODE" in _test_command(), (
            "the pytest step does not propagate its exit code, so a "
            "coverage shortfall leaves the job green")
