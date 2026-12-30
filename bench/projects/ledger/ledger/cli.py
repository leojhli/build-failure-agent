import sys

from .importer import import_csv
from .report import monthly
from .store import Store

DEMO = """Date,Account,Amount,Description
2026-01-05,Salary,"4,200.00",January pay
2026-01-09,Food,(82.15),Groceries
31/01/2026,Rent,"(1,500.00)",January rent
"""


def demo():
    store = Store()
    for name, kind in [("Salary", "income"), ("Food", "expense"), ("Rent", "expense")]:
        store.add_account(name, kind)
    print(f"imported {import_csv(store, DEMO)} entries")
    print(monthly(store, 2026, 1))


if __name__ == "__main__":
    if sys.argv[1:] != ["demo"]:
        raise SystemExit("usage: python -m ledger.cli demo")
    demo()
