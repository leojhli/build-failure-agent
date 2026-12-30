import sqlite3

from .schema import migrate


class Store:
    def __init__(self, path=":memory:"):
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        migrate(self.db)

    def add_account(self, name, kind):
        with self.db:
            return self.db.execute(
                "INSERT INTO accounts (name, kind) VALUES (?, ?)", (name, kind)
            ).lastrowid

    def account_id(self, name):
        row = self.db.execute("SELECT id FROM accounts WHERE name = ?", (name,)).fetchone()
        if row is None:
            raise LookupError(f"no account named {name}")
        return row["id"]

    def remove_account(self, name):
        with self.db:
            self.db.execute("DELETE FROM accounts WHERE name = ?", (name,))

    def add_entries(self, entries):
        """Add every entry or none. Entries whose ref is already stored are skipped."""
        added = 0
        with self.db:
            for account, day, cents, memo, ref in entries:
                cursor = self.db.execute(
                    "INSERT INTO entries (account_id, day, cents, memo, ref) "
                    "VALUES (?, ?, ?, ?, ?) ON CONFLICT DO NOTHING",
                    (self.account_id(account), day.isoformat(), cents, memo, ref),
                )
                added += cursor.rowcount
        return added

    def balance(self, account):
        row = self.db.execute(
            "SELECT COALESCE(SUM(cents), 0) AS cents FROM entries WHERE account_id = ?",
            (self.account_id(account),),
        ).fetchone()
        return row["cents"]

    def totals(self, first, after):
        """{account: cents} for days from `first` up to but not including `after`."""
        rows = self.db.execute(
            "SELECT accounts.name, SUM(entries.cents) AS cents FROM entries "
            "JOIN accounts ON accounts.id = entries.account_id "
            "WHERE day >= ? AND day < ? GROUP BY accounts.name ORDER BY accounts.name",
            (first.isoformat(), after.isoformat()),
        )
        return {row["name"]: row["cents"] for row in rows}
