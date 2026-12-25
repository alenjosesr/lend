"""The Control Room colours, the same as Lend's other screens (section 8.2 of the design)."""

from textual.theme import Theme


def _theme(name: str, dark: bool, **c: str) -> Theme:
    return Theme(
        name=name,
        dark=dark,
        primary=c["accent"],
        secondary=c["info"],
        accent=c["accent"],
        success=c["accent"],
        warning=c["warn"],
        error=c["bad"],
        foreground=c["text"],
        background=c["bg"],
        surface=c["surface"],
        panel=c["surface"],
        variables={
            "rule": c["rule"],
            "muted": c["muted"],
            "info": c["info"],
            "ink": c["ink"],
            "on-accent": c["on_accent"],
            "footer-background": c["bg"],
            "footer-key-foreground": c["accent"],
            "footer-description-foreground": c["muted"],
        },
    )


DARK = _theme(
    "lend-dark", True, bg="#0a0c0b", surface="#0d110f", rule="#26302a", text="#d7dccf",
    muted="#8f9b90", accent="#b6ff4a", info="#5fe0d2", warn="#ffb547", bad="#ff7a6b",
    ink="#f2f5ec", on_accent="#0a0c0b",
)  # fmt: skip
LIGHT = _theme(
    "lend-light", False, bg="#f4f5f0", surface="#ffffff", rule="#c8cec4", text="#1d231f",
    muted="#4c564e", accent="#2f6b00", info="#00676b", warn="#8a5a00", bad="#b3261e",
    ink="#0f1411", on_accent="#ffffff",
)  # fmt: skip
