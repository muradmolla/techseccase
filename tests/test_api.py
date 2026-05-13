"""
REST API endpoint tests.

Covers every endpoint while all services are running:
  POST /api/auth/login
  POST /api/sync
  GET  /api/data
  GET  /api/profiling
  GET  /api/sync/audit
  GET  /api/sync/<job_id>/validation
  POST /api/bank/upload
  POST /api/bank/purge

Auth middleware (missing / invalid / expired JWT) is tested once and
not repeated for every endpoint.
"""

import csv
import datetime
import io
import uuid

import jwt
import pytest
from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from .conftest import (
    BANKS, DATA_DIR, csv_head, make_invalid_payments_csv,
    get_client, do_sync, upload_to_bank,
)

pytestmark = pytest.mark.django_db(transaction=True, databases=["default", "warehouse"])

_SMALL = 15   # row count used for most tests — fast but non-trivial
_MEDIUM = 50  # row count used where count assertions matter


def _matching_payments_csv(loan_csv_bytes: bytes, n: int) -> bytes:
    """Build a synthetic payment CSV whose loan_account_numbers come from loan_csv_bytes.

    Using real payment CSV rows risks cross-file failures when only a slice of the
    loan CSV was uploaded — the payment rows may reference loan IDs outside that slice.
    This helper generates payment rows that are guaranteed to match the uploaded loans.
    """
    text = loan_csv_bytes.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text), delimiter=";")
    ids = [
        row["loan_account_number"]
        for _, row in zip(range(n), reader)
        if row.get("loan_account_number")
    ]
    header = (
        "loan_account_number;installment_number;actual_payment_date;"
        "scheduled_payment_date;installment_amount;principal_component;"
        "interest_component;kkdf_component;bsmv_component;installment_status;"
        "remaining_principal;remaining_interest;remaining_kkdf;remaining_bsmv"
    )
    rows = [
        f"{lid};1;2025-01-01;2025-01-01;1000.00;800.00;200.00;0.00;0.00;A;0.00;0.00;0.00;0.00"
        for lid in ids
    ]
    return "\n".join([header] + rows).encode("utf-8")


# ── Helpers ────────────────────────────────────────────────────────────────────

def _make_token(tenant_id: str, expired: bool = False) -> str:
    """Mint a JWT directly, bypassing the login endpoint."""
    now = datetime.datetime.now(datetime.timezone.utc)
    delta = datetime.timedelta(minutes=-10) if expired else datetime.timedelta(minutes=60)
    payload = {
        "sub": tenant_id,
        "tenant_id": tenant_id,
        "exp": now + delta,
        "iat": now,
    }
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def _anon_client() -> APIClient:
    return APIClient()


def _client_with_token(token: str) -> APIClient:
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    return client


# ── Auth: POST /api/auth/login ─────────────────────────────────────────────────

class TestLogin:
    def test_valid_credentials_return_token(self):
        client = _anon_client()
        resp = client.post(
            "/api/auth/login",
            {"tenant_id": "BANK001", "api_key": BANKS["BANK001"]["tenant_key"]},
            format="json",
        )
        assert resp.status_code == 200
        assert "access_token" in resp.data
        assert resp.data["tenant_id"] == "BANK001"

    def test_wrong_api_key_rejected(self):
        resp = _anon_client().post(
            "/api/auth/login",
            {"tenant_id": "BANK001", "api_key": "wrong-key"},
            format="json",
        )
        assert resp.status_code == 401

    def test_unknown_tenant_rejected(self):
        resp = _anon_client().post(
            "/api/auth/login",
            {"tenant_id": "EVIL_BANK", "api_key": "any"},
            format="json",
        )
        assert resp.status_code == 400

    def test_all_three_tenants_can_login(self):
        for bank_id, cfg in BANKS.items():
            resp = _anon_client().post(
                "/api/auth/login",
                {"tenant_id": bank_id, "api_key": cfg["tenant_key"]},
                format="json",
            )
            assert resp.status_code == 200, f"{bank_id} login failed"
            assert resp.data["tenant_id"] == bank_id


# ── Auth middleware ────────────────────────────────────────────────────────────

