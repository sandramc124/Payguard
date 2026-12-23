import sqlite3
from contextlib import closing

import pytest

from app.db import connect
from scripts.seed import seed


@pytest.fixture
def conn(tmp_path):
    path = tmp_path / "test.db"  # never touches your real database
    seed(path)
    with closing(connect(path)) as c:
        yield c


def count(conn, table):
    return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def test_counts(conn):
    assert count(conn, "payees") == 3
    assert count(conn, "invoices") == 20


def test_one_new_payee(conn):
    rows = conn.execute("SELECT payee_id FROM payees WHERE first_paid_at IS NULL").fetchall()
    assert [r["payee_id"] for r in rows] == ["SUP003"]


@pytest.mark.parametrize("sql", [
    # second payee on an existing bank account
    "INSERT INTO payees VALUES ('X','X','100000000001','SBIN0000001','2026-01-01',NULL)",
    # same supplier bill entered twice
    "INSERT INTO invoices VALUES ('X','SUP001','REF-501',100,0,'2027-01-01')",
    # invoice for a payee that does not exist
    "INSERT INTO invoices VALUES ('X','NOPE','R',100,0,'2027-01-01')",
    # paid more than billed
    "UPDATE invoices SET paid_paise = amount_paise + 1 WHERE invoice_id='INV-101'",
])
def test_database_refuses(conn, sql):
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(sql)
