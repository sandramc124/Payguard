"""SQLite connection and tables."""
import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "payguard.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS payees (
    payee_id       TEXT PRIMARY KEY,
    name           TEXT NOT NULL,
    account_number TEXT NOT NULL,
    ifsc           TEXT NOT NULL,
    verified_at    TEXT NOT NULL,
    first_paid_at  TEXT,               -- empty means a NEW payee
    UNIQUE (account_number, ifsc)      -- one bank account = one payee
) STRICT;

CREATE TABLE IF NOT EXISTS payee_aliases (
    alias    TEXT PRIMARY KEY,
    payee_id TEXT NOT NULL REFERENCES payees(payee_id)
) STRICT;

CREATE TABLE IF NOT EXISTS invoices (
    invoice_id   TEXT PRIMARY KEY,
    payee_id     TEXT NOT NULL REFERENCES payees(payee_id),
    supplier_ref TEXT NOT NULL,
    amount_paise INTEGER NOT NULL CHECK (amount_paise > 0),
    paid_paise   INTEGER NOT NULL DEFAULT 0
                 CHECK (paid_paise >= 0 AND paid_paise <= amount_paise),
    due_date     TEXT NOT NULL,
    UNIQUE (payee_id, supplier_ref)    -- same bill cannot be entered twice
) STRICT;

-- No links to payees/invoices: blocked requests may name ones that do not exist.
CREATE TABLE IF NOT EXISTS payment_requests (
    request_id   TEXT PRIMARY KEY,
    payload_hash TEXT NOT NULL,
    payee_id     TEXT NOT NULL,
    invoice_id   TEXT NOT NULL,
    amount_paise INTEGER NOT NULL,
    decision     TEXT NOT NULL CHECK (decision IN ('ALLOW','ESCALATE','BLOCK')),
    rule         TEXT NOT NULL,
    created_at   TEXT NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS reservations (
    request_id   TEXT PRIMARY KEY REFERENCES payment_requests(request_id),
    payee_id     TEXT NOT NULL REFERENCES payees(payee_id),
    invoice_id   TEXT NOT NULL REFERENCES invoices(invoice_id),
    amount_paise INTEGER NOT NULL CHECK (amount_paise > 0),
    status       TEXT NOT NULL CHECK (status IN ('HELD','SETTLED','RELEASED')),
    created_at   TEXT NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS audit_log (
    seq        INTEGER PRIMARY KEY AUTOINCREMENT,
    event      TEXT NOT NULL,
    prev_hash  TEXT NOT NULL,
    entry_hash TEXT NOT NULL UNIQUE
) STRICT;
"""


def connect(path: Path = DB_PATH) -> sqlite3.Connection:
    # isolation_level=None: we will write BEGIN/COMMIT ourselves in Phase 4
    conn = sqlite3.connect(path, timeout=10, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")  # off by default in SQLite
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
