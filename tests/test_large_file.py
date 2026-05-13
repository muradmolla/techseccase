"""
Large file handling — 200 MB CSV.

Generates a temporary CSV at test runtime by repeating rows from the source
file with unique loan_account_numbers until the target size is reached.
The file is written line-by-line to disk (not held in memory) and uploaded
to the bank simulator via streaming.  The sync pipeline processes it in
CHUNK_SIZE=500 windows, so Python memory stays flat regardless of file size.
"""

import os
from pathlib import Path

import httpx
import pytest

from .conftest import DATA_DIR, BANK_URLS, BANKS, get_client, do_sync, warehouse_count

TARGET_BYTES = 200 * 1024 * 1024  # 200 MB

pytestmark = [
    pytest.mark.django_db(transaction=True, databases=["default", "warehouse"]),
    pytest.mark.large_file,
]


# ── CSV builder ────────────────────────────────────────────────────────────────

def _build_large_csv(source: Path, dest: Path, target_bytes: int) -> int:
    """
    Write a duplicate-row CSV to dest with unique loan_account_numbers until
    ~target_bytes on disk.  Returns the number of data rows written.
    Writes line-by-line so peak Python memory ≈ one row, not the full file.
    """
    lines = source.read_text(encoding="utf-8-sig").splitlines()
    header = lines[0]
    data_rows = [l for l in lines[1:] if l.strip()]

    cols = header.split(";")
    lan_idx = cols.index("loan_account_number")

    written = 0
    total_bytes = 0
    counter = 0

    with dest.open("w", encoding="utf-8", buffering=1 << 20) as out:  # 1 MB write buffer
        out.write(header + "\n")
        total_bytes += len((header + "\n").encode())

        while total_bytes < target_bytes:
            for row in data_rows:
                fields = row.split(";")
                fields[lan_idx] = f"LOAN_GEN_{counter:08d}"
                line = ";".join(fields) + "\n"
                out.write(line)
                total_bytes += len(line.encode())
                counter += 1
                written += 1
                if total_bytes >= target_bytes:
                    break

    return written


# ── Test ───────────────────────────────────────────────────────────────────────

def test_200mb_file_handling(clean_db, tmp_path):
    """
    End-to-end: generate ~200 MB CSV → upload to bank → sync → verify row count.
    The sync pipeline must complete successfully and the warehouse must contain
    exactly as many rows as were written to the CSV.
    """
    large_csv = tmp_path / "large_loans.csv"

    print(f"\nGenerating ~200 MB CSV at {large_csv} …")
    row_count = _build_large_csv(
        DATA_DIR / "commercial_credit_masked.csv",
        large_csv,
        TARGET_BYTES,
    )
    actual_mb = large_csv.stat().st_size / 1024 / 1024
    print(f"Generated {row_count:,} rows  ({actual_mb:.1f} MB)")

    assert large_csv.stat().st_size >= TARGET_BYTES, "Generated file is smaller than 200 MB"

    # Upload directly to the bank simulator, streaming from the file so the
    # test process never holds the full 200 MB in Python memory.
    bank_url = BANK_URLS["BANK001"]
    bank_key = BANKS["BANK001"]["bank_key"]
    print("Uploading to bank simulator …")
    with open(large_csv, "rb") as fh:
        resp = httpx.post(
            f"{bank_url}/admin/upload",
            params={"dataset": "commercial_loans"},
            headers={"X-API-Key": bank_key},
            files={"file": ("large_loans.csv", fh, "text/csv")},
            timeout=300,
        )
    resp.raise_for_status()
    assert resp.json()["row_count"] == row_count

    # Sync — the adapter streams in CHUNK_SIZE=500 windows; Python memory stays flat.
    print(f"Syncing {row_count:,} rows …")
    client = get_client("BANK001")
    r = do_sync(client, "BANK001", "COMMERCIAL")

    assert r.status_code == 200, f"Sync failed: {r.data}"
    assert r.data["status"] == "ok"
    assert r.data["loan_count"] == row_count, (
        f"Warehouse loan count {r.data['loan_count']} ≠ uploaded {row_count}"
    )
    assert r.data["warning_count"] == 0

    # Verify via the data API (pagination gives us the total count).
    wh_count = warehouse_count(client, "BANK001", "COMMERCIAL")
    assert wh_count == row_count, f"warehouse_count {wh_count} ≠ {row_count}"

    print(f"OK — {row_count:,} rows round-tripped through the 200 MB pipeline.")
