from django.db import migrations, models


def backfill_product_codes(apps, schema_editor):
    Product = apps.get_model('products', 'Product')
    missing = Product.objects.filter(barcode__isnull=True) | Product.objects.filter(barcode='')
    for product in missing.iterator():
        sku = product.sku or f'SKU-{product.pk:08d}'
        product.sku = sku
        product.barcode = sku
        product.save(update_fields=['sku', 'barcode'])


class Migration(migrations.Migration):
    dependencies = [('products', '0038_shippingrateplan_product_shipping_rate_plan')]

    operations = [
        migrations.RunPython(backfill_product_codes, migrations.RunPython.noop),
        migrations.AlterField(
            model_name='product',
            name='barcode',
            field=models.CharField(blank=True, max_length=100, null=True, unique=True, verbose_name='Barcode'),
        ),
    ]
