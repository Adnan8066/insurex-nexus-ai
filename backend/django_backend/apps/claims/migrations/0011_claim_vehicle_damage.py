from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('claims', '0010_fraud_v2_inputs')]

    operations = [
        migrations.AddField(
            model_name='claim',
            name='vehicle_damage',
            field=models.JSONField(blank=True, default=dict, verbose_name='reported vehicle damage'),
        ),
    ]
