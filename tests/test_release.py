"""A release is built on Linux, so it must prove that the Mac tests passed on the same code."""

import importlib.util
from pathlib import Path

import pytest

_file = Path(__file__).parents[1] / "scripts/release.py"
if not _file.exists():
    pytest.skip("not in the source package", allow_module_level=True)
_spec = importlib.util.spec_from_file_location("release", _file)
release = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(release)

MAC = {"name": "test (macos-latest, 3.13)", "conclusion": "success"}
LINUX = {"name": "test (ubuntu-latest, 3.13)", "conclusion": "success"}


def run(status="completed", conclusion="success"):
    return {"id": 1, "status": status, "conclusion": conclusion}


def test_passed_when_everything_passed_and_a_mac_took_part():
    assert release.verdict([run()], [MAC, LINUX]) == "passed"


@pytest.mark.parametrize("runs", [[], [run("queued", None)], [run("in_progress", None)]])
def test_waits_while_the_checks_have_not_finished(runs):
    assert release.verdict(runs, []) == "waiting"


@pytest.mark.parametrize("conclusion", ["failure", "cancelled", "timed_out", "skipped"])
def test_anything_but_success_stops_the_release(conclusion):
    assert release.verdict([run(conclusion=conclusion)], [MAC, LINUX]) == "failed"


@pytest.mark.parametrize("jobs", [[], [LINUX], [LINUX, {**MAC, "conclusion": "skipped"}]])
def test_a_success_without_a_mac_stops_the_release(jobs):
    assert release.verdict([run()], jobs) == "failed"


def test_only_the_newest_run_counts():
    assert release.verdict([run(conclusion="failure"), run()], [MAC]) == "failed"
