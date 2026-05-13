from django.db import models


TENANT_CHOICES = [("BANK001", "BANK001"), ("BANK002", "BANK002"), ("BANK003", "BANK003")]
LOAN_TYPE_CHOICES = [("RETAIL", "Retail"), ("COMMERCIAL", "Commercial")]


class TenantConfig(models.Model):
    """Per-tenant adapter configuration stored in metadata_db."""
    tenant_id = models.CharField(max_length=20, choices=TENANT_CHOICES, unique=True)
    strict_cross_file_validation = models.BooleanField(default=False)
    rate_input_format = models.CharField(
        max_length=20,
        choices=[("auto", "Auto"), ("percent", "Percent"), ("fraction", "Fraction"), ("basis_points", "Basis Points")],
        default="auto",
    )

    class Meta:
        app_label = "core"


class SyncAudit(models.Model):
    """Record of every sync attempt."""
    job_id = models.UUIDField(unique=True)
    tenant_id = models.CharField(max_length=20)
    loan_type = models.CharField(max_length=20, choices=LOAN_TYPE_CHOICES)
    status = models.CharField(max_length=20)  # ok | no_changes | error
    snapshot_id = models.TextField(blank=True)
    loan_count = models.IntegerField(null=True)
    payment_count = models.IntegerField(null=True)
    warning_count = models.IntegerField(default=0)
    error_message = models.TextField(blank=True)
    loan_profiling = models.JSONField(default=dict, blank=True)
    payment_profiling = models.JSONField(default=dict, blank=True)
    sync_timing = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = "core"
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["tenant_id", "loan_type"])]


class ValidationEvent(models.Model):
    """Individual validation/normalization events from a sync job."""
    job = models.ForeignKey(SyncAudit, on_delete=models.CASCADE, related_name="events")
    severity = models.CharField(max_length=10)  # ERROR | WARN | INFO
    line_number = models.IntegerField(null=True)
    field_name = models.CharField(max_length=100, blank=True)
    message = models.TextField()
    raw_value = models.TextField(blank=True)

    class Meta:
        app_label = "core"
        indexes = [models.Index(fields=["job", "severity"])]
