from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse

from apps.accounts.models import Account, EmailVerificationOTP
from apps.orders.models import Cart, CartItem, Order
from apps.products.models import Product
from apps.setting.models import EmailOTPSettings


@override_settings(SECRET_KEY='checkout-email-otp-tests-secret')
class CheckoutLoginRequiredTests(TestCase):
    def test_guest_checkout_redirects_to_login_and_logged_in_customer_can_checkout(self):
        vendor = Account.objects.create_user(
            username='checkout_otp_vendor',
            password='StrongPass123!',
            role=Account.Role.VENDOR,
        )
        product = Product.objects.create(
            vendor=vendor,
            title='Checkout OTP product',
            description='Product for the checkout login requirement test.',
            price=Decimal('100.00'),
            image='products/test.jpg',
        )
        customer = Account.objects.create_user(
            username='checkout_customer',
            password='StrongPass123!',
            role=Account.Role.CUSTOMER,
        )
        cart = Cart.objects.create(user=customer)
        CartItem.objects.create(cart=cart, product=product)

        # Guest cannot open checkout; redirected to login with next=checkout.
        response = self.client.get(reverse('checkout'))
        self.assertRedirects(
            response,
            f"{reverse('login')}?next={reverse('checkout')}",
            fetch_redirect_response=False,
        )

        # Logged-in customer can open checkout and see the form.
        self.client.force_login(customer)
        checkout_response = self.client.get(reverse('checkout'))
        self.assertEqual(checkout_response.status_code, 200)
        self.assertContains(checkout_response, 'name="email"')


class DeliveryWeightAndCartonTests(TestCase):
    def test_weight_and_carton_dimensions_delivery_surcharge(self):
        from apps.orders.views import calculate_cart_totals
        from apps.products.models import DeliverySettings

        vendor = Account.objects.create_user(
            username='deliv_vendor',
            password='StrongPass123!',
            role=Account.Role.BD_VENDOR,
        )
        customer = Account.objects.create_user(
            username='deliv_customer',
            password='StrongPass123!',
            role=Account.Role.CUSTOMER,
        )
        product = Product.objects.create(
            vendor=vendor,
            title='Heavy Carton Item',
            price=Decimal('500.00'),
            actual_weight=Decimal('1.000'),
            weight_unit='kg',
            carton_length=Decimal('30.00'),
            carton_width=Decimal('20.00'),
            carton_height=Decimal('25.00'),
            dimension_unit='cm',
        )
        DeliverySettings.objects.create(
            inside_dhaka_charge=Decimal('60.00'),
            outside_dhaka_charge=Decimal('120.00'),
            free_weight_limit_kg=Decimal('1.00'),
            extra_per_kg_inside_dhaka=Decimal('20.00'),
            extra_per_kg_outside_dhaka=Decimal('30.00'),
        )
        cart = Cart.objects.create(user=customer)
        CartItem.objects.create(cart=cart, product=product, quantity=1)
        totals = calculate_cart_totals(cart, delivery_zone='inside')

        self.assertEqual(totals['total_actual_weight_kg'], Decimal('1.000'))
        self.assertEqual(totals['total_volumetric_weight_kg'], Decimal('3.000'))
        self.assertEqual(totals['total_chargeable_weight_kg'], Decimal('3.000'))
        self.assertEqual(totals['weight_surcharge'], Decimal('40.00'))
        self.assertEqual(totals['delivery_charge'], Decimal('100.00'))
        self.assertIn('30.00x20.00x25.00 cm', totals['carton_summary'])

        # BD -> USA shipping is merged into product price, never shown as a separate delivery charge.
        usa_totals = calculate_cart_totals(cart, delivery_zone='bd_to_usa')
        self.assertEqual(usa_totals['bd_to_usa_shipping_usd'], Decimal('0.00'))
        self.assertEqual(usa_totals['delivery_charge_usd'], Decimal('0.00'))
        self.assertEqual(usa_totals['subtotal'], Decimal('500.00'))

        # Test custom ShippingRatePlan (e.g. 5kg Cargo Rate: 0-5kg range = flat $45)
        from apps.products.models import ShippingRatePlan
        plan_5kg = ShippingRatePlan.objects.create(
            name='5kg Cargo Rate',
            shipping_zone=ShippingRatePlan.Zone.BD_TO_USA,
            weight_from_kg=Decimal('0.00'),
            weight_to_kg=Decimal('5.00'),
            base_charge_usd=Decimal('45.00'),
        )
        product.shipping_rate_plan = plan_5kg
        product.save()
        plan_totals = calculate_cart_totals(cart, delivery_zone='bd_to_usa')
        # Flat $45.00 * 120 = ৳5400.00 BD shipping merged into the item price.
        self.assertEqual(plan_totals['subtotal'], Decimal('5900.00'))
        self.assertEqual(plan_totals['bd_to_usa_shipping_usd'], Decimal('0.00'))
        self.assertEqual(plan_totals['delivery_charge'], Decimal('0.00'))


