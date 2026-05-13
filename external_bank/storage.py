"""Atomic JSON file storage for the bank simulator."""

import json
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Any

_lock = threading.Lock()


def _snapshot_path(data_dir: str) -> Path:
    return Path(data_dir) / "snapshot.json"


def load(data_dir: str) -> dict:
    path = _snapshot_path(data_dir)
    if path.exists():
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return {
        "bank_id": os.environ.get("BANK_ID", "BANK000"),
        "snapshot_id": f"initial-{uuid.uuid4()}",
        "generated_at": _now(),
        "datasets": {
            "retail_loans": [],
            "retail_payments": [],
            "commercial_loans": [],
            "commercial_payments": [],
        },
    }


def save(data_dir: str, data: dict) -> None:
    path = _snapshot_path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, path)  # atomic on POSIX and Windows (same volume)


def bump_snapshot(data: dict) -> dict:
    data["snapshot_id"] = f"{_now()}-{uuid.uuid4()}"
    data["generated_at"] = _now()
    return data


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


class Store:
    """In-memory store backed by an atomic JSON file."""

    def __init__(self, data_dir: str):
        self._data_dir = data_dir
        with _lock:
            self._data = load(data_dir)

    @property
    def snapshot_id(self) -> str:
        return self._data["snapshot_id"]

    def metadata(self) -> dict:
        ds = self._data["datasets"]
        return {
            "bank_id": self._data["bank_id"],
            "snapshot_id": self._data["snapshot_id"],
            "generated_at": self._data["generated_at"],
            "row_counts": {k: len(v) for k, v in ds.items()},
        }

    def get_dataset(self, key: str) -> list:
        return self._data["datasets"].get(key, [])

    def replace_dataset(self, key: str, rows: list[dict]) -> None:
        with _lock:
            self._data["datasets"][key] = rows
            bump_snapshot(self._data)
            save(self._data_dir, self._data)

    def patch_dataset(self, key: str, rows: list[dict]) -> None:
        """Append/replace rows by loan_account_number."""
        with _lock:
            existing = {r["loan_account_number"]: r for r in self._data["datasets"].get(key, [])}
            for row in rows:
                lid = row.get("loan_account_number")
                if lid:
                    existing[lid] = row
            self._data["datasets"][key] = list(existing.values())
            bump_snapshot(self._data)
            save(self._data_dir, self._data)
