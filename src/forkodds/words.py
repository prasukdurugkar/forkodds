"""Turns numbers into plain words."""

GUIDES = "https://github.com/prasukdurugkar/forkodds/blob/main/docs"
"""Most people install the package, and then have no docs folder."""
SIGNS = {"INR": "₹", "USD": "$", "EUR": "€", "GBP": "£"}


def one_in(odds: float) -> str:
    """Write a probability as "1 in 640"."""
    if odds <= 0:
        return "never"
    if odds >= 0.95:
        return "almost every run"
    if odds > 0.4:
        return f"{odds:.0%} of runs"
    count = _round(1 / odds)
    for size, name in ((10**9, "billion"), (10**6, "million")):
        if count >= size:
            return f"1 in {count / size:,g} {name}"
    return f"1 in {count:,}"


def between(low: float, high: float) -> str:
    """Write a range of probabilities of a run, rarest first."""
    if high > 0.4:
        most = f"{high:.0%} of runs"
        return f"below {most}" if low <= 0 else f"between {low:{_digits(low)}} and {most}"
    if low <= 0:
        return f"rarer than {one_in(high)} runs"
    return f"between {one_in(low)} and {one_in(high)} runs"


def _digits(share: float) -> str:
    return ".0%" if share >= 0.1 else ".1%" if share >= 0.001 else ".3%"


def how_soon(odds: float, runs_per_day: int) -> str:
    """Say what the odds mean for somebody who runs the AI this often."""
    days = 1 / (odds * runs_per_day)
    if days < 1:
        return f"about {_round(1 / days):,} a day"
    if days < 14:
        return "about once a day" if round(days) == 1 else f"about once every {days:.0f} days"
    if days < 60:
        return f"about once every {days / 7:.0f} weeks"
    if days < 700:
        return f"about once every {days / 30.4:.0f} months"
    return f"about once every {_round(days / 365):,} years"


def sentence(text: str) -> str:
    """Text from somewhere else, such as an error, so that another sentence can follow it."""
    text = text.strip()
    return text if not text or text[-1] in ".!?…" or text.endswith((".)", ".”")) else f"{text}."


def a_or_an(thing: str) -> str:
    """Write "a refund" or "an order"."""
    return f"{'an' if thing[0] in 'aeiou' else 'a'} {thing}"


def several(count: int, thing: str) -> str:
    """Write "1 run was" or "7 runs were"."""
    return f"{count:,} {thing} was" if count == 1 else f"{count:,} {thing}s were"


def money(amount: float, unit: str) -> str:
    if unit == "$":
        if amount == 0:
            return "$0"
        return f"${amount:.2f}" if amount >= 0.1 else f"${amount:.4f}"
    return f"{amount:,.0f} {unit}" + (" (free)" if unit == "replies" else "")


def duration(seconds: float) -> str:
    if seconds < 1.5:
        return "1 second"
    if seconds < 90:
        return f"{seconds:.0f} seconds"
    if seconds < 5400:
        return f"{seconds / 60:.0f} minutes"
    return f"{seconds / 3600:.1f} hours"


def _round(value: float) -> int:
    """Keep two digits, because the odds are never known better than that."""
    whole = round(value)
    digits = len(str(whole)) - 2
    return round(whole, -digits) if digits > 0 else whole
