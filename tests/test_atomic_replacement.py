"""
Scenario 3 — Atomic replacement.

Upload N loans, sync → warehouse has N.
Upload M loans (M ≠ N), sync → warehouse has M, not N+M.
Old data is fully replaced, never accumulated.
"""

import pytest
from .conftest import (
    DATA_DIR, csv_head,
    get_client, do_sync, upload_to_bank, warehouse_count,
)

pytestmark = pytest.mark.django_db(transaction=True, databases=["default", "warehouse"])


def test_second_sync_replaces_not_appends(clean_db):
    client = get_client("BANK001")

    # First upload: 100 rows.
    upload_to_bank("BANK001", "commercial_loans", csv_head(DATA_DIR / "commercial_credit_masked.csv", 100))
    r = do_sync(client, "BANK001", "COMMERCIAL")
    assert r.status_code == 200, r.data
    assert warehouse_count(client, "BANK001", "COMMERCIAL") == 100

    # Second upload: 300 rows. Snapshot bumps → sync proceeds.
    upload_to_bank("BANK001", "commercial_loans", csv_head(DATA_DIR / "commercial_credit_masked.csv", 300))
    r = do_sync(client, "BANK001", "COMMERCIAL")
    assert r.status_code == 200, r.data

    count = warehouse_count(client, "BANK001", "COMMERCIAL")
    assert count == 300, f"Expected 300 after replacement, got {count} (append bug?)"


def test_smaller_dataset_replaces_larger(clean_db):
    """Syncing fewer rows should shrink the warehouse, not leave orphans."""
    client = get_client("BANK001")

    upload_to_bank("BANK001", "commercial_loans", csv_head(DATA_DIR / "commercial_credit_masked.csv", 500))
    r = do_sync(client, "BANK001", "COMMERCIAL")
    assert r.status_code == 200
    assert warehouse_count(client, "BANK001", "COMMERCIAL") == 500

    upload_to_bank("BANK001", "commercial_loans", csv_head(DATA_DIR / "commercial_credit_masked.csv", 20))
    r = do_sync(client, "BANK001", "COMMERCIAL")
    assert r.status_code == 200

    count = warehouse_count(client, "BANK001", "COMMERCIAL")
    assert count == 20, f"Expected 20, got {count}"


def test_idempotent_when_snapshot_unchanged(clean_db):
    """Re-syncing without a bank upload returns no_changes."""
    client = get_client("BANK001")

    upload_to_bank("BANK001", "commercial_loans", csv_head(DATA_DIR / "commercial_credit_masked.csv", 50))
    r1 = do_sync(client, "BANK001", "COMMERCIAL")
    assert r1.status_code == 200
    assert r1.data["status"] == "ok"

    # Second sync with same snapshot_id → idempotent.
    r2 = do_sync(client, "BANK001", "COMMERCIAL")
    assert r2.status_code == 200
    assert r2.data["status"] == "no_changes"

    # Row count unchanged.
    assert warehouse_count(client, "BANK001", "COMMERCIAL") == 50
