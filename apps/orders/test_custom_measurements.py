from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import Account
from apps.orders.measurements import MEASUREMENT_FIELDS, MEASUREMENT_KEYS
from apps.orders.models import Cart, CartItem, Order, OrderItem
from apps.products.forms import ProductForm
from apps.products.models import Product


class CustomMeasurementTests(TestCase):
    def setUp(self):
        self.vendor = Account.objects.create_user(
            username='measure_vendor',
            password='StrongPass123!',
            role=Account.Role.VENDOR,
        )
        self.customer = Account.objects.create_user(
            username='measure_customer',
            password='StrongPass123!',
            role=Account.Role.CUSTOMER,
        )
        self.product = Product.objects.create(
            vendor=self.vendor,
            title='Custom Three Piece',
            description='Custom tailored three piece.',
            price=Decimal('1500.00'),
            image='products/test.jpg',
            is_active=True,
            status=Product.StatusChoice.PUBLISHED,
        )

    def test_normal_product_does_not_render_measurement_form(self):
        self.assertFalse(self.product.has_custom_measurement)
        response = self.client.get(reverse('product_detail', args=[self.product.slug]))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'customMeasurementCard')
        self.assertNotContains(response, 'Three-Piece Custom Measurement Form')
        for key in MEASUREMENT_KEYS:
            self.assertNotContains(response, f'name="measurement_{key}"')

    def test_custom_product_renders_all_19_measurement_fields(self):
        self.product.has_custom_measurement = True
        self.product.save(update_fields=['has_custom_measurement'])
        response = self.client.get(reverse('product_detail', args=[self.product.slug]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'customMeasurementCard')
        self.assertContains(response, 'Three-Piece Custom Measurement Form')
        for field in MEASUREMENT_FIELDS:
            self.assertContains(response, f'name="measurement_{field["key"]}"')
            self.assertContains(response, f'data-marker="{field["number"]}"', count=None)
        self.assertEqual(len(MEASUREMENT_FIELDS), 19)
        # Customer name and order number fields must not appear.
        self.assertNotContains(response, 'name="customer_name"')
        self.assertNotContains(response, 'name="order_number"')

    def test_product_form_includes_custom_measurement_toggle(self):
        self.assertIn('has_custom_measurement', ProductForm().fields)

    def test_add_to_cart_with_measurements_saves_json_and_merges_only_identical(self):
        self.product.has_custom_measurement = True
        self.product.save(update_fields=['has_custom_measurement'])
        measurements = {'shoulder': 16.5, 'bust': 38.0, 'length': 42.0}
        url = reverse('add_to_cart', args=[self.product.pk])

        response = self.client.post(url, {
            'quantity': '1',
            'selected_size': 'M',
            'custom_measurements': '{"shoulder": "16.5", "bust": "38.0", "length": "42.0"}',
        })
        self.assertEqual(response.status_code, 302)
        item = CartItem.objects.get(product=self.product)
        self.assertEqual(item.custom_measurements, measurements)
        self.assertEqual(item.quantity, 1)

        # Same measurements merge into the existing cart item.
        self.client.post(url, {
            'quantity': '1',
            'selected_size': 'M',
            'custom_measurements': '{"shoulder": "16.5", "bust": "38.0", "length": "42.0"}',
        })
        self.assertEqual(CartItem.objects.filter(product=self.product).count(), 1)
        item.refresh_from_db()
        self.assertEqual(item.quantity, 2)

        # Different measurements create a separate cart item.
        self.client.post(url, {
            'quantity': '1',
            'selected_size': 'M',
            'custom_measurements': '{"shoulder": "17.0", "bust": "40.0"}',
        })
        self.assertEqual(CartItem.objects.filter(product=self.product).count(), 2)

    def test_add_to_cart_rejects_missing_measurements_for_custom_product(self):
        self.product.has_custom_measurement = True
        self.product.tailor_price = Decimal('500.00')
        self.product.save(update_fields=['has_custom_measurement', 'tailor_price'])
        url = reverse('add_to_cart', args=[self.product.pk])

        # Selecting Tailor without measurements is rejected
        response = self.client.post(url, {'quantity': '1', 'use_tailor': '1'}, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(CartItem.objects.filter(product=self.product).exists())

        # Unstitched purchase without Tailor succeeds at normal base price
        self.client.post(url, {'quantity': '1'}, follow=True)
        unstitched = CartItem.objects.get(product=self.product)
        self.assertIsNone(unstitched.custom_measurements)
        self.assertEqual(unstitched.base_unit_price, self.product.price)

        # Tailor purchase with measurements includes tailor_price
        self.client.post(url, {
            'quantity': '1',
            'use_tailor': '1',
            'custom_measurements': '{"shoulder": "16.5", "bust": "38.0"}',
        }, follow=True)
        tailored = CartItem.objects.filter(product=self.product, custom_measurements__isnull=False).first()
        self.assertIsNotNone(tailored)
        self.assertEqual(tailored.base_unit_price, self.product.price + Decimal('500.00'))

    def test_checkout_transfers_measurements_and_order_detail_shows_them(self):
        self.product.has_custom_measurement = True
        self.product.save(update_fields=['has_custom_measurement'])
        self.client.force_login(self.customer)
        cart = Cart.objects.create(user=self.customer)
        measurements = {
            'shoulder': 16.5,
            'bust': 38.0,
            'length': 42.0,
            'pant_length': 39.5,
            'front_rise': 11.0,
        }
        CartItem.objects.create(
            cart=cart,
            product=self.product,
            quantity=1,
            size_name='M',
            custom_measurements=measurements,
        )

        with patch('apps.orders.stripe_payments.create_checkout_session', return_value='/fake-stripe/'):
            response = self.client.post(reverse('checkout'), {
                'full_name': 'Measure Customer',
                'email': 'measure@example.com',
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
        order_item = OrderItem.objects.get(order=order, product=self.product)
        self.assertEqual(order_item.custom_measurements, measurements)

        detail_response = self.client.get(reverse('customer_order_detail', args=[order.pk]))
        self.assertEqual(detail_response.status_code, 200)
        self.assertContains(detail_response, 'View Measurements')
        self.assertContains(detail_response, 'Shoulder')
        self.assertContains(detail_response, '16.5 inch')
        self.assertContains(detail_response, 'Front rise')
        self.assertContains(detail_response, '11.0 inch')
