from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse

from apps.accounts.models import Account, EmailVerificationOTP
from apps.orders.models import Cart, CartItem, Order
from apps.products.models import Product
from apps.setting.models import EmailOTPSettings


@override_settings(SECRET_KEY='checkout-email-otp-tests-secret')
class CheckoutEmailOTPTests(TestCase):
    @patch('apps.accounts.email_verification.send_configured_email')
    def test_guest_checkout_creates_inactive_account_until_email_is_verified(self, send_email):
        vendor = Account.objects.create_user(
            username='checkout_otp_vendor',
            password='StrongPass123!',
            role=Account.Role.VENDOR,
        )
        product = Product.objects.create(
            vendor=vendor,
            title='Checkout OTP product',
            description='Product for the checkout email verification test.',
            price=Decimal('100.00'),
            image='products/test.jpg',
        )
        email_settings = EmailOTPSettings.get_solo()
        email_settings.email_otp_enabled = False
        email_settings.set_smtp_password('test-smtp-password')
        email_settings.save()

        self.client.get(reverse('checkout'))
        session = self.client.session
        session.save()
        cart = Cart.objects.get(session_key=session.session_key)
        CartItem.objects.create(cart=cart, product=product)
        checkout_response = self.client.get(reverse('checkout'))
        self.assertContains(checkout_response, 'name="email"')
        self.assertContains(checkout_response, 'An account will be created at checkout')
        self.assertTrue(checkout_response.context['form'].fields['email'].required)
        self.assertNotContains(checkout_response, 'Phone Verification')

        with patch('apps.accounts.email_verification.secrets.randbelow', return_value=234567):
            response = self.client.post(reverse('checkout'), {
                'full_name': 'Checkout Customer',
                'email': 'checkout@example.com',
                'phone_number': '01712345678',
                'district': 'Dhaka',
                'thana': 'Dhanmondi',
                'shipping_address': 'House 1, Road 1',
            })

        self.assertRedirects(response, reverse('verify_email'))
        user = Account.objects.get(email='checkout@example.com')
        self.assertFalse(user.is_active)
        self.assertEqual(Order.objects.get().user, user)
        verification = EmailVerificationOTP.objects.get(user=user)
        self.assertTrue(verification.otp_hash)
        send_email.assert_called_once()

        verify_response = self.client.post(reverse('verify_email'), {
            'email': user.email,
            'otp': '234567',
        })
        self.assertRedirects(verify_response, reverse('login'))
        user.refresh_from_db()
        self.assertTrue(user.is_active)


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

        # Test BD -> USA International Shipping in USD & BDT (3.0 kg chargeable, 1.0 kg base)
        # $15.00 base + (2.0 kg * $12.00) = $39.00 USD * 120 = ৳4680.00
        usa_totals = calculate_cart_totals(cart, delivery_zone='bd_to_usa')
        self.assertEqual(usa_totals['delivery_charge_usd'], Decimal('39.00'))
        self.assertEqual(usa_totals['delivery_charge'], Decimal('4680.00'))

        # Test custom ShippingRatePlan (e.g. 5kg Cargo Rate: 5kg slab = $45 + $8/kg)
        from apps.products.models import ShippingRatePlan
        plan_5kg = ShippingRatePlan.objects.create(
            name='5kg Cargo Rate',
            shipping_zone=ShippingRatePlan.Zone.BD_TO_USA,
            weight_slab_kg=Decimal('5.00'),
            base_charge_usd=Decimal('45.00'),
            extra_per_kg_usd=Decimal('8.00'),
        )
        product.shipping_rate_plan = plan_5kg
        product.save()
        plan_totals = calculate_cart_totals(cart, delivery_zone='bd_to_usa')
        # 3.0 kg <= 5.0 kg slab -> flat $45.00 USD * 120 = ৳5400.00
        self.assertEqual(plan_totals['delivery_charge_usd'], Decimal('45.00'))
        self.assertEqual(plan_totals['delivery_charge'], Decimal('5400.00'))
