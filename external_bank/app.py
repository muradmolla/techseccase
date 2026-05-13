"""
Bank Simulator — FastAPI application.

Environment variables:
  BANK_ID        e.g. BANK001
  BANK_API_KEY   secret key for X-API-Key header
  BANK_PORT      port (set in Dockerfile CMD)
  BANK_DATA_DIR  directory for snapshot.json
"""

import csv
import io
import json
import os
from typing import Optional

from fastapi import Depends, FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import StreamingResponse

from storage import Store

BANK_ID = os.environ.get("BANK_ID", "BANK000")
BANK_API_KEY = os.environ.get("BANK_API_KEY", "dev-key")
BANK_DATA_DIR = os.environ.get("BANK_DATA_DIR", "/app/data")

app = FastAPI(title=f"Bank Simulator — {BANK_ID}")
store = Store(BANK_DATA_DIR)

DATASET_KEYS = {
    ("RETAIL", "loans"): "retail_loans",
    ("RETAIL", "payments"): "retail_payments",
    ("COMMERCIAL", "loans"): "commercial_loans",
    ("COMMERCIAL", "payments"): "commercial_payments",
}


# ── Auth ───────────────────────────────────────────────────────────────────────
def require_api_key(request: Request) -> None:
    key = request.headers.get("X-API-Key", "")
    if key != BANK_API_KEY:
        raise HTTPException(status_code=401, detail="Invalid API key")


# ── Health ─────────────────────────────────────────────────────────────────────
@app.get("/health")
def health():
    return {"status": "ok", "bank_id": BANK_ID}


# ── Snapshot metadata ──────────────────────────────────────────────────────────
@app.get("/snapshot/metadata", dependencies=[Depends(require_api_key)])
def snapshot_metadata():
    return store.metadata()


# ── NDJSON streaming data endpoints ───────────────────────────────────────────
def _ndjson_stream(rows: list[dict]):
    for row in rows:
        yield json.dumps(row, ensure_ascii=False) + "\n"


@app.get("/loans", dependencies=[Depends(require_api_key)])
def get_loans(type: str = Query(..., description="RETAIL or COMMERCIAL")):
    key = DATASET_KEYS.get((type.upper(), "loans"))
    if key is None:
        raise HTTPException(status_code=400, detail="type must be RETAIL or COMMERCIAL")
    rows = store.get_dataset(key)
    return StreamingResponse(_ndjson_stream(rows), media_type="application/x-ndjson")


@app.get("/payments", dependencies=[Depends(require_api_key)])
def get_payments(type: str = Query(..., description="RETAIL or COMMERCIAL")):
    key = DATASET_KEYS.get((type.upper(), "payments"))
    if key is None:
        raise HTTPException(status_code=400, detail="type must be RETAIL or COMMERCIAL")
    rows = store.get_dataset(key)
    return StreamingResponse(_ndjson_stream(rows), media_type="application/x-ndjson")


# ── Admin: upload CSV ──────────────────────────────────────────────────────────
@app.post("/admin/upload", dependencies=[Depends(require_api_key)])
async def upload_csv(
    file: UploadFile = File(...),
    dataset: str = Query(..., description="retail_loans|retail_payments|commercial_loans|commercial_payments"),
):
    if dataset not in ("retail_loans", "retail_payments", "commercial_loans", "commercial_payments"):
        raise HTTPException(status_code=400, detail="invalid dataset name")

    # Stream-parse directly — avoids loading 200 MB as a Python str
    wrapper = io.TextIOWrapper(file.file, encoding="utf-8-sig")
    reader = csv.DictReader(wrapper, delimiter=";")
    rows = [dict(row) for row in reader]
    wrapper.detach()  # don't close the underlying UploadFile on GC

    store.replace_dataset(dataset, rows)
    return {
        "status": "ok",
        "dataset": dataset,
        "row_count": len(rows),
        "snapshot_id": store.snapshot_id,
    }


# ── Admin: purge datasets ─────────────────────────────────────────────────────
@app.post("/admin/purge", dependencies=[Depends(require_api_key)])
def purge_datasets(dataset: Optional[str] = Query(None)):
    valid = {"retail_loans", "retail_payments", "commercial_loans", "commercial_payments"}
    if dataset is not None:
        if dataset not in valid:
            raise HTTPException(status_code=400, detail="invalid dataset name")
        targets = [dataset]
    else:
        targets = list(valid)

    for key in targets:
        store.replace_dataset(key, [])

    return {
        "status": "ok",
        "purged": targets,
        "snapshot_id": store.snapshot_id,
    }


# ── Admin: patch (simulate update) ────────────────────────────────────────────
@app.post("/admin/patch", dependencies=[Depends(require_api_key)])
async def patch_dataset(request: Request, dataset: str = Query(...)):
    if dataset not in ("retail_loans", "retail_payments", "commercial_loans", "commercial_payments"):
        raise HTTPException(status_code=400, detail="invalid dataset name")

    body = await request.json()
    rows = body if isinstance(body, list) else [body]
    store.patch_dataset(dataset, rows)
    return {
        "status": "ok",
        "patched": len(rows),
        "snapshot_id": store.snapshot_id,
    }
