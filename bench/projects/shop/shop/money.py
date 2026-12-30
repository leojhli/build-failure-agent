"""All money is held as whole cents."""

from decimal import ROUND_HALF_UP, Decimal


def to_cents(amount: str) -> int:
    return int((Decimal(amount) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def scale(cents: int, factor: str) -> int:
    """Multiply by a decimal factor, rounding half a cent up."""
    return int((Decimal(cents) * Decimal(factor)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def show(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    dollars, rest = divmod(abs(cents), 100)
    return f"{sign}${dollars:,}.{rest:02d}"
