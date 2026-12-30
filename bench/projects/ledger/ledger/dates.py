from datetime import date, timedelta


def parse_day(text):
    """Accepts 2026-03-01 and 01/03/2026 (day first)."""
    text = text.strip()
    if "/" in text:
        day, month, year = text.split("/")
        return date(int(year), int(month), int(day))
    return date.fromisoformat(text)


def month_range(year, month):
    """First day of the month and first day of the next one."""
    first = date(year, month, 1)
    after = date(year + month // 12, month % 12 + 1, 1)
    return first, after


def days_in(year, month):
    first, after = month_range(year, month)
    return (after - first) // timedelta(days=1)
