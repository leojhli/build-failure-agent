MIGRATIONS = [
    """
    CREATE TABLE accounts (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL UNIQUE,
        kind TEXT NOT NULL CHECK (kind IN ('asset', 'income', 'expense'))
    );
    CREATE TABLE entries (
        id INTEGER PRIMARY KEY,
        account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE RESTRICT,
        day TEXT NOT NULL,
        cents INTEGER NOT NULL,
        memo TEXT NOT NULL DEFAULT ''
    );
    """,
    "ALTER TABLE entries ADD COLUMN ref TEXT;"
    "CREATE UNIQUE INDEX entries_ref ON entries(ref) WHERE ref IS NOT NULL;",
    "CREATE INDEX entries_day ON entries(day);",
]


def migrate(db):
    version = db.execute("PRAGMA user_version").fetchone()[0]
    for number, script in enumerate(MIGRATIONS[version:], version + 1):
        db.executescript(script)
        db.execute(f"PRAGMA user_version = {number}")
    return len(MIGRATIONS)