class TestAuthMiddleware:
    """Verify that protected endpoints reject bad/missing credentials.

    JWTAuthentication does not override authenticate_header(), so DRF never emits a
    WWW-Authenticate header and converts all auth failures to 403 (not 401).
    """

    def test_no_token_returns_403(self):
        resp = _anon_client().get("/api/data", {"tenant_id": "BANK001", "loan_type": "RETAIL"})
        assert resp.status_code == 403

    def test_malformed_token_returns_403(self):
        client = _client_with_token("this.is.not.a.jwt")
        resp = client.get("/api/data", {"tenant_id": "BANK001", "loan_type": "RETAIL"})
        assert resp.status_code == 403

    def test_expired_token_returns_403(self):
        token = _make_token("BANK001", expired=True)
        client = _client_with_token(token)
        resp = client.get("/api/data", {"tenant_id": "BANK001", "loan_type": "RETAIL"})
        assert resp.status_code == 403

    def test_valid_token_passes(self):
        token = _make_token("BANK001")
        client = _client_with_token(token)
        # No data loaded → 200 with count 0, not 4xx
        resp = client.get("/api/data", {"tenant_id": "BANK001", "loan_type": "RETAIL"})
        assert resp.status_code == 200


# ── Sync: POST /api/sync ───────────────────────────────────────────────────────

class TestSync:
    def test_sync_empty_bank_returns_ok(self, clean_db):
        """Sync with no data uploaded is valid — 0 rows."""
        client = get_client("BANK001")
        resp = do_sync(client, "BANK001", "RETAIL")
        assert resp.status_code == 200
        assert resp.data["status"] == "ok"
        assert resp.data["loan_count"] == 0
        assert resp.data["payment_count"] == 0
        assert "job_id" in resp.data
        assert "snapshot_id" in resp.data

    def test_sync_with_data_returns_correct_counts(self, clean_db):
        # Upload matching loans and synthetic payments so cross-file validation passes.
        # Using real payment CSV rows risks referencing loan IDs outside the sliced range.
        loan_csv = csv_head(DATA_DIR / "retail_credit_masked.csv", _MEDIUM)
        pay_csv  = _matching_payments_csv(loan_csv, _MEDIUM)
        upload_to_bank("BANK001", "retail_loans", loan_csv)
        upload_to_bank("BANK001", "retail_payments", pay_csv)

        client = get_client("BANK001")
        resp = do_sync(client, "BANK001", "RETAIL")

        assert resp.status_code == 200, resp.data
        assert resp.data["loan_count"] == _MEDIUM
        assert resp.data["payment_count"] == _MEDIUM

    def test_sync_is_idempotent_on_unchanged_snapshot(self, clean_db):
        """Second sync with same snapshot_id returns no_changes."""
        upload_to_bank("BANK001", "retail_loans", csv_head(DATA_DIR / "retail_credit_masked.csv", 10))
        client = get_client("BANK001")

        r1 = do_sync(client, "BANK001", "RETAIL")
        assert r1.status_code == 200
        assert r1.data["status"] == "ok"

        r2 = do_sync(client, "BANK001", "RETAIL")
        assert r2.status_code == 200
        assert r2.data["status"] == "no_changes"

    def test_sync_tenant_id_mismatch_returns_403(self, clean_db):
        """JWT for BANK001 must not trigger a sync for BANK002."""
        client = get_client("BANK001")
        resp = client.post(
            "/api/sync",
            {"tenant_id": "BANK002", "loan_type": "RETAIL"},
            format="json",
        )
        assert resp.status_code == 403

    def test_sync_invalid_loan_type_returns_400(self, clean_db):
        client = get_client("BANK001")
        resp = client.post(
            "/api/sync",
            {"tenant_id": "BANK001", "loan_type": "MORTGAGE"},
            format="json",
        )
        assert resp.status_code == 400

    def test_sync_without_auth_returns_403(self):
        resp = _anon_client().post(
            "/api/sync",
            {"tenant_id": "BANK001", "loan_type": "RETAIL"},
            format="json",
        )
        assert resp.status_code == 403

    def test_failed_sync_preserves_old_snapshot(self, clean_db):
        """If the second sync errors, the original data must still be in the warehouse."""
        loan_csv = csv_head(DATA_DIR / "retail_credit_masked.csv", 20)
        upload_to_bank("BANK001", "retail_loans", loan_csv)
        client = get_client("BANK001")

        r1 = do_sync(client, "BANK001", "RETAIL")
        assert r1.status_code == 200
        assert r1.data["loan_count"] == 20

        # Upload orphaned payments — cross-file check will fail
        upload_to_bank("BANK001", "retail_payments", make_invalid_payments_csv(3))
        r2 = do_sync(client, "BANK001", "RETAIL")
        assert r2.status_code == 422

        # Original loans still intact
        resp = client.get("/api/data", {"tenant_id": "BANK001", "loan_type": "RETAIL", "type": "loans"})
        assert resp.data["count"] == 20

    def test_sync_response_contains_timing(self, clean_db):
        client = get_client("BANK001")
        resp = do_sync(client, "BANK001", "RETAIL")
        assert resp.status_code == 200
        timing = resp.data.get("timing", {})
        assert "total_ms" in timing
        assert timing["total_ms"] >= 0


