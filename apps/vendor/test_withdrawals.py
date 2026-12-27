from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import Account
from apps.orders.models import Order, OrderItem
from apps.products.models import Category, Product
from apps.vendor.models import (
    CommissionSetting,
    SellerOrderCommission,
    SellerWithdrawalRequest,
    VendorStore,
)
from apps.vendor.utils import (
    get_seller_balance_summary,
    process_order_commissions,
)


class SellerWithdrawalSystemTests(TestCase):
    def setUp(self):
        self.admin = Account.objects.create_superuser(
            username='fin_admin', email='fin_admin@deshdoor.com', password='StrongPass123!'
        )
        self.seller = Account.objects.create_user(
            username='fin_seller',
            email='fin_seller@deshdoor.com',
            password='StrongPass123!',
            role=Account.Role.BD_VENDOR,
            vendor_status=Account.VendorStatus.APPROVED,
        )
        self.store = VendorStore.objects.create(
            owner=self.seller,
            name='Fin Store',
            slug='fin-store',
            country=VendorStore.Country.BD,
            payout_currency=VendorStore.PayoutCurrency.BDT,
            preferred_payout_method=VendorStore.PayoutMethod.BANK,
            account_holder_name='Rahim Mia',
            bank_name='Dutch-Bangla Bank',
            bank_account_number='1234567890',
            bank_branch_name='Gulshan',
        )
        self.customer = Account.objects.create_user(
            username='fin_customer',
            email='fin_customer@deshdoor.com',
            password='StrongPass123!',
            role=Account.Role.CUSTOMER,
        )
        self.category = Category.objects.create(name='Fin Category')
        self.product = Product.objects.create(
            vendor=self.seller,
            category=self.category,
            title='Fin Product',
            description='Fin product description',
            price=Decimal('1000.00'),
        )
        setting = CommissionSetting.get_solo()
        setting.default_type = 'percentage'
        setting.default_rate = Decimal('0.00')
        setting.min_withdrawal_bdt = Decimal('1000.00')
        setting.min_withdrawal_usd = Decimal('50.00')
        setting.save()

    def make_order(self, status, price=Decimal('1000.00'), quantity=1):
        order = Order.objects.create(
            user=self.customer,
            status=status,
            subtotal=price * quantity,
            delivery_charge=Decimal('100.00'),
            total_amount=price * quantity + Decimal('100.00'),
        )
        OrderItem.objects.create(
            order=order,
            product=self.product,
            quantity=quantity,
            price=price,
        )
        process_order_commissions(order)
        return order

    def test_delivered_order_credit_and_pending_balance(self):
        order = self.make_order(Order.StatusChoice.PROCESSING)
        comm = SellerOrderCommission.objects.get(order=order, seller=self.seller)
        self.assertEqual(comm.admin_commission_amount, Decimal('0.00'))
        self.assertEqual(comm.seller_earning_amount, Decimal('1000.00'))

        bal = get_seller_balance_summary(self.seller, self.store)
        self.assertEqual(bal['pending_balance'], Decimal('1000.00'))
        self.assertEqual(bal['total_delivered_earnings'], Decimal('0.00'))
        self.assertEqual(bal['available_balance'], Decimal('0.00'))

        order.status = Order.StatusChoice.DELIVERED
        order.save()
        process_order_commissions(order)

        bal = get_seller_balance_summary(self.seller, self.store)
        self.assertEqual(bal['pending_balance'], Decimal('0.00'))
        self.assertEqual(bal['total_delivered_earnings'], Decimal('1000.00'))
        self.assertEqual(bal['total_delivered_sales'], Decimal('1000.00'))
        self.assertEqual(bal['available_balance'], Decimal('1000.00'))

        cancelled = self.make_order(Order.StatusChoice.CANCELLED)
        bal = get_seller_balance_summary(self.seller, self.store)
        self.assertEqual(bal['pending_balance'], Decimal('0.00'))
        self.assertEqual(bal['total_delivered_earnings'], Decimal('1000.00'))
        self.assertTrue(SellerOrderCommission.objects.filter(order=cancelled).exists())

    def test_minimum_withdrawal_validation_and_request_creation(self):
        self.make_order(Order.StatusChoice.DELIVERED, price=Decimal('900.00'))  # available 900 < minimum 1000
        self.client.force_login(self.seller)
        with patch('apps.vendor.views._send_template_email'):
            res = self.client.post(reverse('vendor_earnings'), {'amount': '500'})
        self.assertEqual(res.status_code, 302)
        self.assertEqual(SellerWithdrawalRequest.objects.count(), 0)

        self.make_order(Order.StatusChoice.DELIVERED, price=Decimal('900.00'))  # available 1800
        with patch('apps.vendor.views._send_template_email'):
            res = self.client.post(reverse('vendor_earnings'), {'amount': '2000'})
        self.assertEqual(res.status_code, 302)
        self.assertEqual(SellerWithdrawalRequest.objects.count(), 0)

        with patch('apps.vendor.views._send_template_email'):
            res = self.client.post(reverse('vendor_earnings'), {'amount': '1200'})
        self.assertEqual(res.status_code, 302)
        req = SellerWithdrawalRequest.objects.get()
        self.assertEqual(req.status, SellerWithdrawalRequest.Status.PENDING)
        self.assertEqual(req.amount, Decimal('1200.00'))
        self.assertEqual(req.currency, 'BDT')
        self.assertEqual(req.payout_method, 'bank')
        self.assertEqual(req.payout_details_snapshot['bank_account_number'], '1234567890')

        bal = get_seller_balance_summary(self.seller, self.store)
        self.assertEqual(bal['pending_withdrawal_amount'], Decimal('1200.00'))
        self.assertEqual(bal['available_balance'], Decimal('600.00'))

        self.store.preferred_payout_method = ''
        self.store.save()
        SellerWithdrawalRequest.objects.all().delete()
        with patch('apps.vendor.views._send_template_email'):
            res = self.client.post(reverse('vendor_earnings'), {'amount': '1000'})
        self.assertEqual(res.status_code, 302)
        self.assertEqual(SellerWithdrawalRequest.objects.count(), 0)

    def test_admin_approve_and_reject_balance_math(self):
        self.make_order(Order.StatusChoice.DELIVERED)
        self.make_order(Order.StatusChoice.DELIVERED)  # delivered earnings 2000 (0% commission)

        req1 = SellerWithdrawalRequest.objects.create(
            seller=self.seller,
            store=self.store,
            amount=Decimal('1000.00'),
            currency='BDT',
            payout_method='bank',
            payout_details_snapshot={'payout_method_label': 'Bank Transfer', 'bank_account_number': '1234567890'},
        )
        bal = get_seller_balance_summary(self.seller, self.store)
        self.assertEqual(bal['pending_withdrawal_amount'], Decimal('1000.00'))
        self.assertEqual(bal['available_balance'], Decimal('1000.00'))

        self.client.force_login(self.admin)
        with patch('apps.vendor.views._send_template_email'):
            res = self.client.post(
                reverse('admin_withdrawal_action', args=[req1.pk]),
                {'action': 'paid'},
            )
        self.assertEqual(res.status_code, 302)
        req1.refresh_from_db()
        self.assertEqual(req1.status, SellerWithdrawalRequest.Status.PENDING)

        with patch('apps.vendor.views._send_template_email'):
            res = self.client.post(
                reverse('admin_withdrawal_action', args=[req1.pk]),
                {'action': 'paid', 'transaction_reference': 'TXN-1001', 'admin_note': 'Sent via bank'},
            )
        self.assertEqual(res.status_code, 302)
        req1.refresh_from_db()
        self.assertEqual(req1.status, SellerWithdrawalRequest.Status.PAID)
        self.assertEqual(req1.transaction_reference, 'TXN-1001')
        self.assertEqual(req1.processed_by, self.admin)
        self.assertIsNotNone(req1.processed_at)

        bal = get_seller_balance_summary(self.seller, self.store)
        self.assertEqual(bal['total_withdrawn'], Decimal('1000.00'))
        self.assertEqual(bal['available_balance'], Decimal('1000.00'))

        req2 = SellerWithdrawalRequest.objects.create(
            seller=self.seller,
            store=self.store,
            amount=Decimal('500.00'),
            currency='BDT',
            payout_method='bank',
            payout_details_snapshot={'payout_method_label': 'Bank Transfer'},
        )
        bal = get_seller_balance_summary(self.seller, self.store)
        self.assertEqual(bal['available_balance'], Decimal('500.00'))

        with patch('apps.vendor.views._send_template_email'):
            res = self.client.post(
                reverse('admin_withdrawal_action', args=[req2.pk]),
                {'action': 'rejected', 'admin_note': 'Wrong account details'},
            )
        self.assertEqual(res.status_code, 302)
        req2.refresh_from_db()
        self.assertEqual(req2.status, SellerWithdrawalRequest.Status.REJECTED)
        self.assertEqual(req2.admin_note, 'Wrong account details')

        bal = get_seller_balance_summary(self.seller, self.store)
        self.assertEqual(bal['pending_withdrawal_amount'], Decimal('0.00'))
        self.assertEqual(bal['total_withdrawn'], Decimal('1000.00'))
        self.assertEqual(bal['available_balance'], Decimal('1000.00'))

    def test_http_200_for_seller_earnings_and_admin_withdrawals(self):
        self.make_order(Order.StatusChoice.DELIVERED)
        SellerWithdrawalRequest.objects.create(
            seller=self.seller,
            store=self.store,
            amount=Decimal('1000.00'),
            currency='BDT',
            payout_method='bank',
            payout_details_snapshot={'payout_method_label': 'Bank Transfer', 'bank_account_number': '1234567890'},
        )

        self.client.force_login(self.seller)
        self.assertEqual(self.client.get(reverse('vendor_earnings')).status_code, 200)
        self.assertEqual(self.client.get('/vendor/dashboard/vendor/earnings/').status_code, 200)

        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse('admin_withdrawals')).status_code, 200)
        self.assertEqual(self.client.get('/vendor/dashboard/admin/withdrawals/').status_code, 200)
        self.assertEqual(self.client.get(reverse('admin_commission_settings')).status_code, 200)
        self.assertEqual(self.client.get(reverse('admin_commission_report')).status_code, 200)
