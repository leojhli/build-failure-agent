import pytest

from ledger.importer import import_csv

HEADER = "Date,Account,Amount,Description\n"


def test_amount_formats(store):
    rows = '2026-02-01,Salary,"$1,234.50",a\n2026-02-02,Food,(20.00),b\n2026-02-03,Food,-3.5,c\n'
    assert import_csv(store, HEADER + rows) == 3
    assert store.balance("Salary") == 123450
    assert store.balance("Food") == -2350


def test_importing_twice_adds_nothing(store):
    text = HEADER + "2026-02-01,Food,5.00,lunch\n"
    assert import_csv(store, text) == 1
    assert import_csv(store, text) == 0
    assert store.balance("Food") == 500


def test_file_saved_by_a_spreadsheet(store):
    text = "\ufeffdate , ACCOUNT,Amount,Description\n05/02/2026,Food,1.00,x\n"
    assert import_csv(store, text) == 1
    row = store.db.execute("SELECT day FROM entries").fetchone()
    assert row["day"] == "2026-02-05"


def test_bad_row_names_the_line_and_adds_nothing(store):
    text = HEADER + "2026-02-01,Food,5.00,ok\n2026-02-30,Food,5.00,bad\n"
    with pytest.raises(ValueError, match="line 3"):
        import_csv(store, text)
    assert store.balance("Food") == 0


def test_missing_column(store):
    with pytest.raises(ValueError, match="missing columns: amount"):
        import_csv(store, "Date,Account,Description\n")
