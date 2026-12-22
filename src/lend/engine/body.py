"""Where a plain request's body ends, so that nothing after it reaches the same site."""

import re

from lend.engine.request import Request

_SIZE = re.compile(rb"([0-9A-Fa-f]{1,15})[ \t]*(?:;[^\r\n]*)?\r\n")
_LONGEST_LINE = 8192


class PlainBody:
    def __init__(self, request: Request) -> None:
        self._chunked = bool(request.header("transfer-encoding"))
        length = request.header("content-length")
        self._left = int(length) if length.isascii() and length.isdecimal() else 0
        self._line = b""
        self._last = False  # The chunk of size 0 has been seen; only trailers can follow.

    def accepts(self, data: bytes) -> bool:
        """Follows the body along. False if `data` goes past its end or can't be understood."""
        if not self._chunked:
            self._left -= len(data)
            return self._left >= 0
        at = 0
        while at < len(data):
            if self._left:
                step = min(self._left, len(data) - at)
                self._left -= step
                at += step
                continue
            end = data.find(b"\n", at) + 1 or len(data)
            self._line += data[at:end]
            at = end
            if len(self._line) > _LONGEST_LINE:
                return False
            if self._line.endswith(b"\n"):
                line, self._line = self._line, b""
                if self._last and line == b"\r\n":
                    self._chunked = False  # Finished: from here on, any more is too much.
                    return at == len(data)
                if not self._last:
                    size = _SIZE.fullmatch(line)
                    if not size:
                        return False
                    count = int(size[1], 16)
                    self._last = count == 0
                    self._left = count + 2 if count else 0  # Each chunk ends with a line break.
        return True
