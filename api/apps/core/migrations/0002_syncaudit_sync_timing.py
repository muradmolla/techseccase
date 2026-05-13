from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("core", "0001_initial")]

    operations = [
        migrations.AddField(
            model_name="syncaudit",
            name="sync_timing",
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
