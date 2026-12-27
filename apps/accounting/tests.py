from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import Account
from apps.orders.models import Order
from apps.vendor.models import SellerWithdrawalRequest, VendorStore

from .models import CashDeposit, DepositCategory, OperatingExpense, OwnerWithdrawal
from .services import get_cash_overview


class AccountingCashFlowTests(TestCase):
    def setUp(self):
        self.admin = Account.objects.create_superuser(
            username='acc_admin', email='acc_admin@deshdoor.com', password='StrongPass123!'
        )
        self.customer = Account.objects.create_user(
            username='acc_customer',
            email='acc_customer@deshdoor.com',
            password='StrongPass123!',
            role=Account.Role.CUSTOMER,
        )
        self.seller = Account.objects.create_user(
            username='acc_seller',
            email='acc_seller@deshdoor.com',
            password='StrongPass123!',
            role=Account.Role.BD_VENDOR,
            vendor_status=Account.VendorStatus.APPROVED,
        )
        self.store = VendorStore.objects.create(
            owner=self.seller, name='Acc Store', slug='acc-store',
        )

    def make_paid_order(self, total='1000.00', subtotal='900.00', delivery='100.00'):
        return Order.objects.create(
            user=self.customer,
            status=Order.StatusChoice.PROCESSING,
            payment_status=Order.PaymentStatus.PAID,
            payment_method='stripe',
            subtotal=Decimal(subtotal),
            delivery_charge=Decimal(delivery),
            total_amount=Decimal(total),
        )

    def test_inflow_and_outflow_math(self):
        self.make_paid_order()
        category, _ = DepositCategory.objects.get_or_create(name='Owner Capital')
        CashDeposit.objects.create(
            category=category, title='Initial capital',
            amount=Decimal('500.00'), payment_channel='cash',
        )
        SellerWithdrawalRequest.objects.create(
            seller=self.seller, store=self.store,
            amount=Decimal('200.00'), currency=SellerWithdrawalRequest.Currency.USD,
            payout_method='bank', status=SellerWithdrawalRequest.Status.PAID,
        )
        OperatingExpense.objects.create(
            title='Packaging materials', expense_category='packaging',
            amount=Decimal('100.00'),
        )
        OwnerWithdrawal.objects.create(title='Owner drawing', amount=Decimal('50.00'))

        overview = get_cash_overview()
        self.assertEqual(overview['order_collections'], Decimal('1000.00'))
        self.assertEqual(overview['product_sales'], Decimal('900.00'))
        self.assertEqual(overview['delivery_collected'], Decimal('100.00'))
        self.assertEqual(overview['total_inflow'], Decimal('1500.00'))
        self.assertEqual(overview['seller_payouts'], Decimal('200.00'))
        self.assertEqual(overview['operating_expenses'], Decimal('100.00'))
        self.assertEqual(overview['owner_withdrawals'], Decimal('50.00'))
        self.assertEqual(overview['total_outflow'], Decimal('350.00'))
        self.assertEqual(overview['in_hand_cash'], Decimal('1150.00'))

    def test_cancelled_and_refunded_orders_are_excluded(self):
        self.make_paid_order()
        Order.objects.create(
            user=self.customer, status=Order.StatusChoice.CANCELLED,
            payment_status=Order.PaymentStatus.PAID, total_amount=Decimal('500.00'),
        )
        Order.objects.create(
            user=self.customer, status=Order.StatusChoice.PROCESSING,
            payment_status=Order.PaymentStatus.REFUNDED, total_amount=Decimal('700.00'),
        )
        overview = get_cash_overview()
        self.assertEqual(overview['order_collections'], Decimal('1000.00'))

    def test_http_pages_admin_and_non_admin(self):
        self.client.force_login(self.admin)
        pages = [
            '/accounting/overview/',
            '/accounting/deposits/',
            '/accounting/withdrawals/',
            '/accounting/expenses/',
            '/accounting/deposit-categories/',
            '/accounting/history/',
            '/dashboard/admin/accounting/overview/',
        ]
        for url in pages:
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200, f'{url} returned {response.status_code}')

        self.client.force_login(self.customer)
        for url in pages:
            response = self.client.get(url)
            self.assertIn(response.status_code, (302, 403), f'{url} returned {response.status_code}')

    def test_creating_deposit_expense_and_withdrawal_updates_cash(self):
        self.make_paid_order()  # inflow 1000

        self.client.force_login(self.admin)

        category, _ = DepositCategory.objects.get_or_create(name='Owner Capital')
        self.client.post(reverse('accounting_deposits'), {
            'action': 'create',
            'category': category.pk,
            'title': 'Owner top-up',
            'amount': '300.00',
            'payment_channel': 'bank',
            'deposit_date': '2026-12-26',
        })
        self.assertEqual(CashDeposit.objects.count(), 1)
        self.assertEqual(get_cash_overview()['in_hand_cash'], Decimal('1300.00'))

        self.client.post(reverse('accounting_expenses'), {
            'action': 'create',
            'title': 'Server bill',
            'expense_category': 'software_server',
            'amount': '120.00',
            'payment_channel': 'bank',
            'expense_date': '2026-12-26',
        })
        self.assertEqual(OperatingExpense.objects.count(), 1)
        self.assertEqual(get_cash_overview()['in_hand_cash'], Decimal('1180.00'))

        self.client.post(reverse('accounting_withdrawals'), {
            'action': 'create',
            'title': 'Owner drawing',
            'amount': '80.00',
            'payment_channel': 'cash',
            'withdrawal_date': '2026-12-26',
        })
        self.assertEqual(OwnerWithdrawal.objects.count(), 1)
        self.assertEqual(get_cash_overview()['in_hand_cash'], Decimal('1100.00'))
