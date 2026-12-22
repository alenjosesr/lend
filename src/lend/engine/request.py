"""Reading the head of a phone's request. Strict: anything unusual is refused."""

import re
from dataclasses import dataclass
from ipaddress import IPv6Address
from typing import Literal

_TOKEN = r"[!#$%&'*+.^_`|~0-9A-Za-z-]+"
_START = re.compile(rf"({_TOKEN}) ([\x21-\x7e]+) HTTP/1\.[01]")
_HEADER = re.compile(rf"({_TOKEN}):[ \t]*([\t\x20-\x7e\x80-\xff]*)")
_AUTHORITY = re.compile(r"(\[[0-9A-Fa-f:.]+\]|[A-Za-z0-9._-]{1,253})(?::(\d{1,5}))?")
_PLAIN = re.compile(r"(?i:http)://([^/?#]+)([^#]*)")

# Headers that describe one connection and must not be passed on.
_HOP = {"connection", "keep-alive", "proxy-connection", "proxy-authorization", "te", "host"}


class BadRequest(ValueError):
    """The request can't be understood. The message never names the site."""


@dataclass(frozen=True)
class Request:
    kind: Literal["connect", "plain", "page"]
    method: str
    host: str
    port: int
    path: str
    headers: list[tuple[str, str]]

    def header(self, name: str) -> str:
        return next((v for n, v in self.headers if n.lower() == name), "")

    def forward_head(self) -> bytes:
        """The head to send to the site for a plain request."""
        named = {n.strip().lower() for n in self.header("connection").split(",")}
        upgrade = "upgrade" in named and self.header("upgrade")
        drop = _HOP | (named - {"upgrade"}) | (set() if upgrade else {"upgrade"})
        host = f"[{self.host}]" if ":" in self.host else self.host
        lines = [f"{self.method} {self.path} HTTP/1.1"]
        lines.append(f"Host: {host}" if self.port == 80 else f"Host: {host}:{self.port}")
        if upgrade:
            lines.append("Connection: Upgrade")
        lines += [f"{n}: {v}" for n, v in self.headers if n.lower() not in drop]
        if not upgrade:
            lines.append("Connection: close")
        return "\r\n".join([*lines, "", ""]).encode("latin-1")


def _authority(text: str, default_port: int | None) -> tuple[str, int]:
    match = _AUTHORITY.fullmatch(text)
    if not match:
        raise BadRequest("bad address")
    port = int(match[2]) if match[2] else default_port
    if port is None or not 0 < port < 65536:
        raise BadRequest("bad port")
    host = match[1].lower()
    if host.startswith("["):
        try:
            return str(IPv6Address(host[1:-1])), port
        except ValueError:
            raise BadRequest("bad address") from None
    host = host.removesuffix(".")
    if not host:
        raise BadRequest("bad address")
    return host, port


def parse_head(head: bytes) -> Request:
    if not head.endswith(b"\r\n\r\n"):
        raise BadRequest("incomplete request")
    start, *lines = head[:-4].decode("latin-1").split("\r\n")
    match = _START.fullmatch(start)
    if not match:
        raise BadRequest("bad first line")
    method, target = match.groups()
    headers = []
    for line in lines:
        found = _HEADER.fullmatch(line)
        if not found:
            raise BadRequest("bad header")
        headers.append((found[1], found[2].strip()))
    names = [n.lower() for n, _ in headers]
    if names.count("content-length") + names.count("transfer-encoding") > 1:
        raise BadRequest("unclear length")

    if method == "CONNECT":
        host, port = _authority(target, None)
        return Request("connect", method, host, port, "", headers)
    if target.startswith("/"):
        return Request("page", method, "", 0, target, headers)
    plain = _PLAIN.fullmatch(target)
    if not plain:
        raise BadRequest("unsupported address")
    host, port = _authority(plain[1], 80)
    path = plain[2] if plain[2].startswith("/") else "/" + plain[2]
    return Request("plain", method, host, port, path, headers)
