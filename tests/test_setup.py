import pytest
from fakes import FakeClock

from lend.engine.setup import Setup, page

IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 26_2 like Mac OS X)"
ANDROID = "Mozilla/5.0 (Linux; Android 16; Pixel 10)"


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def setup(clock):
    return Setup(clock)


def test_a_scan_asks_once(setup):
    asked = setup.open(setup.new_token(), "192.0.2.77", IPHONE)
    assert (asked.kind, asked.state) == ("iPhone", "waiting")
    assert setup.pending() == [asked]
    first, second = asked.words.split("-")
    assert first.isalpha() and second.isalpha()


@pytest.mark.parametrize("agent,kind", [(ANDROID, "Android phone"), ("", "Phone")])
def test_kind(setup, agent, kind):
    assert setup.open(setup.new_token(), "192.0.2.77", agent).kind == kind


def test_token_is_for_one_device_but_can_be_reopened(setup):
    token = setup.new_token()
    first = setup.open(token, "192.0.2.77", "")
    assert setup.open(token, "192.0.2.77", "") is first
    assert setup.open(token, "192.0.2.99", "") is None


def test_token_expires(setup, clock):
    token = setup.new_token()
    clock.advance(301)
    assert setup.open(token, "192.0.2.77", "") is None


def test_started_setup_survives_expiry(setup, clock):
    token = setup.new_token()
    setup.open(token, "192.0.2.77", "")
    clock.advance(301)
    assert setup.open(token, "192.0.2.77", "") is not None


def test_unknown_token_makes_no_prompt(setup):
    setup.new_token()
    assert setup.open("wrong", "192.0.2.77", "") is None
    assert setup.open("wröng", "192.0.2.77", "") is None
    assert setup.pending() == []


@pytest.mark.parametrize("allow,state", [(True, "allowed"), (False, "blocked")])
def test_decide(setup, allow, state):
    asked = setup.open(setup.new_token(), "192.0.2.77", "")
    assert setup.decide("192.0.2.77", allow) is asked
    assert asked.state == state and setup.pending() == []
    assert setup.decide("192.0.2.77", True) is None


def test_two_phones_get_different_words():
    setup = Setup(FakeClock(), pick=iter(["a-b", "a-b", "c-d"]).__next__)
    one = setup.open(setup.new_token(), "192.0.2.77", "")
    two = setup.open(setup.new_token(), "192.0.2.78", "")
    assert (one.words, two.words) == ("a-b", "c-d")


def test_page_shows_the_words_and_address(setup):
    asked = setup.open(setup.new_token(), "192.0.2.77", ANDROID)
    html = page(asked, "http://my-mac.local:8899")
    assert asked.words in html and "http://my-mac.local:8899/lend.pac" in html
    assert "$" + "{" not in html and "__" not in html
