from django.test import TestCase
from django.urls import reverse
from apps.accounts.models import Account
from apps.vendor.models import VendorStore


class BDAndUSAVendorKYCTests(TestCase):
    def setUp(self):
        self.admin = Account.objects.create_superuser(
            username='kyc_admin', email='kyc_admin@deshidoor.com', password='StrongPass123!'
        )

    def test_usa_vendor_registration_creates_usa_vendor_and_usd_store(self):
        response = self.client.post(reverse('register_vendor'), {
            'country': 'US',
            'shop_name': 'NY Tech Store',
            'first_name': 'John',
            'phone_number': '+15551234567',
            'email': 'nytech@example.com',
            'password1': 'StrongPass123!',
            'password2': 'StrongPass123!',
        })
        self.assertEqual(response.status_code, 302)
        user = Account.objects.get(email='nytech@example.com')
        self.assertEqual(user.role, Account.Role.USA_VENDOR)
        self.assertEqual(user.store.country, VendorStore.Country.US)
        self.assertEqual(user.store.payout_currency, VendorStore.PayoutCurrency.USD)
        self.assertEqual(user.store.kyc_status, VendorStore.KYCStatus.NOT_SUBMITTED)

    def test_vendor_kyc_submission_and_admin_approval(self):
        vendor = Account.objects.create_user(
            username='bd_seller',
            password='StrongPass123!',
            role=Account.Role.BD_VENDOR,
            vendor_status=Account.VendorStatus.APPROVED,
        )
        store = VendorStore.objects.create(
            owner=vendor,
            name='Dhaka Craft',
            slug='dhaka-craft',
            country=VendorStore.Country.BD,
            payout_currency=VendorStore.PayoutCurrency.BDT,
        )
        self.client.force_login(vendor)
        res = self.client.post(reverse('vendor_profile'), {
            'shop_name': 'Dhaka Craft',
            'first_name': 'Rahim',
            'last_name': 'Mia',
            'email': 'rahim@example.com',
            'country': 'BD',
            'payout_currency': 'BDT',
            'nid_number': '1990123456789',
            'bd_district': 'Dhaka',
        })
        self.assertEqual(res.status_code, 302)
        store.refresh_from_db()
        self.assertEqual(store.kyc_status, VendorStore.KYCStatus.PENDING)

        # Admin approves KYC
        self.client.force_login(self.admin)
        admin_res = self.client.post(reverse('admin_vendor_kyc'), {
            'store_id': store.pk,
            'action': 'approve',
        })
        self.assertEqual(admin_res.status_code, 302)
        store.refresh_from_db()
        vendor.refresh_from_db()
        self.assertEqual(store.kyc_status, VendorStore.KYCStatus.VERIFIED)
        self.assertEqual(vendor.vendor_status, Account.VendorStatus.APPROVED)

    def test_kyc_completion_percent_and_admin_dashboard_display(self):
        bd_user = Account.objects.create_user(
            username='bd_kyc_pct',
            password='StrongPass123!',
            role=Account.Role.BD_VENDOR,
            vendor_status=Account.VendorStatus.APPROVED,
        )
        bd_store = VendorStore.objects.create(
            owner=bd_user,
            name='BD Percent Store',
            slug='bd-percent-store',
            country=VendorStore.Country.BD,
            payout_currency=VendorStore.PayoutCurrency.BDT,
            nid_number='1234567890',
            trade_license_number='TL-999',
            bd_district='Dhaka',
        )
        # 3 out of 6 BD items -> 50%
        self.assertEqual(bd_store.kyc_completion_percent, 50)
        self.assertEqual(len(bd_store.kyc_missing_items), 3)

        self.client.force_login(self.admin)
        users_res = self.client.get(reverse('admin_user_list'))
        self.assertEqual(users_res.status_code, 200)
        self.assertContains(users_res, 'BD Percent Store')
        self.assertContains(users_res, 'KYC 50%')

        kyc_res = self.client.get(reverse('admin_vendor_kyc'))
        self.assertEqual(kyc_res.status_code, 200)
        self.assertContains(kyc_res, '50%')
