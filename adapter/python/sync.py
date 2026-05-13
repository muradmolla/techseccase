"""
Sync orchestrator — transactional streaming ETL.

Flow:
  1. Open one DB transaction
  2. DELETE old tenant/loan_type rows (invisible to other connections until COMMIT)
  3. Stream NDJSON → Rust (validate/normalise/profile) → INSERT chunk directly into production tables
  4. Query loan IDs from production table (within same transaction) for cross-file check
  5. Same for payments
  6. COMMIT — or ROLLBACK on any error, which restores old rows via MVCC

Memory budget: one chunk (CHUNK_SIZE rows) at a time in Python.
"""

import json
import uuid
import logging

from django.db import connections, transaction

from .fetcher import get_metadata, stream_loans, stream_payments

logger = logging.getLogger(__name__)

CHUNK_SIZE = 500

try:
    import adapter_core
    RUST_AVAILABLE = True
except ImportError:
    RUST_AVAILABLE = False
    logger.warning("adapter_core Rust extension not available — using Python fallback")


def run_sync(tenant_id: str, loan_type: str, last_snapshot_id: str | None = None) -> dict:
    """
    Full sync pipeline. Raises SyncError on ERROR-severity validation failures.
    Returns result dict with: status, job_id, snapshot_id, counts, warnings, profiling.
    """
    bank_id = _bank_for_tenant(tenant_id)
    job_id = uuid.uuid4().hex

    meta = get_metadata(bank_id)
    current_snapshot = meta["snapshot_id"]
    if last_snapshot_id and current_snapshot == last_snapshot_id:
        return {"status": "no_changes", "snapshot_id": current_snapshot, "job_id": job_id}

    conn = connections["warehouse"]

    with transaction.atomic(using="warehouse"):
        # RLS: scope tenant to this transaction
        with conn.cursor() as cur:
            cur.execute("SET LOCAL app.current_tenant = %s", [tenant_id])

        # ── Pass 1: replace loans ──────────────────────────────────────────────
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM warehouse_loanrecord WHERE tenant_id=%s AND loan_type=%s",
                [tenant_id, loan_type],
            )

        loan_events: list[dict] = []
        loan_profiling: dict = {}

        for chunk in _iter_chunks(stream_loans(bank_id, loan_type), CHUNK_SIZE):
            result = _process(chunk, f"{loan_type.lower()}_loan", known_loan_ids=None)
            if _has_errors(result):
                raise SyncError("Loan validation failed", result["events"])
            loan_events.extend(result["events"])
            _merge_profiling(loan_profiling, result.get("profiling", {}))
            _insert(conn, "warehouse_loanrecord", tenant_id, loan_type, result["rows"])

        # Cross-file IDs come from the DB within the transaction — no Python accumulator
        known_loan_ids = _fetch_loan_ids(conn, tenant_id, loan_type)

        # ── Pass 2: replace payments ───────────────────────────────────────────
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM warehouse_paymentrecord WHERE tenant_id=%s AND loan_type=%s",
                [tenant_id, loan_type],
            )

        pay_events: list[dict] = []
        pay_profiling: dict = {}

        for chunk in _iter_chunks(stream_payments(bank_id, loan_type), CHUNK_SIZE):
            result = _process(chunk, f"{loan_type.lower()}_payment", known_loan_ids=known_loan_ids)
            if _has_errors(result):
                raise SyncError("Payment validation failed", result["events"])
            pay_events.extend(result["events"])
            _merge_profiling(pay_profiling, result.get("profiling", {}))
            _insert(conn, "warehouse_paymentrecord", tenant_id, loan_type, result["rows"])

        loan_count, pay_count = _counts(conn, tenant_id, loan_type)

        # COMMIT — or ROLLBACK on exception, restoring the deleted rows

    all_events = loan_events + pay_events
    warnings = [e for e in all_events if e.get("severity") == "WARN"]

    return {
        "status": "ok",
        "job_id": job_id,
        "snapshot_id": current_snapshot,
        "loan_count": loan_count,
        "payment_count": pay_count,
        "warning_count": len(warnings),
        "warnings": warnings[:50],
        "profiling": {"loans": loan_profiling, "payments": pay_profiling},
    }


# ── Insert helper ──────────────────────────────────────────────────────────────

def _insert(conn, table: str, tenant_id: str, loan_type: str, rows: list[dict]) -> None:
    if not rows:
        return
    placeholders = ",".join(["(%s,%s,%s::jsonb,NOW())"] * len(rows))
    params = [v for row in rows for v in (tenant_id, loan_type, json.dumps(row, ensure_ascii=False))]
    with conn.cursor() as cur:
        cur.execute(
            f'INSERT INTO "{table}" (tenant_id, loan_type, data, created_at) VALUES {placeholders}',
            params,
        )


def _fetch_loan_ids(conn, tenant_id: str, loan_type: str) -> list[str]:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT data->>'loan_account_number' FROM warehouse_loanrecord"
            " WHERE tenant_id=%s AND loan_type=%s",
            [tenant_id, loan_type],
        )
        return [row[0] for row in cur.fetchall() if row[0]]


def _counts(conn, tenant_id: str, loan_type: str) -> tuple[int, int]:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT COUNT(*) FROM warehouse_loanrecord WHERE tenant_id=%s AND loan_type=%s",
            [tenant_id, loan_type],
        )
        loans = cur.fetchone()[0]
        cur.execute(
            "SELECT COUNT(*) FROM warehouse_paymentrecord WHERE tenant_id=%s AND loan_type=%s",
            [tenant_id, loan_type],
        )
        pays = cur.fetchone()[0]
    return loans, pays


# ── Processing ─────────────────────────────────────────────────────────────────

def _iter_chunks(lines_iter, size: int):
    chunk: list[str] = []
    for line in lines_iter:
        chunk.append(line)
        if len(chunk) >= size:
            yield chunk
            chunk = []
    if chunk:
        yield chunk


def _process(lines: list[str], loan_type: str, known_loan_ids: list[str] | None) -> dict:
    if RUST_AVAILABLE:
        return adapter_core.process_rows(lines, loan_type, known_loan_ids)
    return _python_fallback(lines, loan_type, known_loan_ids)


def _has_errors(result: dict) -> bool:
    return any(e.get("severity") == "ERROR" for e in result.get("events", []))


def _merge_profiling(base: dict, incoming: dict) -> None:
    base.update(incoming)


# ── Misc ───────────────────────────────────────────────────────────────────────

def _bank_for_tenant(tenant_id: str) -> str:
    mapping = {"BANK001": "BANK001", "BANK002": "BANK002", "BANK003": "BANK003"}
    bank = mapping.get(tenant_id)
    if not bank:
        raise SyncError(f"Unknown tenant_id: {tenant_id}", [])
    return bank


def _python_fallback(lines: list[str], loan_type: str, known_loan_ids: list[str] | None) -> dict:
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
