import os

from .dates import days_in, month_range


def money(cents):
    currency = os.environ["LEDGER_CURRENCY"]
    sign = "-" if cents < 0 else ""
    return f"{sign}{abs(cents) / 100:,.2f} {currency}"


def monthly(store, year, month):
    totals = store.totals(*month_range(year, month))
    width = max((len(name) for name in totals), default=0)
    lines = [f"{year}-{month:02d}"]
    lines += [f"{name:<{width}}  {money(cents):>14}" for name, cents in totals.items()]
    return "\n".join(lines)


def daily_average(store, account, year, month):
    total = store.totals(*month_range(year, month)).get(account, 0)
    return round(total / days_in(year, month))
