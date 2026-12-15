import uuid

from django.db import migrations, models


def assign_public_tracking_tokens(apps, schema_editor):
    Order = apps.get_model('orders', 'Order')
    for order in Order.objects.filter(public_tracking_token__isnull=True).iterator():
        order.public_tracking_token = uuid.uuid4()
        order.save(update_fields=['public_tracking_token'])


class Migration(migrations.Migration):

    dependencies = [
        ('orders', '0017_steadfastpickuprequest_order'),
    ]

    operations = [
        migrations.AddField(
            model_name='order',
            name='public_tracking_token',
            field=models.UUIDField(null=True, editable=False),
        ),
        migrations.RunPython(assign_public_tracking_tokens, migrations.RunPython.noop),
        migrations.AlterField(
            model_name='order',
            name='public_tracking_token',
            field=models.UUIDField(default=uuid.uuid4, editable=False, unique=True, db_index=True),
        ),
    ]
