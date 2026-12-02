import django.db.models.deletion
from django.db import migrations, models


def migrate_variant_sizes(apps, schema_editor):
    Size = apps.get_model('products', 'Size')
    ProductVariant = apps.get_model('products', 'ProductVariant')
    database = schema_editor.connection.alias

    variants = ProductVariant.objects.using(database).exclude(size__isnull=True)
    for variant in variants.iterator():
        name = variant.size.strip()
        if name:
            size, _ = Size.objects.using(database).get_or_create(name=name)
            ProductVariant.objects.using(database).filter(pk=variant.pk).update(
                size_option_id=size.pk,
            )


def restore_variant_sizes(apps, schema_editor):
    ProductVariant = apps.get_model('products', 'ProductVariant')
    database = schema_editor.connection.alias

    variants = (
        ProductVariant.objects.using(database)
        .exclude(size_option__isnull=True)
        .select_related('size_option')
    )
    for variant in variants.iterator():
        ProductVariant.objects.using(database).filter(pk=variant.pk).update(
            size=variant.size_option.name,
        )


class Migration(migrations.Migration):

    dependencies = [
        ('products', '0026_optional_unlimited_stock'),
    ]

    operations = [
        migrations.CreateModel(
            name='Size',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(max_length=100, unique=True, verbose_name='সাইজের নাম')),
            ],
            options={
                'verbose_name': 'সাইজ',
                'verbose_name_plural': 'সাইজসমূহ',
                'ordering': ['name'],
            },
        ),
        migrations.AddField(
            model_name='productvariant',
            name='size_option',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='product_variants',
                to='products.size',
                verbose_name='সাইজ',
            ),
        ),
        migrations.RunPython(migrate_variant_sizes, restore_variant_sizes),
        migrations.RemoveField(
            model_name='productvariant',
            name='size',
        ),
        migrations.RenameField(
            model_name='productvariant',
            old_name='size_option',
            new_name='size',
        ),
    ]
