from django.db import models


LOAN_TYPE_CHOICES = [("RETAIL", "Retail"), ("COMMERCIAL", "Commercial")]


class LoanRecord(models.Model):
    """Latest snapshot of loan rows for a (tenant_id, loan_type) pair."""
    tenant_id = models.CharField(max_length=20, db_index=True)
    loan_type = models.CharField(max_length=20, choices=LOAN_TYPE_CHOICES, db_index=True)
    data = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = "warehouse"
        indexes = [
            models.Index(fields=["tenant_id", "loan_type"]),
        ]


class PaymentRecord(models.Model):
    """Latest snapshot of payment plan rows for a (tenant_id, loan_type) pair."""
    tenant_id = models.CharField(max_length=20, db_index=True)
    loan_type = models.CharField(max_length=20, choices=LOAN_TYPE_CHOICES, db_index=True)
    data = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = "warehouse"
        indexes = [
            models.Index(fields=["tenant_id", "loan_type"]),
        ]
