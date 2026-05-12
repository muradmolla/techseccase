"""REST API views."""

import datetime
import uuid

import jwt
from django.conf import settings
from django.db import connections
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from adapter.python.sync import SyncError, run_sync
from warehouse.models import LoanRecord, PaymentRecord
from .models import SyncAudit, ValidationEvent

VALID_TENANTS = {"BANK001", "BANK002", "BANK003"}
VALID_LOAN_TYPES = {"RETAIL", "COMMERCIAL"}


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

        # Advisory lock to prevent concurrent syncs for same (tenant, type)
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

            audit.status = result["status"]
            audit.snapshot_id = result.get("snapshot_id", "")
            audit.loan_count = result.get("loan_count")
            audit.payment_count = result.get("payment_count")
            audit.warning_count = result.get("warning_count", 0)
            audit.save()

            # Persist validation events
            _save_events(audit, result.get("warnings", []))

            return Response(result)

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

        if tenant_id != request.user.tenant_id:
            return Response({"error": "forbidden"}, status=403)
        if loan_type not in VALID_LOAN_TYPES:
            return Response({"error": "invalid loan_type"}, status=400)

        loans = LoanRecord.objects.using("warehouse").filter(
            tenant_id=tenant_id, loan_type=loan_type
        ).values("id", "data", "created_at")

        paginator = request.META.get("paginator")  # injected by DRF
        return Response({"results": list(loans)})


# ── Profiling ─────────────────────────────────────────────────────────────────
class ProfilingView(APIView):
    def get(self, request):
        tenant_id = request.query_params.get("tenant_id")
        loan_type = request.query_params.get("loan_type", "").upper()

        if tenant_id != request.user.tenant_id:
            return Response({"error": "forbidden"}, status=403)

        latest = SyncAudit.objects.filter(
            tenant_id=tenant_id, loan_type=loan_type, status="ok"
        ).order_by("-created_at").values("job_id", "snapshot_id", "loan_count",
                                          "payment_count", "warning_count").first()

        if not latest:
            return Response({"error": "no successful sync found"}, status=404)

        return Response(latest)


# ── Sync audit ────────────────────────────────────────────────────────────────
class SyncAuditView(APIView):
    def get(self, request):
        tenant_id = request.query_params.get("tenant_id")
        if tenant_id != request.user.tenant_id:
            return Response({"error": "forbidden"}, status=403)
        audits = SyncAudit.objects.filter(tenant_id=tenant_id).values(
            "job_id", "loan_type", "status", "snapshot_id",
            "loan_count", "payment_count", "warning_count", "error_message", "created_at"
        )[:50]
        return Response(list(audits))


class ValidationEventsView(APIView):
    def get(self, request, job_id):
        tenant_id = request.user.tenant_id
        try:
            audit = SyncAudit.objects.get(job_id=job_id, tenant_id=tenant_id)
        except SyncAudit.DoesNotExist:
            return Response({"error": "not found"}, status=404)
        events = audit.events.values("severity", "line_number", "field_name", "message", "raw_value")
        return Response(list(events))


# ── Helpers ───────────────────────────────────────────────────────────────────
def _advisory_lock_key(tenant_id: str, loan_type: str) -> int:
    combined = f"{tenant_id}:{loan_type}"
    return hash(combined) & 0x7FFFFFFF  # positive 32-bit int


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
