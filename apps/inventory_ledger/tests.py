from decimal import Decimal
from django.core.exceptions import ValidationError
from django.test import TestCase
from apps.accounts.models import Account
from apps.products.models import Category, Product
from .models import (
    Currency,
    JournalEntry,
    JournalLine,
    LedgerAccount,
    Warehouse,
    WarehouseStock,
)


class DualWarehouseAndLedgerTests(TestCase):
    def setUp(self):
        self.bdt = Currency.objects.create(code='BDT', name='Bangladeshi Taka', symbol='৳', is_base=True)
        self.usd = Currency.objects.create(code='USD', name='US Dollar', symbol='$', is_base=False)
        self.bd_wh = Warehouse.objects.create(
            code=Warehouse.Code.BD,
            name='Bangladesh Warehouse',
            country_code='BD',
            default_currency=self.bdt,
        )
        self.us_wh = Warehouse.objects.create(
            code=Warehouse.Code.US,
            name='USA Warehouse',
            country_code='US',
            default_currency=self.usd,
        )
        self.vendor = Account.objects.create_user(
            username='wh_vendor', password='StrongPass123!', role=Account.Role.VENDOR
        )
        self.category = Category.objects.create(name='Gadgets', slug='gadgets')
        self.product = Product.objects.create(
            vendor=self.vendor,
            category=self.category,
            title='Wireless Mouse',
            price=Decimal('1500.00'),
        )

    def test_dual_warehouse_stock_starts_at_zero_and_tracks_bd_usa_separately(self):
        bd_stock = WarehouseStock.objects.create(
            warehouse=self.bd_wh, product=self.product, cost_currency=self.bdt
        )
        us_stock = WarehouseStock.objects.create(
            warehouse=self.us_wh, product=self.product, cost_currency=self.usd
        )
        self.assertEqual(bd_stock.quantity_on_hand, 0)
        self.assertEqual(bd_stock.quantity_available, 0)
        self.assertEqual(us_stock.quantity_on_hand, 0)
        self.assertEqual(us_stock.quantity_available, 0)

    def test_multi_currency_journal_entry_balance_validation(self):
        cash_usd = LedgerAccount.objects.create(
            code='1010-USD',
            name='USA Cash Account',
            account_type=LedgerAccount.AccountType.ASSET,
            currency=self.usd,
            warehouse=self.us_wh,
        )
        sales_usd = LedgerAccount.objects.create(
            code='4010-USD',
            name='USA Sales Revenue',
            account_type=LedgerAccount.AccountType.REVENUE,
            currency=self.usd,
            warehouse=self.us_wh,
        )
        self.assertEqual(cash_usd.current_balance, Decimal('0.00'))

        je = JournalEntry.objects.create(
            entry_no='JE-2026-0001',
            description='USA order payment',
            transaction_currency=self.usd,
            exchange_rate_to_bdt=Decimal('120.000000'),
            status=JournalEntry.Status.POSTED,
        )
        JournalLine.objects.create(
            journal_entry=je,
            account=cash_usd,
            entry_type=JournalLine.EntryType.DEBIT,
            amount=Decimal('10.00'),
            base_amount_bdt=Decimal('1200.00'),
        )
        JournalLine.objects.create(
            journal_entry=je,
            account=sales_usd,
            entry_type=JournalLine.EntryType.CREDIT,
            amount=Decimal('10.00'),
            base_amount_bdt=Decimal('1200.00'),
        )
        je.validate_balanced()

        # Adding an extra unbalanced line must raise ValidationError
        JournalLine.objects.create(
            journal_entry=je,
            account=cash_usd,
            entry_type=JournalLine.EntryType.DEBIT,
            amount=Decimal('5.00'),
            base_amount_bdt=Decimal('600.00'),
        )
        with self.assertRaises(ValidationError):
            je.validate_balanced()
