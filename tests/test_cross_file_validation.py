"""
Cross-file validation.

Payment rows must reference loan_account_numbers that exist in the same sync batch.
Orphaned payments must cause the entire sync to fail and roll back.

Requires the Rust cross-file validation fix (make build) to pass.
"""

import pytest
from .conftest import (
    DATA_DIR, csv_head, make_invalid_payments_csv,
    get_client, do_sync, upload_to_bank, warehouse_count,
)

pytestmark = pytest.mark.django_db(transaction=True, databases=["default", "warehouse"])

_REBUILD_HINT = "Run 'make build' to compile the Rust cross-file validation fix."


def test_payments_only_sync_fails(clean_db):
    """Uploading payments with NO loans at all must fail."""
    client = get_client("BANK001")

    upload_to_bank("BANK001", "commercial_payments", make_invalid_payments_csv(5))

    r = do_sync(client, "BANK001", "COMMERCIAL")
    assert r.status_code == 422, f"Expected 422, got {r.status_code}. {_REBUILD_HINT}"
    assert warehouse_count(client, "BANK001", "COMMERCIAL", "payments") == 0


def test_payments_with_wrong_loan_ids_fail(clean_db):
    """Payments referencing non-existent loan IDs must be rejected."""
    client = get_client("BANK001")

    upload_to_bank("BANK001", "commercial_loans", csv_head(DATA_DIR / "commercial_credit_masked.csv", 20))
    upload_to_bank("BANK001", "commercial_payments", make_invalid_payments_csv(5))

    r = do_sync(client, "BANK001", "COMMERCIAL")
    assert r.status_code == 422, f"Expected 422, got {r.status_code}. {_REBUILD_HINT}"

    # Transaction must have rolled back — no payments in warehouse.
    assert warehouse_count(client, "BANK001", "COMMERCIAL", "payments") == 0


def test_valid_loans_without_payments_syncs_ok(clean_db):
    """Loans-only sync (no payment file uploaded) is always valid."""
    client = get_client("BANK001")

    upload_to_bank("BANK001", "commercial_loans", csv_head(DATA_DIR / "commercial_credit_masked.csv", 30))

    r = do_sync(client, "BANK001", "COMMERCIAL")
    assert r.status_code == 200, r.data
    assert r.data["status"] == "ok"
    assert warehouse_count(client, "BANK001", "COMMERCIAL") == 30
    assert warehouse_count(client, "BANK001", "COMMERCIAL", "payments") == 0


def test_payment_validation_events_identify_bad_ids(clean_db):
    """Error events from a failed cross-file check must name the offending loan IDs."""
    client = get_client("BANK001")

    upload_to_bank("BANK001", "commercial_loans", csv_head(DATA_DIR / "commercial_credit_masked.csv", 10))
    upload_to_bank("BANK001", "commercial_payments", make_invalid_payments_csv(2))

    r = do_sync(client, "BANK001", "COMMERCIAL")
    assert r.status_code == 422

    events = r.data.get("events", [])
    assert any(e.get("field") == "loan_account_number" for e in events)
    assert any("does not exist" in e.get("message", "") for e in events)
