"""
Scenario 2 — RETAIL and COMMERCIAL are independent per tenant.

Upload both loan types for the same tenant.
Each type syncs separately and is retrievable independently.
"""

import pytest
from .conftest import (
    DATA_DIR, csv_head,
    get_client, do_sync, upload_to_bank, warehouse_count,
)

pytestmark = pytest.mark.django_db(transaction=True, databases=["default", "warehouse"])

RETAIL_N = 80
COMMERCIAL_N = 50


def test_retail_and_commercial_stored_separately(clean_db):
    client = get_client("BANK001")

    upload_to_bank("BANK001", "retail_loans", csv_head(DATA_DIR / "retail_credit_masked.csv", RETAIL_N))
    upload_to_bank("BANK001", "commercial_loans", csv_head(DATA_DIR / "commercial_credit_masked.csv", COMMERCIAL_N))

    r_retail = do_sync(client, "BANK001", "RETAIL")
    r_comm = do_sync(client, "BANK001", "COMMERCIAL")

    assert r_retail.status_code == 200, r_retail.data
    assert r_comm.status_code == 200, r_comm.data

    retail_count = warehouse_count(client, "BANK001", "RETAIL")
    comm_count = warehouse_count(client, "BANK001", "COMMERCIAL")

    assert retail_count == RETAIL_N, f"Expected {RETAIL_N} retail loans, got {retail_count}"
    assert comm_count == COMMERCIAL_N, f"Expected {COMMERCIAL_N} commercial loans, got {comm_count}"


def test_syncing_retail_does_not_touch_commercial(clean_db):
    """Replacing retail data must not modify the commercial store."""
    client = get_client("BANK001")

    upload_to_bank("BANK001", "retail_loans", csv_head(DATA_DIR / "retail_credit_masked.csv", RETAIL_N))
    upload_to_bank("BANK001", "commercial_loans", csv_head(DATA_DIR / "commercial_credit_masked.csv", COMMERCIAL_N))

    do_sync(client, "BANK001", "RETAIL")
    do_sync(client, "BANK001", "COMMERCIAL")

    # Now re-upload and re-sync RETAIL with a different count.
    upload_to_bank("BANK001", "retail_loans", csv_head(DATA_DIR / "retail_credit_masked.csv", 20))
    do_sync(client, "BANK001", "RETAIL")

    assert warehouse_count(client, "BANK001", "RETAIL") == 20
    # COMMERCIAL must be untouched.
    assert warehouse_count(client, "BANK001", "COMMERCIAL") == COMMERCIAL_N


def test_loan_type_reported_in_sync_result(clean_db):
    """Sync response must reflect the correct loan and payment counts."""
    client = get_client("BANK001")

    upload_to_bank("BANK001", "commercial_loans", csv_head(DATA_DIR / "commercial_credit_masked.csv", COMMERCIAL_N))
    r = do_sync(client, "BANK001", "COMMERCIAL")

    assert r.status_code == 200
    assert r.data["loan_count"] == COMMERCIAL_N
    assert r.data["payment_count"] == 0  # no payments uploaded


def test_unauthenticated_request_rejected():
    """Sync endpoint must reject requests without a valid JWT."""
    from rest_framework.test import APIClient
    client = APIClient()
    r = client.post("/api/sync", {"tenant_id": "BANK001", "loan_type": "COMMERCIAL"}, format="json")
    assert r.status_code in (401, 403)