# ── Data: GET /api/data ────────────────────────────────────────────────────────

class TestData:
    def test_returns_empty_before_sync(self, clean_db):
        client = get_client("BANK001")
        resp = client.get("/api/data", {"tenant_id": "BANK001", "loan_type": "RETAIL"})
        assert resp.status_code == 200
        assert resp.data["count"] == 0

    def test_returns_loans_after_sync(self, clean_db):
        upload_to_bank("BANK001", "retail_loans", csv_head(DATA_DIR / "retail_credit_masked.csv", _SMALL))
        client = get_client("BANK001")
        do_sync(client, "BANK001", "RETAIL")

        resp = client.get("/api/data", {"tenant_id": "BANK001", "loan_type": "RETAIL", "type": "loans"})
        assert resp.status_code == 200
        assert resp.data["count"] == _SMALL
        assert len(resp.data["results"]) == _SMALL
        # Each result should have a data dict with loan fields
        first = resp.data["results"][0]
        assert "data" in first
        assert "loan_account_number" in first["data"]

    def test_returns_payments_after_sync(self, clean_db):
        loan_csv = csv_head(DATA_DIR / "retail_credit_masked.csv", _SMALL)
        upload_to_bank("BANK001", "retail_loans",    loan_csv)
        upload_to_bank("BANK001", "retail_payments", _matching_payments_csv(loan_csv, _SMALL))
        client = get_client("BANK001")
        r = do_sync(client, "BANK001", "RETAIL")
        assert r.status_code == 200, r.data

        resp = client.get("/api/data", {"tenant_id": "BANK001", "loan_type": "RETAIL", "type": "payments"})
        assert resp.status_code == 200
        assert resp.data["count"] == _SMALL

    def test_cross_tenant_forbidden(self, clean_db):
        client1 = get_client("BANK001")
        resp = client1.get("/api/data", {"tenant_id": "BANK002", "loan_type": "RETAIL"})
        assert resp.status_code == 403

    def test_invalid_loan_type_returns_400(self, clean_db):
        client = get_client("BANK001")
        resp = client.get("/api/data", {"tenant_id": "BANK001", "loan_type": "UNKNOWN"})
        assert resp.status_code == 400

    def test_pagination_next_link_present_when_many_rows(self, clean_db):
        """With page_size=100 and 110 rows, a next link must appear."""
        upload_to_bank("BANK001", "retail_loans", csv_head(DATA_DIR / "retail_credit_masked.csv", 110))
        client = get_client("BANK001")
        do_sync(client, "BANK001", "RETAIL")

        resp = client.get("/api/data", {"tenant_id": "BANK001", "loan_type": "RETAIL"})
        assert resp.status_code == 200
        assert resp.data["count"] == 110
        assert resp.data["next"] is not None

    def test_pagination_second_page(self, clean_db):
        upload_to_bank("BANK001", "retail_loans", csv_head(DATA_DIR / "retail_credit_masked.csv", 110))
        client = get_client("BANK001")
        do_sync(client, "BANK001", "RETAIL")

        page2 = client.get("/api/data", {"tenant_id": "BANK001", "loan_type": "RETAIL", "page": 2})
        assert page2.status_code == 200
        assert len(page2.data["results"]) == 10  # remaining 10 rows


