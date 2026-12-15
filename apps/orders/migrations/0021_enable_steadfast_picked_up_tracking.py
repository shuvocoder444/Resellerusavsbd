from django.db import migrations


def enable_picked_up_step_for_existing_orders(apps, schema_editor):
    Order = apps.get_model('orders', 'Order')
    for order in Order.objects.all().iterator():
        visible = list(order.customer_visible_tracking_stages or [])
        if 'steadfast_picked_up' not in visible:
            visible.append('steadfast_picked_up')
            order.customer_visible_tracking_stages = visible
            order.save(update_fields=['customer_visible_tracking_stages'])


class Migration(migrations.Migration):

    dependencies = [
        ('orders', '0020_alter_ordertrackingevent_stage'),
    ]

    operations = [
        migrations.RunPython(enable_picked_up_step_for_existing_orders, migrations.RunPython.noop),
    ]
