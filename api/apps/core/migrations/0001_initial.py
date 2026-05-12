from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    initial = True
    dependencies = []

    operations = [
        migrations.CreateModel(
            name="TenantConfig",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False)),
                ("tenant_id", models.CharField(
                    choices=[("BANK001", "BANK001"), ("BANK002", "BANK002"), ("BANK003", "BANK003")],
                    max_length=20,
                    unique=True,
                )),
                ("strict_cross_file_validation", models.BooleanField(default=False)),
                ("rate_input_format", models.CharField(
                    choices=[("auto", "Auto"), ("percent", "Percent"), ("fraction", "Fraction"), ("basis_points", "Basis Points")],
                    default="auto",
                    max_length=20,
                )),
            ],
            options={"app_label": "core"},
        ),
        migrations.CreateModel(
            name="SyncAudit",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False)),
                ("job_id", models.UUIDField(unique=True)),
                ("tenant_id", models.CharField(max_length=20)),
                ("loan_type", models.CharField(
                    choices=[("RETAIL", "Retail"), ("COMMERCIAL", "Commercial")],
                    max_length=20,
                )),
                ("status", models.CharField(max_length=20)),
                ("snapshot_id", models.TextField(blank=True)),
                ("loan_count", models.IntegerField(null=True)),
                ("payment_count", models.IntegerField(null=True)),
                ("warning_count", models.IntegerField(default=0)),
                ("error_message", models.TextField(blank=True)),
                ("loan_profiling", models.JSONField(blank=True, default=dict)),
                ("payment_profiling", models.JSONField(blank=True, default=dict)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
            options={"app_label": "core", "ordering": ["-created_at"]},
        ),
        migrations.CreateModel(
            name="ValidationEvent",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False)),
                ("job", models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name="events",
                    to="core.syncaudit",
                )),
                ("severity", models.CharField(max_length=10)),
                ("line_number", models.IntegerField(null=True)),
                ("field_name", models.CharField(blank=True, max_length=100)),
                ("message", models.TextField()),
                ("raw_value", models.TextField(blank=True)),
            ],
            options={"app_label": "core"},
        ),
        migrations.AddIndex(
            model_name="syncaudit",
            index=models.Index(fields=["tenant_id", "loan_type"], name="core_syncaudit_tenant_lt_idx"),
        ),
        migrations.AddIndex(
            model_name="validationevent",
            index=models.Index(fields=["job", "severity"], name="core_valevent_job_sev_idx"),
        ),
    ]
