"""
Sync orchestrator — runs the full ETL pipeline for one (tenant_id, loan_type) pair.

Called synchronously from the Django view (POST /api/sync).
"""

import uuid
import logging
from typing import Any

from django.db import connections, transaction

from .fetcher import get_metadata, stream_loans, stream_payments

logger = logging.getLogger(__name__)

try:
    import adapter_core  # Rust PyO3 extension
    RUST_AVAILABLE = True
except ImportError:
    RUST_AVAILABLE = False
    logger.warning("adapter_core Rust extension not available — using Python fallback")


def run_sync(tenant_id: str, loan_type: str, last_snapshot_id: str | None = None) -> dict:
    """
    Full sync pipeline.
    Returns a result dict with keys: status, counts, warnings, snapshot_id, job_id.
    Raises SyncError on hard failures (validation ERROR severity).
    """
    bank_id = _bank_for_tenant(tenant_id)
    job_id = str(uuid.uuid4())

    # 1. Check snapshot_id — skip if unchanged
    meta = get_metadata(bank_id)
    current_snapshot = meta["snapshot_id"]
    if last_snapshot_id and current_snapshot == last_snapshot_id:
        return {"status": "no_changes", "snapshot_id": current_snapshot, "job_id": job_id}

    loan_key = f"{loan_type.lower()}_loans"
    payment_key = f"{loan_type.lower()}_payments"

    # 2. Stream + process loans
    loan_lines = list(stream_loans(bank_id, loan_type))
    loan_result = _process(loan_lines, f"{loan_type.lower()}_loan", known_loan_ids=None)
    if _has_errors(loan_result):
        raise SyncError("Loan validation failed", loan_result["events"])

    known_loan_ids = [r["loan_account_number"] for r in loan_result["rows"] if "loan_account_number" in r]

    # 3. Stream + process payments
    pay_lines = list(stream_payments(bank_id, loan_type))
    pay_result = _process(pay_lines, f"{loan_type.lower()}_payment", known_loan_ids=known_loan_ids)
    if _has_errors(pay_result):
        raise SyncError("Payment validation failed", pay_result["events"])

    # 4. Atomic warehouse swap
    staging_suffix = job_id.replace("-", "")
    _atomic_swap(
        tenant_id=tenant_id,
        loan_type=loan_type,
        loan_rows=loan_result["rows"],
        payment_rows=pay_result["rows"],
        staging_suffix=staging_suffix,
    )

    all_events = loan_result["events"] + pay_result["events"]
    warnings = [e for e in all_events if e.get("severity") == "WARN"]

    return {
        "status": "ok",
        "job_id": job_id,
        "snapshot_id": current_snapshot,
        "loan_count": len(loan_result["rows"]),
        "payment_count": len(pay_result["rows"]),
        "warning_count": len(warnings),
        "warnings": warnings[:50],  # cap for response size
        "profiling": {
            "loans": loan_result.get("profiling", {}),
            "payments": pay_result.get("profiling", {}),
        },
    }


def _process(lines: list[str], loan_type: str, known_loan_ids: list[str] | None) -> dict:
    if RUST_AVAILABLE:
        return adapter_core.process_rows(lines, loan_type, known_loan_ids)
    return _python_fallback(lines, loan_type, known_loan_ids)


def _has_errors(result: dict) -> bool:
    return any(e.get("severity") == "ERROR" for e in result.get("events", []))


def _atomic_swap(
    tenant_id: str,
    loan_type: str,
    loan_rows: list[dict],
    payment_rows: list[dict],
    staging_suffix: str,
) -> None:
    """Delete old rows for (tenant, loan_type), insert new from staging — all in one transaction."""
    from warehouse.models import LoanRecord, PaymentRecord  # avoid circular import at module load

    with transaction.atomic(using="warehouse"):
        # Set RLS session variable
        conn = connections["warehouse"]
        with conn.cursor() as cur:
            cur.execute("SET LOCAL app.current_tenant = %s", [tenant_id])

        # Delete old snapshot
        LoanRecord.objects.using("warehouse").filter(
            tenant_id=tenant_id, loan_type=loan_type
        ).delete()
        PaymentRecord.objects.using("warehouse").filter(
            tenant_id=tenant_id, loan_type=loan_type
        ).delete()

        # Bulk insert new rows
        loan_objs = [
            LoanRecord(tenant_id=tenant_id, loan_type=loan_type, data=row)
            for row in loan_rows
        ]
        payment_objs = [
            PaymentRecord(tenant_id=tenant_id, loan_type=loan_type, data=row)
            for row in payment_rows
        ]

        LoanRecord.objects.using("warehouse").bulk_create(loan_objs, batch_size=500)
        PaymentRecord.objects.using("warehouse").bulk_create(payment_objs, batch_size=500)


def _bank_for_tenant(tenant_id: str) -> str:
    mapping = {"BANK001": "BANK001", "BANK002": "BANK002", "BANK003": "BANK003"}
    bank = mapping.get(tenant_id)
    if not bank:
        raise SyncError(f"Unknown tenant_id: {tenant_id}", [])
    return bank


def _python_fallback(lines: list[str], loan_type: str, known_loan_ids: list[str] | None) -> dict:
    """Minimal Python fallback when Rust extension is unavailable."""
    import json
    rows, events = [], []
    for i, line in enumerate(lines):
        try:
            rows.append(json.loads(line))
        except Exception as e:
            events.append({"severity": "ERROR", "line": i + 1, "message": str(e)})
    return {"rows": rows, "events": events, "profiling": {}}


class SyncError(Exception):
    def __init__(self, message: str, events: list):
        super().__init__(message)
        self.events = events
