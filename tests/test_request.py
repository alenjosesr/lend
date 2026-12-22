import random

import pytest

from lend.engine.request import BadRequest, parse_head


def test_connect():
    r = parse_head(b"CONNECT Example.COM.:443 HTTP/1.1\r\n\r\n")
    assert (r.kind, r.host, r.port) == ("connect", "example.com", 443)


def test_connect_ipv6():
    assert parse_head(b"CONNECT [2606:4700::1111]:443 HTTP/1.1\r\n\r\n").host == "2606:4700::1111"


def test_plain_is_forwarded_without_proxy_headers():
    r = parse_head(
        b"GET http://example.com/a?b HTTP/1.1\r\nHost: example.com\r\n"
        b"Proxy-Connection: keep-alive\r\nConnection: x-secret\r\nX-Secret: 1\r\n\r\n"
    )
    assert r.forward_head() == (
        b"GET /a?b HTTP/1.1\r\nHost: example.com\r\nConnection: close\r\n\r\n"
    )


def test_host_comes_from_the_target():
    r = parse_head(b"GET http://example.com:8080 HTTP/1.1\r\nHost: other.example\r\n\r\n")
    assert r.port == 8080
    assert r.forward_head().startswith(b"GET / HTTP/1.1\r\nHost: example.com:8080\r\n")


def test_websocket_upgrade_is_kept():
    r = parse_head(
        b"GET http://example.com/ws HTTP/1.1\r\nHost: example.com\r\n"
        b"Connection: Upgrade\r\nUpgrade: websocket\r\n\r\n"
    )
    assert b"Connection: Upgrade\r\nUpgrade: websocket\r\n" in r.forward_head()


def test_page():
    r = parse_head(b"GET /lend.pac HTTP/1.1\r\nHost: my-mac.local:8899\r\n\r\n")
    assert (r.kind, r.path, r.header("host")) == ("page", "/lend.pac", "my-mac.local:8899")


@pytest.mark.parametrize(
    "head",
    [
        b"",
        b"\x00\xff\r\n\r\n",
        b"GET\r\n\r\n",
        b"CONNECT example.com HTTP/1.1\r\n\r\n",
        b"CONNECT example.com:0 HTTP/1.1\r\n\r\n",
        b"CONNECT example.com:99999 HTTP/1.1\r\n\r\n",
        b"CONNECT a b:443 HTTP/1.1\r\n\r\n",
        b"CONNECT [::zz]:443 HTTP/1.1\r\n\r\n",
        b"GET ftp://example.com/ HTTP/1.1\r\n\r\n",
        b"GET http://user:pw@example.com/ HTTP/1.1\r\n\r\n",
        b"GET http://example.com/ HTTP/1.1\r\nBad Header: 1\r\n\r\n",
        b"GET http://example.com/ HTTP/1.1\r\n folded: 1\r\n\r\n",
        b"GET http://example.com/ HTTP/1.1\r\nX: a\nInjected: b\r\n\r\n",
        b"POST http://example.com/ HTTP/1.1\r\nContent-Length: 1\r\nContent-Length: 2\r\n\r\n",
        b"POST http://example.com/ HTTP/1.1\r\nContent-Length: 1\r\n"
        b"Transfer-Encoding: chunked\r\n\r\n",
    ],
)
def test_malformed(head):
    with pytest.raises(BadRequest) as error:
        parse_head(head)
    assert "example.com" not in str(error.value)


def test_random_input_never_crashes():
    rng = random.Random(1)
    seeds = [
        b"CONNECT example.com:443 HTTP/1.1\r\nHost: example.com\r\n\r\n",
        b"GET http://example.com/ HTTP/1.1\r\nConnection: close\r\n\r\n",
    ]
    for i in range(20_000):
        seed = seeds[i % 2]
        data = bytearray(seed[: rng.randrange(len(seed) + 1)])
        for _ in range(rng.randrange(4)):
            data.insert(rng.randrange(len(data) + 1), rng.randrange(256))
        try:
            parse_head(bytes(data)).forward_head()
        except BadRequest:
            pass
