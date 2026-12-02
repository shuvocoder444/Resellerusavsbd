from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('accounts', '0012_alter_account_is_paimart_verified'),
    ]

    operations = [
        migrations.AlterField(
            model_name='account',
            name='role',
            field=models.CharField(
                choices=[
                    ('SUPER_ADMIN', 'Super Admin'),
                    ('ADMIN', 'Admin'),
                    ('SELLER', 'Seller'),
                    ('BD_VENDOR', 'Bangladesh Vendor'),
                    ('USA_VENDOR', 'USA Vendor'),
                    ('WMS', 'Warehouse Management'),
                    ('CUSTOMER', 'Customer'),
                ],
                db_index=True,
                default='CUSTOMER',
                max_length=20,
            ),
        ),
        migrations.AlterModelOptions(
            name='account',
            options={
                'permissions': [
                    ('admin_access', 'Can access admin dashboard'),
                    ('users_manage', 'Can manage user accounts'),
                    ('catalog_manage', 'Can manage the product catalog'),
                    ('orders_manage', 'Can manage all orders'),
                    ('vendors_manage', 'Can manage vendors'),
                    ('wms_access', 'Can access warehouse management'),
                    ('vendor_access', 'Can access vendor portal'),
                    ('products_manage_own', 'Can manage own products'),
                    ('orders_manage_own', 'Can manage own orders'),
                    ('customer_access', 'Can access customer portal'),
                ],
            },
        ),
    ]
