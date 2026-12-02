from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('orders', '0005_alter_order_status'),
    ]

    operations = [
        migrations.AlterField(
            model_name='order',
            name='status',
            field=models.CharField(
                choices=[
                    ('pending', 'Order Placed (Pending)'),
                    ('processing', 'Processing (Sent to Seller)'),
                    ('packaging', 'Seller Packaging'),
                    ('ready_for_admin', 'Ready for Admin Confirmation'),
                    ('confirmed', 'Admin Confirmed'),
                    ('pickup', 'Pickup'),
                    ('shipped', 'Out for Delivery'),
                    ('delivered', 'Delivered'),
                    ('cancelled', 'Cancelled'),
                    ('returned', 'Returned'),
                ],
                default='pending',
                max_length=20,
            ),
        ),
    ]
