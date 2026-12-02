from django.db import migrations
from django.utils.text import slugify


def initialize_existing_vendors(apps, schema_editor):
    Account = apps.get_model('accounts', 'Account')
    VendorStore = apps.get_model('accounts', 'VendorStore')

    for vendor in Account.objects.filter(role='VENDOR'):
        vendor.vendor_status = 'PENDING'
        vendor.save(update_fields=['vendor_status'])
        VendorStore.objects.get_or_create(
            owner=vendor,
            defaults={
                'name': vendor.username,
                'slug': f'{slugify(vendor.username) or "vendor"}-{vendor.pk}',
            },
        )


class Migration(migrations.Migration):
    dependencies = [
        ('accounts', '0003_account_vendor_status_vendorstore'),
    ]

    operations = [
        migrations.RunPython(initialize_existing_vendors, migrations.RunPython.noop),
    ]
