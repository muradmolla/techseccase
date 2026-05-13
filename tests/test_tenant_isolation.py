"""
Scenario 1 — Multi-tenant isolation.

BANK001 and BANK002 each upload their own commercial loans.
After syncing, each tenant sees only their own data.
Cross-tenant requests are rejected with 403.
"""

import pytest
from .conftest import (
    DATA_DIR, csv_head,
    get_client, do_sync, upload_to_bank, warehouse_count,
)

pytestmark = pytest.mark.django_db(transaction=True, databases=["default", "warehouse"])


def test_each_tenant_sees_only_own_loans(clean_db):
    # BANK001 gets 200 rows, BANK002 gets 50 rows — distinct counts prove isolation.
    bank1_csv = csv_head(DATA_DIR / "commercial_credit_masked.csv", 200)
    bank2_csv = csv_head(DATA_DIR / "commercial_credit_masked.csv", 50)

    upload_to_bank("BANK001", "commercial_loans", bank1_csv)
    upload_to_bank("BANK002", "commercial_loans", bank2_csv)

    client1 = get_client("BANK001")
    client2 = get_client("BANK002")

    r1 = do_sync(client1, "BANK001", "COMMERCIAL")
    r2 = do_sync(client2, "BANK002", "COMMERCIAL")

    assert r1.status_code == 200, r1.data
    assert r2.status_code == 200, r2.data

    count1 = warehouse_count(client1, "BANK001", "COMMERCIAL")
    count2 = warehouse_count(client2, "BANK002", "COMMERCIAL")

    assert count1 == 200, f"BANK001 expected 200, got {count1}"
    assert count2 == 50,  f"BANK002 expected 50, got {count2}"

    # Counts must differ to prove they are independent stores.
    assert count1 != count2


def test_cross_tenant_request_rejected(clean_db):
    """BANK001's JWT must not grant access to BANK002's data endpoint."""
    bank1_csv = csv_head(DATA_DIR / "commercial_credit_masked.csv", 10)
    upload_to_bank("BANK001", "commercial_loans", bank1_csv)

    client1 = get_client("BANK001")
    do_sync(client1, "BANK001", "COMMERCIAL")

    # Authenticated as BANK001, ask for BANK002's data.
    resp = client1.get("/api/data", {"tenant_id": "BANK002", "loan_type": "COMMERCIAL"})
    assert resp.status_code == 403


def test_three_tenants_isolated(clean_db):
    """All three banks can coexist without data bleed."""
    counts = {bank_id: 10 * (i + 1) for i, bank_id in enumerate(["BANK001", "BANK002", "BANK003"])}

    clients = {}
    for bank_id, n in counts.items():
        csv = csv_head(DATA_DIR / "commercial_credit_masked.csv", n)
        upload_to_bank(bank_id, "commercial_loans", csv)
        client = get_client(bank_id)
        r = do_sync(client, bank_id, "COMMERCIAL")
        assert r.status_code == 200, f"{bank_id} sync failed: {r.data}"
        clients[bank_id] = client

    for bank_id, expected in counts.items():
        actual = warehouse_count(clients[bank_id], bank_id, "COMMERCIAL")
        assert actual == expected, f"{bank_id}: expected {expected} loans, got {actual}"
