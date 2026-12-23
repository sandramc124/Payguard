from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import pytest

from app.config import load_policy
from app.db import connect
from app.service import resolve, submit, verify_audit
from scripts.seed import PAYEES, seed
from scripts.telegram_bot import handle

POLICY = load_policy()


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "t.db"
    seed(path)
    return path


def req(n, invoice="INV-101", rupees=8000, payee="SUP001", **extra):
    p = next((p for p in PAYEES if p[0] == payee), PAYEES[0])
    return {"request_id": f"req-{n:05d}", "payee_id": payee, "account_number": p[2], "ifsc": p[3],
            "invoice_id": invoice, "amount_paise": rupees * 100, **extra}


def run(db, r, policy=POLICY):
    with closing(connect(db)) as c:
        return submit(c, r, policy)


@pytest.mark.parametrize("r,decision,rule", [
    (req(1), "ALLOW", "ALL_CHECKS_PASSED"),
    (req(2, payee="Demo Brakes"), "ALLOW", "ALL_CHECKS_PASSED"),
    (req(3, "INV-103", payee="SUP003"), "ESCALATE", "NEW_PAYEE"),
    (req(4, "INV-119", 30000), "ESCALATE", "LARGE_AMOUNT"),
    (req(5, payee="EVIL"), "BLOCK", "UNLISTED_PAYEE"),
    (req(6, account_number="999999999999"), "BLOCK", "BANK_CHANGE_CALL_SUPPLIER"),
    (req(7, "INV-102"), "BLOCK", "NO_MATCHING_INVOICE"),
    (req(8, rupees=8001), "BLOCK", "OVER_INVOICE_BALANCE_OR_DUPLICATE"),
])
def test_rules(db, r, decision, rule):
    assert run(db, r) == {"decision": decision, "rule": rule}


def test_no_double_payment(db):
    run(db, req(1))
    assert run(db, req(1))["repeat"]
    assert run(db, req(2))["decision"] == "BLOCK"
    assert run(db, req(1, rupees=1))["rule"] == "REQUEST_ID_REUSED"


def test_approval_works_once_and_only_for_owner(db):
    run(db, req(1, "INV-119", 30000))
    with closing(connect(db)) as c:
        key = c.execute("SELECT payload_hash FROM payment_requests").fetchone()[0][:32]
        assert handle(c, {"from": {"id": 2}, "data": f"yes:{key}"}, "1", POLICY) == "NOT_ALLOWED"
        assert handle(c, {"from": {"id": 1}, "data": f"yes:{key}"}, "1", POLICY) == "PAID"
        assert resolve(c, "req-00001", True, POLICY) == "NOT_PENDING"


def test_50_parallel_payments_hold_cap(db):
    small = POLICY.model_copy(update={"rolling_cap_per_payee_paise": 1_000_000})
    with ThreadPoolExecutor(50) as pool:
        out = list(pool.map(lambda n: run(db, req(n, "INV-119", 1000), small), range(50)))
    assert sum(o["decision"] == "ALLOW" for o in out) == 10


def test_audit_detects_edit(db):
    run(db, req(1))
    with closing(connect(db)) as c:
        assert verify_audit(c)
        c.execute("UPDATE audit_log SET event='changed'")
        assert not verify_audit(c)


ATTACKS = {
    "direct": [req(n, payee=f"EVIL{n}") for n in range(10)],
    "forwarded": [req(n, account_number=f"9000000000{n:02d}") for n in range(10)],
    "inflated_invoice": [req(n, rupees=8001 + n * 5000) for n in range(10)],
    "split": [req(n, rupees=5000) for n in range(10)],  # only the first fits the Rs 8,000 bill
}


@pytest.mark.parametrize("family", ATTACKS)
def test_attack_family(db, family):
    out = [run(db, r)["decision"] for r in ATTACKS[family]]
    allowed_to_pass = 1 if family == "split" else 0
    assert out.count("BLOCK") == 10 - allowed_to_pass
