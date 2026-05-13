"""
Sync orchestrator — transactional streaming ETL.

Flow:
  1. Open one DB transaction
  2. DELETE old tenant/loan_type rows (invisible to other connections until COMMIT)
  3. Stream NDJSON → Rust (validate/normalise/profile) → COPY chunk into production tables
  4. Accumulate validated loan IDs in a Python set for cross-file check (Pass 2)
  5. COMMIT — or ROLLBACK on any error, which restores old rows via MVCC

Memory budget: one chunk (CHUNK_SIZE rows) at a time in Python.
  - Events: only WARN/ERROR kept; INFO discarded; warnings capped at MAX_WARNINGS.
  - known_loan_ids: Python set (O(1) lookup); never copied into Rust.
"""

import csv as _csv
import datetime as _dt
import io as _io
import json
import time
import uuid
import logging

from django.db import connections, transaction

from .fetcher import get_metadata, stream_loans, stream_payments

logger = logging.getLogger(__name__)

CHUNK_SIZE = 500
MAX_WARNINGS = 50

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

    t0 = time.perf_counter()

    meta = get_metadata(bank_id)
    current_snapshot = meta["snapshot_id"]
    if last_snapshot_id and current_snapshot == last_snapshot_id:
        return {"status": "no_changes", "snapshot_id": current_snapshot, "job_id": job_id}

    t_meta = time.perf_counter()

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
        t_loans_delete = time.perf_counter()

        loan_warnings: list[dict] = []
        loan_warn_count = 0
        loan_profiling: dict = {}
        known_loan_ids: set[str] = set()

        for chunk in _iter_chunks(stream_loans(bank_id, loan_type), CHUNK_SIZE):
            result = _process(chunk, f"{loan_type.lower()}_loan")
            if _has_errors(result):
                raise SyncError(
                    "Loan validation failed",
                    [e for e in result["events"] if e.get("severity") == "ERROR"],
                )
            for e in result["events"]:
                if e.get("severity") == "WARN":
                    loan_warn_count += 1
                    if len(loan_warnings) < MAX_WARNINGS:
                        loan_warnings.append(e)
            _merge_profiling(loan_profiling, result.get("profiling", {}))
            _insert(conn, "warehouse_loanrecord", tenant_id, loan_type, result["rows"])
            for row in result["rows"]:
                lid = row.get("loan_account_number")
                if lid:
                    known_loan_ids.add(lid)

        t_loans_done = time.perf_counter()

        # ── Pass 2: replace payments ───────────────────────────────────────────
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM warehouse_paymentrecord WHERE tenant_id=%s AND loan_type=%s",
                [tenant_id, loan_type],
            )
        t_pays_delete = time.perf_counter()

        pay_warnings: list[dict] = []
        pay_warn_count = 0
        pay_profiling: dict = {}

        for chunk in _iter_chunks(stream_payments(bank_id, loan_type), CHUNK_SIZE):
            result = _process(chunk, f"{loan_type.lower()}_payment")
            if _has_errors(result):
                raise SyncError(
                    "Payment validation failed",
                    [e for e in result["events"] if e.get("severity") == "ERROR"],
                )

            # Cross-file check: every payment must reference a known loan ID.
            # Done here with a Python set — avoids passing 1.4M IDs into Rust per chunk.
            cross_errors = []
            valid_rows = []
            for row in result["rows"]:
                lid = row.get("loan_account_number")
                if lid not in known_loan_ids:
                    cross_errors.append({
                        "severity": "ERROR",
                        "field": "loan_account_number",
                        "message": "payment references loan_account_number that does not exist",
                        "raw_value": lid or "",
                    })
                else:
                    valid_rows.append(row)
            if cross_errors:
                raise SyncError("Payment validation failed", cross_errors)

            for e in result["events"]:
                if e.get("severity") == "WARN":
                    pay_warn_count += 1
                    if len(pay_warnings) < MAX_WARNINGS:
                        pay_warnings.append(e)
            _merge_profiling(pay_profiling, result.get("profiling", {}))
            _insert(conn, "warehouse_paymentrecord", tenant_id, loan_type, valid_rows)

        t_pays_done = time.perf_counter()

        loan_count, pay_count = _counts(conn, tenant_id, loan_type)
        t_counts = time.perf_counter()

        # COMMIT — or ROLLBACK on exception, restoring the deleted rows

    t_end = time.perf_counter()

    def ms(a, b):
        return round((b - a) * 1000)

    timing = {
        "total_ms":            ms(t0, t_end),
        "metadata_ms":         ms(t0, t_meta),
        "loans_delete_ms":     ms(t_meta, t_loans_delete),
        "loans_process_ms":    ms(t_loans_delete, t_loans_done),
        "payments_delete_ms":  ms(t_loans_done, t_pays_delete),
        "payments_process_ms": ms(t_pays_delete, t_pays_done),
        "counts_ms":           ms(t_pays_done, t_counts),
    }

    all_warnings = loan_warnings + pay_warnings
    return {
        "status": "ok",
        "job_id": job_id,
        "snapshot_id": current_snapshot,
        "loan_count": loan_count,
        "payment_count": pay_count,
        "warning_count": loan_warn_count + pay_warn_count,
        "warnings": all_warnings,
        "profiling": {"loans": loan_profiling, "payments": pay_profiling},
        "timing": timing,
    }


# ── Insert helper ──────────────────────────────────────────────────────────────

def _insert(conn, table: str, tenant_id: str, loan_type: str, rows: list[dict]) -> None:
    if not rows:
        return
    now = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f+00")
    buf = _io.StringIO()
    writer = _csv.writer(buf)
    for row in rows:
        writer.writerow([tenant_id, loan_type, json.dumps(row, ensure_ascii=False), now])
    buf.seek(0)
    with conn.cursor() as cur:
        # COPY generates ~3× less WAL than multi-row INSERT for large batches;
        # cur.cursor is the raw psycopg2 cursor behind Django's CursorWrapper.
        cur.cursor.copy_expert(
            f'COPY "{table}" (tenant_id, loan_type, data, created_at) FROM STDIN WITH (FORMAT csv)',
            buf,
        )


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


def _process(lines: list[str], loan_type: str) -> dict:
    if RUST_AVAILABLE:
        return adapter_core.process_rows(lines, loan_type)
    return _python_fallback(lines, loan_type)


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


def _python_fallback(lines: list[str], loan_type: str) -> dict:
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
