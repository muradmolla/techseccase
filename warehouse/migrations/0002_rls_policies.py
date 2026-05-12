"""
Apply Row-Level Security policies to warehouse tables.
Run only on the warehouse database.
"""

from django.db import migrations


RLS_SQL = """
ALTER TABLE warehouse_loanrecord ENABLE ROW LEVEL SECURITY;
ALTER TABLE warehouse_paymentrecord ENABLE ROW LEVEL SECURITY;

-- Allow rows where tenant_id matches the session variable set by the application
CREATE POLICY tenant_isolation_loan
    ON warehouse_loanrecord
    USING (tenant_id = current_setting('app.current_tenant', true));

CREATE POLICY tenant_isolation_payment
    ON warehouse_paymentrecord
    USING (tenant_id = current_setting('app.current_tenant', true));

-- Superuser bypass (for migrations/admin operations)
ALTER TABLE warehouse_loanrecord FORCE ROW LEVEL SECURITY;
ALTER TABLE warehouse_paymentrecord FORCE ROW LEVEL SECURITY;
"""

DROP_RLS_SQL = """
DROP POLICY IF EXISTS tenant_isolation_loan ON warehouse_loanrecord;
DROP POLICY IF EXISTS tenant_isolation_payment ON warehouse_paymentrecord;
ALTER TABLE warehouse_loanrecord DISABLE ROW LEVEL SECURITY;
ALTER TABLE warehouse_paymentrecord DISABLE ROW LEVEL SECURITY;
"""


class Migration(migrations.Migration):
    dependencies = [("warehouse", "0001_initial")]

    operations = [
        migrations.RunSQL(RLS_SQL, reverse_sql=DROP_RLS_SQL),
    ]
