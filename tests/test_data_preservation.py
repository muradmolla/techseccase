"""
Scenario 4 — Data preservation on failed sync.

Upload valid data and sync successfully.
Then attempt to sync with invalid data (payments referencing non-existent loans).
The sync must fail and the warehouse must still contain the original valid data.
"""

import pytest
from .conftest import (
    DATA_DIR, csv_head, make_invalid_payments_csv,
    get_client, do_sync, upload_to_bank, warehouse_count,
)

pytestmark = pytest.mark.django_db(transaction=True, databases=["default", "warehouse"])


def test_old_loans_preserved_after_failed_sync(clean_db):
    """
    Step 1: valid loans → sync (ok, 100 loans).
    Step 2: valid loans + invalid payments → sync (fail, payment validation error).
    Step 3: warehouse still has 100 loans from step 1.

    Requires the Rust validator fix (make build) so invalid payments emit ERROR.
    """
    client = get_client("BANK001")
    loans_csv = csv_head(DATA_DIR / "commercial_credit_masked.csv", 100)

    # Step 1: valid loans only.
    upload_to_bank("BANK001", "commercial_loans", loans_csv)
    r = do_sync(client, "BANK001", "COMMERCIAL")
    assert r.status_code == 200, f"Step 1 sync failed: {r.data}"
    assert warehouse_count(client, "BANK001", "COMMERCIAL") == 100

    # Step 2: upload same valid loans + invalid payments.
    upload_to_bank("BANK001", "commercial_loans", loans_csv)
    upload_to_bank("BANK001", "commercial_payments", make_invalid_payments_csv(10))

    r = do_sync(client, "BANK001", "COMMERCIAL")
    assert r.status_code == 422, (
        f"Expected 422 for invalid payments, got {r.status_code}. "
        "Did you run 'make build' after the Rust cross-file validation fix?"
    )

    # Step 3: warehouse unchanged.
    count = warehouse_count(client, "BANK001", "COMMERCIAL")
    assert count == 100, f"Old data not preserved — got {count} loans after failed sync"


def test_failed_sync_leaves_no_partial_data(clean_db):
    """Warehouse must be entirely empty if the very first sync fails."""
    client = get_client("BANK001")
    loans_csv = csv_head(DATA_DIR / "commercial_credit_masked.csv", 50)

    upload_to_bank("BANK001", "commercial_loans", loans_csv)
    upload_to_bank("BANK001", "commercial_payments", make_invalid_payments_csv(5))

    r = do_sync(client, "BANK001", "COMMERCIAL")
    assert r.status_code == 422, (
        f"Expected 422, got {r.status_code}. Rust rebuild may be needed."
    )

    # No partial writes — warehouse must be empty.
    assert warehouse_count(client, "BANK001", "COMMERCIAL") == 0
    assert warehouse_count(client, "BANK001", "COMMERCIAL", "payments") == 0


def test_error_response_includes_failing_loan_ids(clean_db):
    """The 422 response must include events identifying which loan IDs failed."""
    client = get_client("BANK001")

    upload_to_bank("BANK001", "commercial_loans", csv_head(DATA_DIR / "commercial_credit_masked.csv", 10))
    upload_to_bank("BANK001", "commercial_payments", make_invalid_payments_csv(3))

    r = do_sync(client, "BANK001", "COMMERCIAL")
    assert r.status_code == 422

    events = r.data.get("events", [])
    assert len(events) > 0, "422 response should include validation events"

    error_events = [e for e in events if e.get("severity") == "ERROR"]
    assert len(error_events) > 0

    raw_values = {e.get("raw_value", "") for e in error_events}
    assert any("LOAN_GHOST" in rv for rv in raw_values), (
        f"Expected LOAN_GHOST_* IDs in error events, got: {raw_values}"
    )