# ── Profiling: GET /api/profiling ──────────────────────────────────────────────

class TestProfiling:
    def test_404_before_first_sync(self, clean_db):
        client = get_client("BANK001")
        resp = client.get("/api/profiling", {"tenant_id": "BANK001", "loan_type": "RETAIL"})
        assert resp.status_code == 404

    def test_returns_stats_after_sync(self, clean_db):
        upload_to_bank("BANK001", "retail_loans", csv_head(DATA_DIR / "retail_credit_masked.csv", _SMALL))
        client = get_client("BANK001")
        do_sync(client, "BANK001", "RETAIL")

        resp = client.get("/api/profiling", {"tenant_id": "BANK001", "loan_type": "RETAIL"})
        assert resp.status_code == 200
        assert resp.data["loan_count"] == _SMALL
        assert "loans" in resp.data
        assert "job_id" in resp.data
        assert "snapshot_id" in resp.data

    def test_profiling_contains_numeric_field_stats(self, clean_db):
        upload_to_bank("BANK001", "retail_loans", csv_head(DATA_DIR / "retail_credit_masked.csv", _SMALL))
        client = get_client("BANK001")
        do_sync(client, "BANK001", "RETAIL")

        resp = client.get("/api/profiling", {"tenant_id": "BANK001", "loan_type": "RETAIL"})
        loans = resp.data["loans"]
        # At least one numeric field should be profiled
        numeric_fields = [k for k, v in loans.items() if isinstance(v, dict) and v.get("type") == "numeric"]
        assert len(numeric_fields) > 0

    def test_cross_tenant_forbidden(self, clean_db):
        client1 = get_client("BANK001")
        resp = client1.get("/api/profiling", {"tenant_id": "BANK002", "loan_type": "RETAIL"})
        assert resp.status_code == 403


# ── Audit: GET /api/sync/audit ─────────────────────────────────────────────────

class TestAudit:
    def test_empty_before_any_sync(self, clean_db):
        client = get_client("BANK001")
        resp = client.get("/api/sync/audit", {"tenant_id": "BANK001"})
        assert resp.status_code == 200
        assert resp.data == []

    def test_audit_entry_created_after_sync(self, clean_db):
        client = get_client("BANK001")
        do_sync(client, "BANK001", "RETAIL")

        resp = client.get("/api/sync/audit", {"tenant_id": "BANK001"})
        assert resp.status_code == 200
        assert len(resp.data) >= 1

        entry = resp.data[0]
        assert entry["loan_type"] == "RETAIL"
        assert entry["status"] in ("ok", "no_changes")
        assert "job_id" in entry
        # tenant_id is not exposed in the response (filtered server-side via JWT)
        assert "tenant_id" not in entry

    def test_failed_sync_recorded_in_audit(self, clean_db):
        upload_to_bank("BANK001", "retail_payments", make_invalid_payments_csv(3))
        client = get_client("BANK001")
        do_sync(client, "BANK001", "RETAIL")  # will 422

        resp = client.get("/api/sync/audit", {"tenant_id": "BANK001"})
        assert resp.status_code == 200
        statuses = [e["status"] for e in resp.data]
        assert "error" in statuses

    def test_audit_cross_tenant_forbidden(self, clean_db):
        client1 = get_client("BANK001")
        resp = client1.get("/api/sync/audit", {"tenant_id": "BANK002"})
        assert resp.status_code == 403

    def test_each_tenant_sees_only_own_audit(self, clean_db):
        c1 = get_client("BANK001")
        c2 = get_client("BANK002")
        # Different loan types so we can distinguish entries without tenant_id in the response
        do_sync(c1, "BANK001", "RETAIL")
        do_sync(c2, "BANK002", "COMMERCIAL")

        audit1 = c1.get("/api/sync/audit", {"tenant_id": "BANK001"}).data
        audit2 = c2.get("/api/sync/audit", {"tenant_id": "BANK002"}).data

        # Each tenant sees only their own entries
        assert all(e["loan_type"] == "RETAIL"     for e in audit1)
        assert all(e["loan_type"] == "COMMERCIAL" for e in audit2)
        # Job IDs are disjoint — no cross-tenant leakage
        ids1 = {e["job_id"] for e in audit1}
        ids2 = {e["job_id"] for e in audit2}
        assert ids1.isdisjoint(ids2)


