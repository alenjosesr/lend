"""QR codes drawn in text."""

import segno


def squares(text: str) -> list[str]:
    """Two rows of squares per line. Draw them black on white so a camera can read them."""
    rows = [list(row) for row in segno.make(text, error="l").matrix_iter(border=3)]
    if len(rows) % 2:
        rows.append([0] * len(rows[0]))
    return [
        "".join(" ▄▀█"[2 * bool(a) + bool(b)] for a, b in zip(top, bottom, strict=True))
        for top, bottom in zip(rows[::2], rows[1::2], strict=True)
    ]
