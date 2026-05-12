from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True
    dependencies = []

    operations = [
        migrations.CreateModel(
            name="LoanRecord",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False)),
                ("tenant_id", models.CharField(db_index=True, max_length=20)),
                ("loan_type", models.CharField(
                    choices=[("RETAIL", "Retail"), ("COMMERCIAL", "Commercial")],
                    db_index=True,
                    max_length=20,
                )),
                ("data", models.JSONField()),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
            options={"app_label": "warehouse"},
        ),
        migrations.CreateModel(
            name="PaymentRecord",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False)),
                ("tenant_id", models.CharField(db_index=True, max_length=20)),
                ("loan_type", models.CharField(
                    choices=[("RETAIL", "Retail"), ("COMMERCIAL", "Commercial")],
                    db_index=True,
                    max_length=20,
                )),
                ("data", models.JSONField()),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
            options={"app_label": "warehouse"},
        ),
        migrations.AddIndex(
            model_name="loanrecord",
            index=models.Index(fields=["tenant_id", "loan_type"], name="warehouse_loan_tenant_lt_idx"),
        ),
        migrations.AddIndex(
            model_name="paymentrecord",
            index=models.Index(fields=["tenant_id", "loan_type"], name="warehouse_pay_tenant_lt_idx"),
        ),
    ]