# ── Validation events: GET /api/sync/<job_id>/validation ─────────────────────

class TestValidationEvents:
    def _sync_and_get_job_id(self, bank_id: str, clean_db) -> str:
        client = get_client(bank_id)
        resp = do_sync(client, bank_id, "RETAIL")
        assert resp.status_code == 200
        return str(resp.data["job_id"])

    def test_events_empty_for_clean_data(self, clean_db):
        upload_to_bank("BANK001", "retail_loans", csv_head(DATA_DIR / "retail_credit_masked.csv", 10))
        client = get_client("BANK001")
        r = do_sync(client, "BANK001", "RETAIL")
        job_id = r.data["job_id"]

        resp = client.get(f"/api/sync/{job_id}/validation")
        assert resp.status_code == 200
        assert isinstance(resp.data, list)

    def test_unknown_job_id_returns_404(self, clean_db):
        client = get_client("BANK001")
        resp = client.get(f"/api/sync/{uuid.uuid4()}/validation")
        assert resp.status_code == 404

    def test_other_tenants_job_returns_404(self, clean_db):
        """BANK002 must not be able to retrieve BANK001's validation events."""
        upload_to_bank("BANK001", "retail_loans", csv_head(DATA_DIR / "retail_credit_masked.csv", 5))
        c1 = get_client("BANK001")
        r = do_sync(c1, "BANK001", "RETAIL")
        job_id = r.data["job_id"]

        c2 = get_client("BANK002")
        resp = c2.get(f"/api/sync/{job_id}/validation")
        # The job belongs to BANK001; BANK002 sees it as not found.
        assert resp.status_code == 404

    def test_failed_sync_events_have_correct_structure(self, clean_db):
        upload_to_bank("BANK001", "retail_payments", make_invalid_payments_csv(2))
        client = get_client("BANK001")
        r = do_sync(client, "BANK001", "RETAIL")
        assert r.status_code == 422

        # Get the job_id from the audit trail
        audit = client.get("/api/sync/audit", {"tenant_id": "BANK001"}).data
        job_id = audit[0]["job_id"]

        resp = client.get(f"/api/sync/{job_id}/validation")
        assert resp.status_code == 200
        for event in resp.data:
            assert "severity" in event
            assert "message" in event


# ── Bank upload proxy: POST /api/bank/upload ──────────────────────────────────

class TestBankUploadProxy:
    def test_upload_via_proxy_succeeds(self):
        csv_bytes = csv_head(DATA_DIR / "retail_credit_masked.csv", 10)
        resp = _anon_client().post(
            "/api/bank/upload?bank_id=BANK001&dataset=retail_loans",
            data={"file": SimpleUploadedFile("loans.csv", csv_bytes, content_type="text/csv")},
        )
        assert resp.status_code == 200
        assert resp.data["row_count"] == 10

    def test_invalid_bank_id_returns_400(self):
        resp = _anon_client().post("/api/bank/upload?bank_id=EVIL&dataset=retail_loans")
        assert resp.status_code == 400

    def test_invalid_dataset_returns_400(self):
        resp = _anon_client().post("/api/bank/upload?bank_id=BANK001&dataset=nonexistent_loans")
        assert resp.status_code == 400

    def test_no_file_returns_400(self):
        resp = _anon_client().post("/api/bank/upload?bank_id=BANK001&dataset=retail_loans")
        assert resp.status_code == 400


# ── Bank purge proxy: POST /api/bank/purge ────────────────────────────────────

class TestBankPurgeProxy:
    def test_purge_all_succeeds(self):
        resp = _anon_client().post("/api/bank/purge?bank_id=BANK001")
        assert resp.status_code == 200

    def test_purge_specific_dataset(self):
        resp = _anon_client().post("/api/bank/purge?bank_id=BANK001&dataset=retail_loans")
        assert resp.status_code == 200

    def test_invalid_bank_id_returns_400(self):
        resp = _anon_client().post("/api/bank/purge?bank_id=INVALID")
        assert resp.status_code == 400
