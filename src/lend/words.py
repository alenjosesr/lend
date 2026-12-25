"""Times and sizes, as people say them."""


def time_left(seconds: int | None) -> str:
    if seconds is None:
        return "stays on until you turn it off"
    hours, minutes = divmod(seconds // 60, 60)
    if not hours and not minutes:
        return "turns off in less than a minute"
    return "turns off in " + (f"{hours}h {minutes}m" if hours else f"{minutes}m")


def size(count: float) -> str:
    if count >= 1e9:
        return f"{count / 1e9:.1f} GB"
    return f"{count / 1e6:.1f} MB" if count >= 1e5 else f"{count / 1e3:.0f} KB"
