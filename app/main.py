import os
import secrets
from contextlib import closing

from fastapi import FastAPI, Header, HTTPException

from app.config import load_policy
from app.db import connect
from app.schemas import PaymentRequest
from app.service import resolve, submit, verify_audit

app = FastAPI(title="PayGuard")
policy = load_policy()


@app.get("/health")
def health():
    return {"status": "ok", "currency": policy.currency}


@app.post("/payments/validate")
def validate(request: PaymentRequest):
    return {"valid_schema": True, "request_id": request.request_id}


@app.post("/payments")
def pay(request: PaymentRequest):
    with closing(connect()) as conn:
        return submit(conn, request.model_dump(), policy)


@app.post("/payments/{request_id}/{action}")
def human(request_id: str, action: str, x_approver_token: str = Header("")):
    token = os.getenv("APPROVER_TOKEN", "")  # the agent must never know this
    if not token or not secrets.compare_digest(x_approver_token.encode(), token.encode()):
        raise HTTPException(403, "Not an approver")
    if action not in ("approve", "reject"):
        raise HTTPException(404)
    with closing(connect()) as conn:
        return {"result": resolve(conn, request_id, action == "approve", policy)}


@app.get("/audit/verify")
def audit_ok():
    with closing(connect()) as conn:
        return {"chain_intact": verify_audit(conn)}
