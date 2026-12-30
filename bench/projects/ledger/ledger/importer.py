import csv
import io

from .dates import parse_day

COLUMNS = {"date": "day", "account": "account", "amount": "amount", "description": "memo"}


def parse_amount(text):
    """'1,234.50' -> 123450 and '(20.00)' -> -2000."""
    text = text.strip().replace(",", "").replace("$", "")
    negative = text.startswith("(") and text.endswith(")") or text.startswith("-")
    whole, _, part = text.strip("()-").partition(".")
    cents = int(whole or 0) * 100 + int((part + "00")[:2])
    return -cents if negative else cents


def read_csv(text):
    reader = csv.DictReader(io.StringIO(text.removeprefix("\ufeff")))
    reader.fieldnames = [name.strip().lower() for name in reader.fieldnames]
    missing = COLUMNS.keys() - set(reader.fieldnames)
    if missing:
        raise ValueError(f"missing columns: {', '.join(sorted(missing))}")
    for number, row in enumerate(reader, 2):
        try:
            day = parse_day(row["date"])
            cents = parse_amount(row["amount"])
        except ValueError as error:
            raise ValueError(f"line {number}: {error}") from None
        memo = row["description"].strip()
        yield row["account"].strip(), day, cents, memo, f"{day}|{row['account']}|{cents}|{memo}"


def import_csv(store, text):
    return store.add_entries(read_csv(text))
