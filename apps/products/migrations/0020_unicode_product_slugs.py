import re
import unicodedata

from django.db import migrations, models


def unicode_slugify(value):
    value = unicodedata.normalize("NFKC", str(value)).lower()
    value = "".join(
        character
        for character in value
        if unicodedata.category(character)[0] in {"L", "M", "N"}
        or character in "_-"
        or character.isspace()
    )
    return re.sub(r"[-\s]+", "-", value).strip("-_")


def populate_missing_product_slugs(apps, schema_editor):
    Product = apps.get_model("products", "Product")
    database = schema_editor.connection.alias
    used_slugs = set(
        Product.objects.using(database)
        .exclude(slug="")
        .values_list("slug", flat=True)
    )

    products = Product.objects.using(database).filter(slug="").order_by("pk")
    for product in products.iterator():
        base_slug = unicode_slugify(product.title) or f"product-{product.pk}"
        base_slug = base_slug[:255]
        slug = base_slug
        counter = 1
        while slug in used_slugs:
            suffix = f"-{counter}"
            slug = f"{base_slug[:255 - len(suffix)]}{suffix}"
            counter += 1

        Product.objects.using(database).filter(pk=product.pk).update(slug=slug)
        used_slugs.add(slug)


class Migration(migrations.Migration):

    dependencies = [
        ("products", "0019_deliverysettings_product_delivery_overrides"),
    ]

    operations = [
        migrations.AlterField(
            model_name="product",
            name="slug",
            field=models.SlugField(
                allow_unicode=True,
                blank=True,
                max_length=255,
                unique=True,
                verbose_name="কাস্টম স্লাগ",
            ),
        ),
        migrations.RunPython(populate_missing_product_slugs, migrations.RunPython.noop),
    ]
