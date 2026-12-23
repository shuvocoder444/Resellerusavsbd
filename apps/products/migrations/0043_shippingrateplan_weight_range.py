from decimal import Decimal

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('products', '0042_shippingrateplan_weight_slab_kg_precision'),
    ]

    operations = [
        migrations.AddField(
            model_name='shippingrateplan',
            name='weight_from_kg',
            field=models.DecimalField(decimal_places=3, default=Decimal('0.000'), max_digits=8, verbose_name='শুরুর ওজন (kg)'),
        ),
        migrations.RenameField(
            model_name='shippingrateplan',
            old_name='weight_slab_kg',
            new_name='weight_to_kg',
        ),
        migrations.AlterField(
            model_name='shippingrateplan',
            name='weight_to_kg',
            field=models.DecimalField(decimal_places=3, default=Decimal('1.000'), max_digits=8, verbose_name='শেষ ওজন (kg)'),
        ),
        migrations.AlterModelOptions(
            name='shippingrateplan',
            options={'ordering': ['shipping_zone', 'weight_from_kg', 'weight_to_kg', 'name'], 'verbose_name': 'Shipping Rate Plan', 'verbose_name_plural': 'Shipping Rate Plans'},
        ),
    ]
