import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import load_policy
from app.main import app

client = TestClient(app)

GOOD = {
    "request_id": "req-0001",
    "payee_id": "SUP001",
    "account_number": "123456789012",
    "ifsc": "SBIN0001234",
    "invoice_id": "INV-101",
    "amount_paise": 1250000,
}


def test_health():
    assert client.get("/health").json() == {"status": "ok", "currency": "INR"}


def test_good_request():
    assert client.post("/payments/validate", json=GOOD).status_code == 200


@pytest.mark.parametrize("change", [
    {"amount_paise": 0},
    {"amount_paise": -5},
    {"amount_paise": "1250000"},
    {"amount_paise": 10.5},
    {"amount_paise": True},
    {"account_number": "12AB"},
    {"ifsc": "BADCODE"},
    {"request_id": "x"},
    {"approved": True},
])
def test_bad_requests_rejected(change):
    assert client.post("/payments/validate", json={**GOOD, **change}).status_code == 422


def test_missing_field_rejected():
    body = {k: v for k, v in GOOD.items() if k != "invoice_id"}
    assert client.post("/payments/validate", json=body).status_code == 422


def test_bad_policy_file_fails(tmp_path):
    bad = tmp_path / "p.yaml"
    bad.write_text("currency: INR\n")
    with pytest.raises(ValidationError):
        load_policy(bad)
