import sqlite3
from datetime import date

import pytest

from ledger import Store
from ledger.report import daily_average, monthly


def entry(account, day, cents, ref=None):
    return account, date.fromisoformat(day), cents, "", ref


def test_month_includes_both_ends(store):
    store.add_entries(
        [
            entry("Food", "2025-11-30", -1),
            entry("Food", "2025-12-01", -10),
            entry("Food", "2025-12-31", -100),
            entry("Food", "2026-01-01", -1000),
        ]
    )
    assert monthly(store, 2025, 12) == "2025-12\nFood       -1.10 CAD"


def test_report_lines_up(store):
    store.add_entries([entry("Food", "2026-02-01", -5), entry("Salary", "2026-02-28", 420000)])
    assert monthly(store, 2026, 2).splitlines()[1:] == [
        "Food         -0.05 CAD",
        "Salary    4,200.00 CAD",
    ]


def test_daily_average(store):
    store.add_entries([entry("Food", "2028-02-10", -2900)])
    assert daily_average(store, "Food", 2028, 2) == -100


def test_account_in_use_cannot_be_removed(store):
    store.add_entries([entry("Food", "2026-02-01", -5)])
    with pytest.raises(sqlite3.IntegrityError):
        store.remove_account("Food")


def test_entries_without_a_ref_are_all_kept(store):
    assert store.add_entries([entry("Food", "2026-02-01", -5)] * 2) == 2


def test_reopening_keeps_data(tmp_path):
    path = tmp_path / "ledger.db"
    store = Store(path)
    store.add_account("Cash", "asset")
    store.add_entries([entry("Cash", "2026-02-01", 700)])
    store.db.close()
    again = Store(path)
    assert again.balance("Cash") == 700
    again.db.close()
