"""HTTP client for bank simulators — yields NDJSON lines from streaming endpoints."""

import os
from typing import Generator

import httpx

BANK_CONFIG: dict[str, dict] = {
    "BANK001": {"url": os.environ.get("BANK001_URL", "http://bank001:8001"), "api_key": os.environ.get("BANK001_API_KEY", "")},
    "BANK002": {"url": os.environ.get("BANK002_URL", "http://bank002:8002"), "api_key": os.environ.get("BANK002_API_KEY", "")},
    "BANK003": {"url": os.environ.get("BANK003_URL", "http://bank003:8003"), "api_key": os.environ.get("BANK003_API_KEY", "")},
}


def _headers(bank_id: str) -> dict:
    return {"X-API-Key": BANK_CONFIG[bank_id]["api_key"]}


def get_metadata(bank_id: str) -> dict:
    cfg = BANK_CONFIG[bank_id]
    resp = httpx.get(f"{cfg['url']}/snapshot/metadata", headers=_headers(bank_id), timeout=30)
    resp.raise_for_status()
    return resp.json()


def stream_loans(bank_id: str, loan_type: str) -> Generator[str, None, None]:
    """Yields raw NDJSON lines (strings) from the bank's /loans endpoint."""
    cfg = BANK_CONFIG[bank_id]
    with httpx.stream(
        "GET",
        f"{cfg['url']}/loans",
        params={"type": loan_type},
        headers=_headers(bank_id),
        timeout=None,
    ) as resp:
        resp.raise_for_status()
        for line in resp.iter_lines():
            if line.strip():
                yield line


def stream_payments(bank_id: str, loan_type: str) -> Generator[str, None, None]:
    """Yields raw NDJSON lines (strings) from the bank's /payments endpoint."""
    cfg = BANK_CONFIG[bank_id]
    with httpx.stream(
        "GET",
        f"{cfg['url']}/payments",
        params={"type": loan_type},
        headers=_headers(bank_id),
        timeout=None,
    ) as resp:
        resp.raise_for_status()
        for line in resp.iter_lines():
            if line.strip():
                yield line
