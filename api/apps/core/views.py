"""REST API views."""

import datetime
import uuid

import httpx
import jwt
from django.conf import settings
from django.db import connections
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from adapter.python.sync import SyncError, run_sync
from warehouse.models import LoanRecord, PaymentRecord
from .models import SyncAudit, ValidationEvent

VALID_TENANTS = {"BANK001", "BANK002", "BANK003"}
VALID_LOAN_TYPES = {"RETAIL", "COMMERCIAL"}

_BANK_CFG = {
    "BANK001": lambda: (settings.BANK001_URL, settings.BANK001_API_KEY),
    "BANK002": lambda: (settings.BANK002_URL, settings.BANK002_API_KEY),
    "BANK003": lambda: (settings.BANK003_URL, settings.BANK003_API_KEY),
}


# ── Auth ───────────────────────────────────────────────────────────────────────
class LoginView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        tenant_id = request.data.get("tenant_id")
        api_key = request.data.get("api_key")

        if tenant_id not in VALID_TENANTS:
            return Response({"error": "invalid tenant_id"}, status=400)

        expected_key = settings.BANK_API_KEYS.get(tenant_id)
        if not expected_key or api_key != expected_key:
            return Response({"error": "invalid credentials"}, status=401)

        payload = {
            "sub": tenant_id,
            "tenant_id": tenant_id,
            "exp": datetime.datetime.utcnow() + datetime.timedelta(
                minutes=settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES
            ),
            "iat": datetime.datetime.utcnow(),
        }
        token = jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
        return Response({"access_token": token, "tenant_id": tenant_id})


# ── Bank upload proxy (no auth — bank API key is kept server-side) ─────────────
class BankUploadProxyView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        bank_id = request.query_params.get("bank_id", "")
        dataset = request.query_params.get("dataset", "")

        if bank_id not in VALID_TENANTS:
            return Response({"error": "bank_id must be BANK001, BANK002, or BANK003"}, status=400)

        valid_datasets = {"retail_loans", "retail_payments", "commercial_loans", "commercial_payments"}
        if dataset not in valid_datasets:
            return Response({"error": f"dataset must be one of: {', '.join(sorted(valid_datasets))}"}, status=400)

        uploaded_file = request.FILES.get("file")
        if not uploaded_file:
            return Response({"error": "no file provided"}, status=400)

        url, api_key = _BANK_CFG[bank_id]()
        try:
            resp = httpx.post(
                f"{url}/admin/upload",
                params={"dataset": dataset},
                headers={"X-API-Key": api_key},
                files={"file": (uploaded_file.name, uploaded_file.read(), "text/csv")},
                timeout=300.0,
            )
            return Response(resp.json(), status=resp.status_code)
        except httpx.RequestError as e:
            return Response({"error": f"bank unreachable: {e}"}, status=502)


# ── Bank purge proxy ──────────────────────────────────────────────────────────
class BankPurgeView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        bank_id = request.query_params.get("bank_id", "")
        dataset = request.query_params.get("dataset") or None

        if bank_id not in VALID_TENANTS:
            return Response({"error": "bank_id must be BANK001, BANK002, or BANK003"}, status=400)

        url, api_key = _BANK_CFG[bank_id]()
        params = {}
        if dataset:
            params["dataset"] = dataset
        try:
            resp = httpx.post(
                f"{url}/admin/purge",
                params=params,
                headers={"X-API-Key": api_key},
                timeout=30.0,
            )
            return Response(resp.json(), status=resp.status_code)
        except httpx.RequestError as e:
            return Response({"error": f"bank unreachable: {e}"}, status=502)


# ── Sync ──────────────────────────────────────────────────────────────────────
class SyncView(APIView):
    def post(self, request):
        tenant_id = request.data.get("tenant_id")
        loan_type = request.data.get("loan_type", "").upper()

        if tenant_id != request.user.tenant_id:
            return Response({"error": "tenant_id mismatch"}, status=403)
        if tenant_id not in VALID_TENANTS:
            return Response({"error": "invalid tenant_id"}, status=400)
        if loan_type not in VALID_LOAN_TYPES:
            return Response({"error": "loan_type must be RETAIL or COMMERCIAL"}, status=400)

        lock_key = _advisory_lock_key(tenant_id, loan_type)
        with connections["warehouse"].cursor() as cur:
            cur.execute("SELECT pg_try_advisory_lock(%s)", [lock_key])
            locked = cur.fetchone()[0]

        if not locked:
            return Response({"error": "sync already in progress for this tenant/loan_type"}, status=409)

        audit = SyncAudit.objects.create(
            job_id=uuid.uuid4(),
            tenant_id=tenant_id,
            loan_type=loan_type,
            status="running",
        )

        try:
            last_snapshot = SyncAudit.objects.filter(
                tenant_id=tenant_id, loan_type=loan_type, status="ok"
            ).values_list("snapshot_id", flat=True).first()

            result = run_sync(tenant_id, loan_type, last_snapshot_id=last_snapshot)

            profiling = result.get("profiling", {})
            audit.status = result["status"]
            audit.snapshot_id = result.get("snapshot_id", "")
            audit.loan_count = result.get("loan_count")
            audit.payment_count = result.get("payment_count")
            audit.warning_count = result.get("warning_count", 0)
            audit.loan_profiling = profiling.get("loans", {})
            audit.payment_profiling = profiling.get("payments", {})
            audit.sync_timing = result.get("timing", {})
            audit.save()

            _save_events(audit, result.get("warnings", []))
            return Response({**result, "job_id": str(audit.job_id)})

        except SyncError as e:
            audit.status = "error"
            audit.error_message = str(e)
            audit.save()
            _save_events(audit, e.events)
            return Response({"error": str(e), "events": e.events[:50]}, status=422)

        except Exception as e:
            audit.status = "error"
            audit.error_message = str(e)
            audit.save()
            return Response({"error": str(e)}, status=500)

        finally:
            with connections["warehouse"].cursor() as cur:
                cur.execute("SELECT pg_advisory_unlock(%s)", [lock_key])


