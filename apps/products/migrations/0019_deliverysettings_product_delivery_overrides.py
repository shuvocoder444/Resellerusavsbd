from decimal import Decimal

from django.db import migrations, models


def use_global_for_default_charges(apps, schema_editor):
    Product = apps.get_model("products", "Product")
    Product.objects.filter(delivery_charge_inside_dhaka=Decimal("60.00")).update(
        delivery_charge_inside_dhaka=None
    )
    Product.objects.filter(delivery_charge_outside_dhaka=Decimal("120.00")).update(
        delivery_charge_outside_dhaka=None
    )


def restore_default_charges(apps, schema_editor):
    Product = apps.get_model("products", "Product")
    Product.objects.filter(delivery_charge_inside_dhaka__isnull=True).update(
        delivery_charge_inside_dhaka=Decimal("60.00")
    )
    Product.objects.filter(delivery_charge_outside_dhaka__isnull=True).update(
        delivery_charge_outside_dhaka=Decimal("120.00")
    )


class Migration(migrations.Migration):

    dependencies = [
        ("products", "0018_alter_category_name"),
    ]

    operations = [
        migrations.CreateModel(
            name="DeliverySettings",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "inside_dhaka_charge",
                    models.DecimalField(
                        decimal_places=2,
                        default=60.0,
                        max_digits=8,
                        verbose_name="ঢাকার ভেতরে ডেলিভারি চার্জ (৳)",
                    ),
                ),
                (
                    "outside_dhaka_charge",
                    models.DecimalField(
                        decimal_places=2,
                        default=120.0,
                        max_digits=8,
                        verbose_name="ঢাকার বাইরে ডেলিভারি চার্জ (৳)",
                    ),
                ),
            ],
            options={
                "verbose_name": "Delivery Settings",
                "verbose_name_plural": "Delivery Settings",
            },
        ),
        migrations.AlterField(
            model_name="product",
            name="delivery_charge_inside_dhaka",
            field=models.DecimalField(
                blank=True,
                decimal_places=2,
                help_text="খালি রাখলে Global Delivery Settings-এর চার্জ প্রযোজ্য হবে।",
                max_digits=8,
                null=True,
                verbose_name="ঢাকার ভেতরে ডেলিভারি চার্জ (৳)",
            ),
        ),
        migrations.AlterField(
            model_name="product",
            name="delivery_charge_outside_dhaka",
            field=models.DecimalField(
                blank=True,
                decimal_places=2,
                help_text="খালি রাখলে Global Delivery Settings-এর চার্জ প্রযোজ্য হবে।",
                max_digits=8,
                null=True,
                verbose_name="ঢাকার বাইরে ডেলিভারি চার্জ (৳)",
            ),
        ),
        migrations.RunPython(
            use_global_for_default_charges,
            restore_default_charges,
        ),
    ]
