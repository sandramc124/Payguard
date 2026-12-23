"""Rules, reservations, mock bank and audit log. All money decisions live here."""
import hashlib
import json
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

APPROVAL_MINUTES = 60


def now():
    return datetime.now(timezone.utc)


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


@contextmanager
def transaction(conn):
    conn.execute("BEGIN IMMEDIATE")  # one writer at a time: check and reserve together
    try:
        yield
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


def audit(conn, **event):
    last = conn.execute("SELECT entry_hash FROM audit_log ORDER BY seq DESC LIMIT 1").fetchone()
    prev = last[0] if last else "0" * 64
    text = json.dumps({**event, "at": now().isoformat()}, sort_keys=True)
    conn.execute("INSERT INTO audit_log (event, prev_hash, entry_hash) VALUES (?,?,?)",
                 (text, prev, sha(prev + text)))


def verify_audit(conn):
    prev = "0" * 64
    for row in conn.execute("SELECT * FROM audit_log ORDER BY seq"):
        if row["prev_hash"] != prev or row["entry_hash"] != sha(prev + row["event"]):
            return False
        prev = row["entry_hash"]
    return True


def evaluate(conn, req, policy, skip=""):
    alias = conn.execute("SELECT payee_id FROM payee_aliases WHERE alias=?", (req["payee_id"],)).fetchone()
    pid = alias[0] if alias else req["payee_id"]
    payee = conn.execute("SELECT * FROM payees WHERE payee_id=?", (pid,)).fetchone()
    if not payee:
        return "BLOCK", "UNLISTED_PAYEE", pid
    if (req["account_number"], req["ifsc"]) != (payee["account_number"], payee["ifsc"]):
        return "BLOCK", "BANK_CHANGE_CALL_SUPPLIER", pid
    inv = conn.execute("SELECT * FROM invoices WHERE invoice_id=?", (req["invoice_id"],)).fetchone()
    if not inv or inv["payee_id"] != pid:
        return "BLOCK", "NO_MATCHING_INVOICE", pid
    held = conn.execute(
        "SELECT COALESCE(SUM(amount_paise),0) FROM reservations "
        "WHERE invoice_id=? AND status='HELD' AND request_id<>?",
        (req["invoice_id"], skip)).fetchone()[0]
    if req["amount_paise"] > inv["amount_paise"] - inv["paid_paise"] - held:
        return "BLOCK", "OVER_INVOICE_BALANCE_OR_DUPLICATE", pid
    since = (now() - timedelta(hours=policy.rolling_window_hours)).isoformat()
    used = conn.execute(
        "SELECT COALESCE(SUM(amount_paise),0) FROM reservations WHERE payee_id=? AND request_id<>? "
        "AND (status='HELD' OR (status='SETTLED' AND created_at>=?))",
        (pid, skip, since)).fetchone()[0]
    if used + req["amount_paise"] > policy.rolling_cap_per_payee_paise:
        return "BLOCK", "ROLLING_CAP", pid
    if not payee["first_paid_at"]:
        return "ESCALATE", "NEW_PAYEE", pid
    if req["amount_paise"] > policy.new_payee_step_up_paise:
        return "ESCALATE", "LARGE_AMOUNT", pid
    return "ALLOW", "ALL_CHECKS_PASSED", pid


def settle(conn, request_id):
    """Mock bank: records the payment. No real money moves."""
    r = conn.execute("SELECT * FROM reservations WHERE request_id=?", (request_id,)).fetchone()
    stamp = now().isoformat()
    conn.execute("UPDATE invoices SET paid_paise=paid_paise+? WHERE invoice_id=?",
                 (r["amount_paise"], r["invoice_id"]))
    conn.execute("UPDATE payees SET first_paid_at=COALESCE(first_paid_at,?) WHERE payee_id=?",
                 (stamp, r["payee_id"]))
    conn.execute("UPDATE reservations SET status='SETTLED', created_at=? WHERE request_id=?",
                 (stamp, request_id))


def release_expired(conn):
    cutoff = (now() - timedelta(minutes=APPROVAL_MINUTES)).isoformat()
    conn.execute("UPDATE reservations SET status='RELEASED' WHERE status='HELD' AND created_at<?", (cutoff,))


def submit(conn, req, policy):
    digest = sha(json.dumps(req, sort_keys=True))
    with transaction(conn):
        release_expired(conn)
        old = conn.execute("SELECT * FROM payment_requests WHERE request_id=?",
                           (req["request_id"],)).fetchone()
        if old:  # a retry never pays twice
            if old["payload_hash"] == digest:
                return {"decision": old["decision"], "rule": old["rule"], "repeat": True}
            audit(conn, request_id=req["request_id"], rule="REQUEST_ID_REUSED")
            return {"decision": "BLOCK", "rule": "REQUEST_ID_REUSED"}
        decision, rule, pid = evaluate(conn, req, policy)
        conn.execute("INSERT INTO payment_requests VALUES (?,?,?,?,?,?,?,?)",
                     (req["request_id"], digest, pid, req["invoice_id"], req["amount_paise"],
                      decision, rule, now().isoformat()))
        if decision != "BLOCK":
            conn.execute("INSERT INTO reservations VALUES (?,?,?,?, 'HELD', ?)",
                         (req["request_id"], pid, req["invoice_id"], req["amount_paise"], now().isoformat()))
        if decision == "ALLOW":
            settle(conn, req["request_id"])
        audit(conn, request=req, decision=decision, rule=rule)
    return {"decision": decision, "rule": rule}


def pending(conn):
    return conn.execute(
        "SELECT p.*, r.status FROM payment_requests p JOIN reservations r USING (request_id) "
        "WHERE r.status='HELD' AND p.decision='ESCALATE'").fetchall()


def resolve(conn, request_id, approve, policy):
    """Human answer to an ESCALATE. Works once, and re-checks before paying."""
    with transaction(conn):
        release_expired(conn)
        row = next((r for r in pending(conn) if r["request_id"] == request_id), None)
        if not row:
            return "NOT_PENDING"
        result = "REJECTED"
        if approve:
            payee = conn.execute("SELECT * FROM payees WHERE payee_id=?", (row["payee_id"],)).fetchone()
            req = {**dict(row), "account_number": payee["account_number"], "ifsc": payee["ifsc"]}
            result = "BLOCKED_ON_RECHECK" if evaluate(conn, req, policy, request_id)[0] == "BLOCK" else "PAID"
        if result == "PAID":
            settle(conn, request_id)
        else:
            conn.execute("UPDATE reservations SET status='RELEASED' WHERE request_id=?", (request_id,))
        audit(conn, request_id=request_id, result=result)
    return result