# ── Data retrieval ────────────────────────────────────────────────────────────
class DataView(APIView):
    def get(self, request):
        tenant_id = request.query_params.get("tenant_id")
        loan_type = request.query_params.get("loan_type", "").upper()
        record_type = request.query_params.get("type", "loans")

        if tenant_id != request.user.tenant_id:
            return Response({"error": "forbidden"}, status=403)
        if loan_type not in VALID_LOAN_TYPES:
            return Response({"error": "invalid loan_type"}, status=400)

        if record_type == "payments":
            qs = PaymentRecord.objects.using("warehouse").filter(
                tenant_id=tenant_id, loan_type=loan_type
            ).values("id", "data", "created_at").order_by("id")
        else:
            qs = LoanRecord.objects.using("warehouse").filter(
                tenant_id=tenant_id, loan_type=loan_type
            ).values("id", "data", "created_at").order_by("id")

        paginator = PageNumberPagination()
        paginator.page_size = 100
        page = paginator.paginate_queryset(qs, request)
        return paginator.get_paginated_response(list(page))


# ── Profiling ─────────────────────────────────────────────────────────────────
class ProfilingView(APIView):
    def get(self, request):
        tenant_id = request.query_params.get("tenant_id")
        loan_type = request.query_params.get("loan_type", "").upper()

        if tenant_id != request.user.tenant_id:
            return Response({"error": "forbidden"}, status=403)
        if loan_type not in VALID_LOAN_TYPES:
            return Response({"error": "invalid loan_type"}, status=400)

        latest = SyncAudit.objects.filter(
            tenant_id=tenant_id, loan_type=loan_type, status="ok"
        ).order_by("-created_at").first()

        if not latest:
            return Response({"error": "no successful sync found"}, status=404)

        return Response({
            "job_id": str(latest.job_id),
            "snapshot_id": latest.snapshot_id,
            "loan_count": latest.loan_count,
            "payment_count": latest.payment_count,
            "warning_count": latest.warning_count,
            "synced_at": latest.created_at.isoformat(),
            "loans": latest.loan_profiling,
            "payments": latest.payment_profiling,
        })


# ── Sync audit ────────────────────────────────────────────────────────────────
class SyncAuditView(APIView):
    def get(self, request):
        tenant_id = request.query_params.get("tenant_id")
        if tenant_id != request.user.tenant_id:
            return Response({"error": "forbidden"}, status=403)
        audits = SyncAudit.objects.filter(tenant_id=tenant_id).values(
            "job_id", "loan_type", "status", "snapshot_id",
            "loan_count", "payment_count", "warning_count", "error_message",
            "sync_timing", "created_at"
        )[:50]
        return Response(list(audits))


class ValidationEventsView(APIView):
    def get(self, request, job_id):
        tenant_id = request.user.tenant_id
        try:
            audit = SyncAudit.objects.get(job_id=job_id, tenant_id=tenant_id)
        except SyncAudit.DoesNotExist:
            return Response({"error": "not found"}, status=404)
        events = list(audit.events.values(
            "severity", "line_number", "field_name", "message", "raw_value"
        ))
        return Response(events)


# ── Helpers ───────────────────────────────────────────────────────────────────
def _advisory_lock_key(tenant_id: str, loan_type: str) -> int:
    return hash(f"{tenant_id}:{loan_type}") & 0x7FFFFFFF


def _save_events(audit: SyncAudit, raw_events: list) -> None:
    objs = [
        ValidationEvent(
            job=audit,
            severity=e.get("severity", "WARN"),
            line_number=e.get("line"),
            field_name=e.get("field") or "",
            message=e.get("message", ""),
            raw_value=e.get("raw_value") or "",
        )
        for e in raw_events
    ]
    ValidationEvent.objects.bulk_create(objs, batch_size=200, ignore_conflicts=True)
