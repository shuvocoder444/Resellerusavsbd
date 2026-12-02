import re

from django.db import migrations
from django.utils.text import slugify


def remove_generated_duplicate_suffixes(apps, schema_editor):
    Product = apps.get_model('products', 'Product')
    database = schema_editor.connection.alias

    products = Product.objects.using(database).only('pk', 'vendor_id', 'slug', 'title')
    for product in products.iterator():
        match = re.fullmatch(r'(.+)-[a-z]{6}', product.slug or '')
        if not match:
            continue

        base_slug = match.group(1)
        has_duplicate_base = Product.objects.using(database).filter(
            vendor_id=product.vendor_id,
            slug=base_slug,
        ).exists()
        matches_title_slug = slugify(product.title, allow_unicode=True) == base_slug
        if has_duplicate_base or matches_title_slug:
            Product.objects.using(database).filter(pk=product.pk).update(slug=base_slug)


class Migration(migrations.Migration):

    dependencies = [
        ('products', '0024_allow_duplicate_product_slugs'),
    ]

    operations = [
        migrations.RunPython(
            remove_generated_duplicate_suffixes,
            migrations.RunPython.noop,
        ),
    ]
