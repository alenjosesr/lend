import sys
from ipaddress import ip_network

import pytest
from apple_pac import route

from lend.engine.pac import build_pac, clean_site

NET = ip_network("192.0.2.0/24")
apple = pytest.mark.skipif(sys.platform != "darwin", reason="needs Apple's PAC engine")


def pac(sites=None):
    return build_pac("192.0.2.10", "my-mac.local", 8899, NET, sites)


@apple
@pytest.mark.parametrize("url", ["https://example.org/", "http://10.1.2.3/"])
def test_everything(url):
    assert route(pac(), url)[0] == "192.0.2.10"


@apple
@pytest.mark.parametrize("url", ["http://printer/", "http://my-mac.local/", "http://192.0.2.77/"])
def test_local_goes_direct(url):
    assert route(pac(), url) == ["DIRECT"]


@apple
def test_my_sites():
    some = pac(["example.com"])
    assert route(some, "https://example.com/")[0] == "192.0.2.10"
    assert route(some, "https://git.example.com/")[0] == "192.0.2.10"
    assert route(some, "http://check.lend.invalid/")[0] == "192.0.2.10"
    assert route(some, "https://notexample.com/") == ["DIRECT"]


@pytest.mark.parametrize(
    "text,site",
    [
        ("Example.COM.", "example.com"),
        ("*.example.com", "example.com"),
        (" https://example.com/a ", "example.com"),
    ],
)
def test_clean_site(text, site):
    assert clean_site(text) == site


@pytest.mark.parametrize("text", ["", "a b", 'x");alert(1)//', "com", "-a.com", "a" * 64 + ".com"])
def test_bad_site(text):
    with pytest.raises(ValueError):
        clean_site(text)
    with pytest.raises(ValueError):
        pac([text])
