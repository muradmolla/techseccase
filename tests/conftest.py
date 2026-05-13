"""Shared fixtures and helpers for the integration test suite."""

import os
from pathlib import Path

import httpx
import pytest
from rest_framework.test import APIClient

DATA_DIR = Path(__file__).parent / "data"

BANKS = {
    "BANK001": {"tenant_key": "tenant-bank001-key", "bank_key": "bank001-secret-key"},
    "BANK002": {"tenant_key": "tenant-bank002-key", "bank_key": "bank002-secret-key"},
    "BANK003": {"tenant_key": "tenant-bank003-key", "bank_key": "bank003-secret-key"},
}

BANK_URLS = {
    "BANK001": os.environ.get("BANK001_URL", "http://bank001:8001"),
    "BANK002": os.environ.get("BANK002_URL", "http://bank002:8002"),
    "BANK003": os.environ.get("BANK003_URL", "http://bank003:8003"),
}


# ── Bank simulator helpers ─────────────────────────────────────────────────────

def purge_bank(bank_id: str) -> None:
    httpx.post(
        f"{BANK_URLS[bank_id]}/admin/purge",
        headers={"X-API-Key": BANKS[bank_id]["bank_key"]},
        timeout=10,
    ).raise_for_status()


def upload_to_bank(bank_id: str, dataset: str, csv_bytes: bytes) -> dict:
    return httpx.post(
        f"{BANK_URLS[bank_id]}/admin/upload",
        params={"dataset": dataset},
        headers={"X-API-Key": BANKS[bank_id]["bank_key"]},
        files={"file": ("data.csv", csv_bytes, "text/csv")},
        timeout=120,
    ).raise_for_status().json()


# ── Django API helpers ─────────────────────────────────────────────────────────

def get_client(bank_id: str) -> APIClient:
    """Return an APIClient authenticated as bank_id."""
    client = APIClient()
    resp = client.post(
        "/api/auth/login",
        {"tenant_id": bank_id, "api_key": BANKS[bank_id]["tenant_key"]},
        format="json",
    )
    assert resp.status_code == 200, f"Login failed for {bank_id}: {resp.data}"
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {resp.data['access_token']}")
    return client


def do_sync(client: APIClient, bank_id: str, loan_type: str):
    return client.post(
        "/api/sync",
        {"tenant_id": bank_id, "loan_type": loan_type},
        format="json",
    )


def warehouse_count(client: APIClient, bank_id: str, loan_type: str, kind: str = "loans") -> int:
    resp = client.get("/api/data", {"tenant_id": bank_id, "loan_type": loan_type, "type": kind})
    assert resp.status_code == 200, f"GET /api/data failed: {resp.data}"
    return resp.data["count"]


# ── CSV helpers ────────────────────────────────────────────────────────────────

def csv_head(path: Path, n: int) -> bytes:
    """Return the header row + first n data rows as UTF-8 bytes."""
    lines = path.read_text(encoding="utf-8-sig").splitlines(keepends=True)
    return "".join(lines[: n + 1]).encode()


def make_invalid_payments_csv(n: int = 5) -> bytes:
    """Payment rows referencing loan IDs that will never exist in the bank."""
    header = (
        "loan_account_number;installment_number;actual_payment_date;"
        "scheduled_payment_date;installment_amount;principal_component;"
        "interest_component;kkdf_component;bsmv_component;installment_status;"
        "remaining_principal;remaining_interest;remaining_kkdf;remaining_bsmv"
    )
    rows = [
        f"LOAN_GHOST_{i:06d};1;2025-01-01;2025-01-01;1000;800;200;0;0;A;0;0;0;0"
        for i in range(n)
    ]
    return "\n".join([header] + rows).encode("utf-8")


# ── DB cleanup (bypasses RLS via TRUNCATE) ─────────────────────────────────────

def truncate_all() -> None:
    from django.db import connections
    with connections["warehouse"].cursor() as cur:
        cur.execute("TRUNCATE warehouse_loanrecord, warehouse_paymentrecord RESTART IDENTITY")
    with connections["default"].cursor() as cur:
        cur.execute("TRUNCATE core_validationevent, core_syncaudit RESTART IDENTITY")


# ── Autouse fixtures ───────────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def reset_banks():
    """Purge all three bank simulators before and after every test."""
    for bank_id in BANKS:
        purge_bank(bank_id)
    yield
    for bank_id in BANKS:
        purge_bank(bank_id)


@pytest.fixture()
def clean_db():
    """Truncate warehouse + audit tables. TRUNCATE bypasses RLS."""
    truncate_all()
    yield
    truncate_all()