class USAZoneLocationTaxTests(TestCase):
    def setUp(self):
        import shutil
        import tempfile
        from apps.products.models import DeliverySettings

        self._media_dir = tempfile.mkdtemp()
        self._override = override_settings(MEDIA_ROOT=self._media_dir)
        self._override.enable()
        self.addCleanup(self._override.disable)
        self.addCleanup(shutil.rmtree, self._media_dir, True)
        DeliverySettings.objects.create(bdt_per_usd_rate=Decimal('120.00'))

    def test_state_selection_applies_zone_tax_rate_and_shipping(self):
        from apps.orders.views import calculate_cart_totals, get_usa_zone_rates, save_usa_zone_rates

        rates = get_usa_zone_rates()
        rates['A']['under_1lb'] = '5.50'
        rates['A']['tax_rate'] = '10.00'
        save_usa_zone_rates(rates)

        vendor = Account.objects.create_user(
            username='usa_tax_vendor',
            password='StrongPass123!',
            role=Account.Role.USA_VENDOR,
        )
        customer = Account.objects.create_user(
            username='usa_tax_customer',
            password='StrongPass123!',
            role=Account.Role.CUSTOMER,
        )
        product = Product.objects.create(
            vendor=vendor,
            title='Taxable USA Item',
            price=Decimal('1200.00'),
            actual_weight=Decimal('0.100'),
            weight_unit='kg',
        )
        cart = Cart.objects.create(user=customer)
        CartItem.objects.create(cart=cart, product=product, quantity=1)

        totals = calculate_cart_totals(cart, delivery_zone='usa_domestic', us_state='NY')
        self.assertEqual(totals['subtotal_usd'], Decimal('10.00'))
        self.assertEqual(totals['usa_zone_shipping_usd'], Decimal('5.50'))
        self.assertEqual(totals['usa_tax_rate'], Decimal('10.00'))
        self.assertEqual(totals['tax_amount_usd'], Decimal('1.00'))
        self.assertEqual(totals['grand_total_usd'], Decimal('16.50'))

    def test_checkout_saves_tax_and_charges_exact_total(self):
        from apps.orders.views import get_usa_zone_rates, save_usa_zone_rates

        rates = get_usa_zone_rates()
        rates['A']['under_1lb'] = '5.50'
        rates['A']['tax_rate'] = '5.00'
        save_usa_zone_rates(rates)

        vendor = Account.objects.create_user(
            username='checkout_tax_vendor',
            password='StrongPass123!',
            role=Account.Role.USA_VENDOR,
        )
        customer = Account.objects.create_user(
            username='checkout_tax_customer',
            password='StrongPass123!',
            role=Account.Role.CUSTOMER,
        )
        product = Product.objects.create(
            vendor=vendor,
            title='Checkout Tax Item',
            price=Decimal('1200.00'),
            actual_weight=Decimal('0.100'),
            weight_unit='kg',
        )
        cart = Cart.objects.create(user=customer)
        CartItem.objects.create(cart=cart, product=product, quantity=1)
        self.client.force_login(customer)

        with patch('apps.orders.stripe_payments.create_checkout_session', return_value='/fake-stripe/'):
            response = self.client.post(reverse('checkout'), {
                'full_name': 'Tax Customer',
                'email': 'tax@example.com',
                'phone_number': '+15551234567',
                'shipping_country': 'US',
                'shipping_zone_type': 'usa_domestic',
                'us_state': 'NY',
                'us_city': 'New York',
                'us_zip_code': '10001',
                'district': '',
                'thana': '',
                'shipping_address': '123 Main Street',
            })
        self.assertEqual(response.status_code, 302)

        order = Order.objects.latest('id')
        self.assertEqual(order.tax_rate, Decimal('5.00'))
        self.assertEqual(order.tax_amount_usd, Decimal('0.50'))
        self.assertEqual(order.total_amount_usd, Decimal('16.00'))
        self.assertEqual(order.tax_amount, Decimal('60.00'))
