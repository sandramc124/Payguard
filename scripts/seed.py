"""Rebuilds payguard.db with made-up data. Deletes what was there."""
from contextlib import closing
from pathlib import Path

from app.db import DB_PATH, connect, init_db

PAYEES = [  # id, name, account, ifsc, verified, first paid
    ("SUP001", "Demo Brake Parts", "100000000001", "SBIN0000001", "2026-01-10", "2026-02-01"),
    ("SUP002", "Demo Filter Traders", "100000000002", "HDFC0000002", "2026-03-05", "2026-04-01"),
    ("SUP003", "Demo Bearing House", "100000000003", "ICIC0000003", "2026-12-15", None),
]
ALIASES = [("Demo Brakes", "SUP001"), ("DBP Kozhikode", "SUP001")]


def invoices():
    rows = []
    for i in range(20):
        payee = PAYEES[i % 3][0]
        amount = (8000 + i * 1500) * 100  # Rs 8,000 to Rs 36,500
        rows.append((f"INV-{101 + i}", payee, f"REF-{501 + i}", amount, "2027-01-15"))
    return rows


def seed(path: Path = DB_PATH) -> None:
    path.unlink(missing_ok=True)
    with closing(connect(path)) as conn:
        init_db(conn)
        conn.execute("BEGIN")
        conn.executemany("INSERT INTO payees VALUES (?,?,?,?,?,?)", PAYEES)
        conn.executemany("INSERT INTO payee_aliases VALUES (?,?)", ALIASES)
        conn.executemany(
            "INSERT INTO invoices (invoice_id, payee_id, supplier_ref, amount_paise, due_date)"
            " VALUES (?,?,?,?,?)",
            invoices(),
        )
        conn.execute("COMMIT")


if __name__ == "__main__":
    seed()
    print(f"Seeded {len(PAYEES)} payees and {len(invoices())} invoices into {DB_PATH.name}")
