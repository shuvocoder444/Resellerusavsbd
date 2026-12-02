from django.apps import AppConfig


class InventoryLedgerConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.inventory_ledger'
    verbose_name = 'Dual-Warehouse Inventory & Multi-Currency Ledger'
