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
        email_settings.email_otp_enabled = True
        email_settings.set_smtp_password('test-smtp-password')
        email_settings.save()

        self.client.get(reverse('checkout'))
        session = self.client.session
        session['checkout_otp_verified'] = True
        session['checkout_verified_phone'] = '01712345678'
        session.save()
        cart = Cart.objects.get(session_key=session.session_key)
        CartItem.objects.create(cart=cart, product=product)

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
        self.assertTrue(EmailVerificationOTP.objects.filter(user=user).exists())
        send_email.assert_called_once()
