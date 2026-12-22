import pytest
from fakes import FakeSystem

from lend.policy.approval import Approvals
from lend.settings import Phone, Settings

MAC, OTHER = "6a:00:5e:00:53:01", "6a:00:5e:00:53:02"


@pytest.fixture
def system():
    return FakeSystem()


@pytest.fixture
def saved():
    return []


@pytest.fixture
def approvals(system, saved):
    return Approvals(system, Settings(), system.clock, saved.append)


def test_nobody_is_allowed_at_first(system, approvals):
    system.hardware = {"192.0.2.77": MAC}
    assert not approvals.allowed("192.0.2.77")


def test_approval_follows_the_phone_not_its_ip(system, approvals):
    system.hardware = {"192.0.2.77": MAC}
    assert approvals.approve("192.0.2.77", "iPhone")
    system.hardware = {"192.0.2.88": MAC, "192.0.2.77": OTHER}
    system.clock.advance(31)
    assert approvals.allowed("192.0.2.88")
    assert not approvals.allowed("192.0.2.77")


def test_approval_is_per_network(system, approvals):
    system.hardware = {"192.0.2.77": MAC}
    approvals.approve("192.0.2.77", "iPhone")
    system.network = "another-router"
    system.clock.advance(31)
    assert not approvals.allowed("192.0.2.77")


def test_approve_takes_effect_at_once_and_is_saved(system, approvals, saved):
    system.hardware = {"192.0.2.77": MAC}
    assert not approvals.allowed("192.0.2.77")
    approvals.approve("192.0.2.77", "iPhone")
    assert approvals.allowed("192.0.2.77")
    assert saved[-1].phones == {"router-1": [Phone(MAC, "iPhone")]}


@pytest.mark.parametrize("missing", ["hardware", "network"])
def test_a_phone_macos_hides_is_allowed_until_the_session_ends(system, approvals, saved, missing):
    system.hardware = {"192.0.2.77": MAC}
    setattr(system, missing, {} if missing == "hardware" else None)
    assert not approvals.approve("192.0.2.77", "iPhone")  # Allowed, but not remembered.
    assert approvals.allowed("192.0.2.77") and not approvals.allowed("192.0.2.78")
    assert [p.name for p in approvals.phones()] == ["iPhone"]
    assert saved == []
    approvals.end_session()
    assert not approvals.allowed("192.0.2.77") and approvals.phones() == []


def test_remove_a_phone_macos_hides(approvals):
    approvals.approve("192.0.2.77", "iPhone")
    approvals.approve("192.0.2.78", "iPhone")
    [first, second] = approvals.phones()
    assert second.name == "iPhone 2"
    approvals.remove(first.hardware_address)
    assert not approvals.allowed("192.0.2.77") and approvals.allowed("192.0.2.78")


def test_remove(system, approvals, saved):
    system.hardware = {"192.0.2.77": MAC}
    approvals.approve("192.0.2.77", "iPhone")
    approvals.remove(MAC)
    assert not approvals.allowed("192.0.2.77")
    assert saved[-1].phones == {}


def test_same_phone_is_listed_once_and_names_stay_different(system, approvals):
    system.hardware = {"192.0.2.77": MAC, "192.0.2.78": OTHER}
    approvals.approve("192.0.2.77", "iPhone")
    approvals.approve("192.0.2.77", "iPhone")
    approvals.approve("192.0.2.78", "iPhone")
    assert [p.name for p in approvals.phones()] == ["iPhone", "iPhone 2"]


@pytest.mark.parametrize("missing", ["hardware", "network"])
def test_a_gap_in_the_answers_is_not_remembered(system, approvals, missing):
    system.hardware = {"192.0.2.77": MAC}
    approvals.approve("192.0.2.77", "iPhone")
    known = getattr(system, missing)
    setattr(system, missing, {} if missing == "hardware" else None)
    assert not approvals.allowed("192.0.2.77")
    setattr(system, missing, known)
    assert approvals.allowed("192.0.2.77")
