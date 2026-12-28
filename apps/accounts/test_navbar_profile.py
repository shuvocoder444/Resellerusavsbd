import base64

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.vendor.models import VendorStore

from .models import Account

# 1x1 transparent PNG
TINY_PNG = base64.b64decode(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII='
)


@override_settings(MEDIA_ROOT='test_media')
class NavbarProfileTests(TestCase):
    password = 'StrongPass123!'

    def setUp(self):
        self.admin = Account.objects.create_user(
            username='admin_alice',
            password=self.password,
            role=Account.Role.ADMIN,
            first_name='Alice',
            last_name='Admin',
            email='alice@example.com',
        )
        Account.objects.filter(pk=self.admin.pk).update(is_staff=True, is_superuser=False)
        self.admin.refresh_from_db()

        self.seller = Account.objects.create_user(
            username='seller_bob',
            password=self.password,
            role=Account.Role.BD_VENDOR,
            vendor_status=Account.VendorStatus.APPROVED,
            first_name='Bob',
            last_name='Seller',
        )
        self.store = VendorStore.objects.create(
            owner=self.seller,
            name='Bob Fashion Store',
            slug='bob-fashion-store',
            country=VendorStore.Country.BD,
        )

        self.customer = Account.objects.create_user(
            username='customer_cara',
            password=self.password,
            role=Account.Role.CUSTOMER,
            first_name='Cara',
            last_name='Customer',
        )

    def test_customer_navbar_and_profile_page(self):
        self.client.force_login(self.customer)
        response = self.client.get(reverse('customer_profile'))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertNotIn('John Doe', html)
        self.assertIn('Cara Customer', html)
        self.assertIn('Customer', html)
        self.assertIn(reverse('customer_profile'), html)
        self.assertIn(reverse('customer_orders'), html)
        self.assertIn('>C</span>', html)  # initials avatar fallback

    def test_seller_navbar_and_profile_page(self):
        self.client.force_login(self.seller)
        response = self.client.get(reverse('vendor_profile'))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertNotIn('John Doe', html)
        self.assertIn('Bob Seller', html)
        self.assertIn('BD Seller', html)
        self.assertIn('Bob Fashion Store', html)
        self.assertIn(reverse('vendor_profile'), html)
        self.assertIn(reverse('vendor_earnings'), html)
        self.assertIn(reverse('store_profile', kwargs={'slug': self.store.slug}), html)

    def test_admin_navbar_and_profile_page(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse('admin_profile'))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertNotIn('John Doe', html)
        self.assertIn('Alice Admin', html)
        self.assertIn('Admin', html)
        self.assertIn(reverse('update_site_settings'), html)
        self.assertIn('>A</span>', html)

    def test_admin_profile_update_and_password_change(self):
        self.client.force_login(self.admin)
        response = self.client.post(reverse('admin_profile'), {
            'action': 'update_profile',
            'first_name': 'Alicia',
            'last_name': 'Root',
            'email': 'alicia@example.com',
            'phone_number': '01700000000',
        })
        self.assertRedirects(response, reverse('admin_profile'))
        self.admin.refresh_from_db()
        self.assertEqual(self.admin.first_name, 'Alicia')
        self.assertEqual(self.admin.last_name, 'Root')
        self.assertEqual(self.admin.email, 'alicia@example.com')
        self.assertEqual(self.admin.phone_number, '01700000000')

        response = self.client.post(reverse('admin_profile'), {
            'action': 'change_password',
            'old_password': self.password,
            'new_password': 'NewPass123!',
            'confirm_password': 'NewPass123!',
        })
        self.assertRedirects(response, reverse('admin_profile'))
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.check_password('NewPass123!'))

    def test_vendor_profile_allows_avatar_update(self):
        self.client.force_login(self.seller)
        avatar = SimpleUploadedFile('avatar.png', TINY_PNG, content_type='image/png')
        response = self.client.post(reverse('vendor_profile'), {
            'shop_name': 'Bob Fashion Store',
            'first_name': 'Bob',
            'last_name': 'Seller',
            'email': 'bob@example.com',
            'payout_currency': 'BDT',
            'avatar': avatar,
        })
        self.assertRedirects(response, reverse('vendor_profile'))
        self.seller.refresh_from_db()
        self.assertTrue(self.seller.avatar)
        self.assertTrue(self.seller.avatar.name)

    def test_non_admin_cannot_access_admin_profile(self):
        self.client.force_login(self.customer)
        self.assertEqual(self.client.get(reverse('admin_profile')).status_code, 302)
        self.client.force_login(self.seller)
        self.assertEqual(self.client.get(reverse('admin_profile')).status_code, 302)


@override_settings(MEDIA_ROOT='test_media')
class SuperAdminNavbarTests(TestCase):
    def test_superuser_sees_super_admin_label(self):
        user = Account.objects.create_superuser(
            username='root_user',
            email='root@example.com',
            password='StrongPass123!',
            first_name='Root',
        )
        self.client.force_login(user)
        response = self.client.get(reverse('admin_profile'))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn('Root', html)
        self.assertIn('Super Admin', html)
