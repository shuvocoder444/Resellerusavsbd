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


class BrandingPricingUpdatesTests(TestCase):
    def setUp(self):
        self.customer = Account.objects.create_user(
            username='branding_customer', password='StrongPass123!', role=Account.Role.CUSTOMER
        )

    def test_unified_product_price_merges_bd_to_usa_shipping(self):
        from apps.products.models import DeliverySettings, Product, ShippingRatePlan

        DeliverySettings.objects.create(bdt_per_usd_rate=Decimal('120.00'))
        vendor = Account.objects.create_user(
            username='unified_vendor', password='StrongPass123!', role=Account.Role.BD_VENDOR
        )
        plan = ShippingRatePlan.objects.create(
            name='2kg BD to USA',
            shipping_zone=ShippingRatePlan.Zone.BD_TO_USA,
            base_charge_usd=Decimal('15.00'),
            is_active=True,
        )
        product = Product.objects.create(
            vendor=vendor,
            title='Unified Price Product',
            price=Decimal('1200.00'),
            shipping_rate_plan=plan,
        )
        self.assertEqual(product.price_usd, 10.0)
        self.assertEqual(product.display_price_usd, 25.0)

        from django.conf import settings
        detail_html = (settings.BASE_DIR / 'apps/products/templates/frontend/product_detail.html').read_text(encoding='utf-8')
        self.assertNotIn('Includes $', detail_html)
        self.assertNotIn('Includes ${{ product.shipping_charge_usd', detail_html)
        self.assertIn('product.display_price_usd', detail_html)
        self.assertIn('id="buyBoxPrice">$ {{ product.display_price_usd', detail_html)

    def test_seller_earning_excludes_shipping_merged_in_item_price(self):
        vendor = Account.objects.create_user(
            username='shipping_split_vendor', password='StrongPass123!', role=Account.Role.BD_VENDOR
        )
        product = Product.objects.create(
            vendor=vendor,
            title='Seller Base Price Product',
            price=Decimal('1200.00'),
        )
        order = Order.objects.create(
            user=self.customer,
            status=Order.StatusChoice.PROCESSING,
            subtotal=Decimal('3000.00'),
            delivery_charge=Decimal('0.00'),
            total_amount=Decimal('3000.00'),
        )
        OrderItem.objects.create(
            order=order,
            product=product,
            quantity=1,
            price=Decimal('3000.00'),
        )
        process_order_commissions(order)
        comm = SellerOrderCommission.objects.get(order=order, seller=vendor)
        self.assertEqual(comm.seller_earning_amount, Decimal('1200.00'))

    def test_plan_form_has_no_commission_rate_field(self):
        from django.conf import settings
        plan_form_html = (settings.BASE_DIR / 'apps/vendor/templates/vendor/admin/plan_form.html').read_text(encoding='utf-8')
        plan_list_html = (settings.BASE_DIR / 'apps/vendor/templates/vendor/admin/plan_list.html').read_text(encoding='utf-8')
        self.assertNotIn('Plan Commission Rate', plan_form_html)
        self.assertNotIn('form.commission_rate', plan_form_html)
        self.assertIn('Configure plan details, duration, and product upload limit', plan_form_html)
        self.assertNotIn('Commission Rate', plan_list_html)
        self.assertNotIn('plan.commission_rate', plan_list_html)

    def test_branded_email_uses_brand_colors_and_otp_box(self):
        from apps.setting.emailing import build_branded_email_html

        html = build_branded_email_html(
            'DeshDoor email verification code',
            'Your DeshDoor verification OTP: 482910\n\nUse this code within 5 minutes.',
        )
        self.assertIn('#039402', html)
        self.assertIn('#fa9001', html)
        self.assertIn('rgb(3, 148, 2)', html)
        self.assertIn('border: 2px dashed rgb(250, 144, 1)', html)
        self.assertIn('font-size: 30px', html)
        self.assertIn('letter-spacing: 6px', html)
        self.assertIn('user-select: all', html)
        self.assertIn('482910', html)

    def test_auth_pages_return_200_without_red_button_hover(self):
        for url_name in ['login', 'register_customer', 'register_vendor']:
            response = self.client.get(reverse(url_name))
            self.assertEqual(response.status_code, 200, url_name)
            self.assertNotIn('e01f45', response.content.decode('utf-8'))
        self.client.force_login(self.customer)
        verify_response = self.client.get(reverse('verify_email'))
        self.assertEqual(verify_response.status_code, 200)
        self.assertNotIn('e01f45', verify_response.content.decode('utf-8'))
