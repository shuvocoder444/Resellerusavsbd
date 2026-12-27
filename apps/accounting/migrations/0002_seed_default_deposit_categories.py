from django.db import migrations


DEFAULTS = [
    ('Owner Capital', 'Capital injected by the business owner.'),
    ('Bank Interest', 'Interest earned from bank accounts.'),
    ('Investor Deposit', 'Funds deposited by investors.'),
    ('Other Income', 'Any other non-order income.'),
]


def seed_categories(apps, schema_editor):
    DepositCategory = apps.get_model('accounting', 'DepositCategory')
    for name, description in DEFAULTS:
        DepositCategory.objects.get_or_create(name=name, defaults={'description': description})


def unseed_categories(apps, schema_editor):
    DepositCategory = apps.get_model('accounting', 'DepositCategory')
    DepositCategory.objects.filter(name__in=[name for name, _ in DEFAULTS]).delete()


class Migration(migrations.Migration):
    dependencies = [
        ('accounting', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(seed_categories, unseed_categories),
    ]
