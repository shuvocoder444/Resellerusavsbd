from django.test import TestCase
from django.urls import reverse
from django.contrib.auth.hashers import check_password
from django.test import override_settings
from django.contrib.auth.hashers import make_password
from django.utils import timezone
from datetime import timedelta
from unittest.mock import patch

from apps.setting.models import EmailOTPSettings

from .models import Account, EmailVerificationOTP, VendorStore


class AccountAccessTests(TestCase):
	def setUp(self):
		self.password = 'StrongPass123!'
		self.customer = Account.objects.create_user(
			username='test_customer', password=self.password, role=Account.Role.CUSTOMER
		)
		self.vendor = Account.objects.create_user(
			username='test_vendor', password=self.password, role=Account.Role.VENDOR,
			vendor_status=Account.VendorStatus.APPROVED,
		)
		self.admin = Account.objects.create_user(
			username='test_admin',
			password=self.password,
			role=Account.Role.ADMIN,
			is_staff=True,
			is_superuser=True,
		)

	def test_customer_and_vendor_cannot_cross_access(self):
		self.client.force_login(self.customer)
		self.assertEqual(self.client.get(reverse('vendor_dashboard')).status_code, 302)
		self.assertEqual(self.client.get(reverse('admin_dashboard')).status_code, 302)

		self.client.force_login(self.vendor)
		self.assertEqual(self.client.get(reverse('customer_dashboard')).status_code, 302)
		self.assertEqual(self.client.get(reverse('admin_dashboard')).status_code, 302)

	def test_matching_roles_can_access_their_dashboards(self):
		self.client.force_login(self.customer)
		self.assertEqual(self.client.get(reverse('customer_dashboard')).status_code, 200)

		self.client.force_login(self.vendor)
		self.assertEqual(self.client.get(reverse('vendor_dashboard')).status_code, 200)

		self.client.force_login(self.admin)
		self.assertEqual(self.client.get(reverse('admin_dashboard')).status_code, 200)

	def test_non_staff_admin_role_is_not_redirected_to_admin_dashboard(self):
		user = Account.objects.create_user(
			username='test_unstaffed_admin', password=self.password, role=Account.Role.ADMIN
		)
		Account.objects.filter(pk=user.pk).update(is_staff=False)
		user.refresh_from_db()
		self.client.force_login(user)
		response = self.client.get(reverse('dashboard_redirect'))
		self.assertEqual(response.status_code, 403)

	def test_pending_vendor_cannot_access_dashboard(self):
		pending = Account.objects.create_user(
			username='pending_vendor', password=self.password, role=Account.Role.VENDOR
		)
		self.client.force_login(pending)
		self.assertEqual(self.client.get(reverse('vendor_dashboard')).status_code, 302)

	def test_pending_vendor_is_sent_to_status_page_after_login(self):
		pending = Account.objects.create_user(
			username='pending_status_vendor', password=self.password, role=Account.Role.VENDOR
		)
		self.client.force_login(pending)
		response = self.client.get(reverse('dashboard_redirect'))
		self.assertRedirects(response, reverse('vendor_pending'))


class RegistrationTests(TestCase):
	def test_common_registration_creates_selected_role(self):
		response = self.client.post(
			reverse('register'),
			{
				'account_type': Account.Role.VENDOR,
				'username': 'new_vendor',
				'email': 'new_vendor@example.com',
				'phone_number': '01700000000',
				'shop_name': 'New vendor',
				'password1': 'StrongPass123!',
				'password2': 'StrongPass123!',
			},
		)
		self.assertRedirects(response, reverse('login'))
		self.assertEqual(Account.objects.get(username='new_vendor').role, Account.Role.VENDOR)
		vendor = Account.objects.get(username='new_vendor')
		self.assertEqual(vendor.vendor_status, Account.VendorStatus.PENDING)
		self.assertEqual(vendor.store.name, 'New vendor')

	def test_legacy_registration_routes_use_existing_registration_template(self):
		self.assertEqual(self.client.get(reverse('register_customer')).status_code, 200)
		self.assertEqual(self.client.get(reverse('register_vendor')).status_code, 200)

	def test_admin_can_approve_vendor(self):
		vendor = Account.objects.create_user(
			username='approval_vendor', password='StrongPass123!', role=Account.Role.VENDOR
		)
		VendorStore.objects.create(owner=vendor, name='Approval Store', slug='approval-store')
		self.client.force_login(Account.objects.create_superuser(
			username='approval_admin', password='StrongPass123!'
		))
		response = self.client.post(
			reverse('vendor_approval', args=[vendor.pk, 'approve'])
		)
		self.assertRedirects(response, reverse('admin_dashboard'))
		vendor.refresh_from_db()
		self.assertEqual(vendor.vendor_status, Account.VendorStatus.APPROVED)

	def test_vendor_registration_flow_without_bank_details(self):
		session = self.client.session
		session['otp_verified'] = True
		session['otp_verified_phone'] = '01711223344'
		session.save()

		response = self.client.post(
			reverse('register_vendor'),
			{
				'username': 'fresh_vendor',
				'email': 'fresh@example.com',
				'phone_number': '01711223344',
				'shop_name': 'Fresh Organic Shop',
				'password1': 'StrongPass123!',
				'password2': 'StrongPass123!',
			}
		)
		self.assertRedirects(response, reverse('login'))
		vendor = Account.objects.get(username='fresh_vendor')
		self.assertEqual(vendor.role, Account.Role.VENDOR)
		self.assertEqual(vendor.store.name, 'Fresh Organic Shop')
		self.assertEqual(vendor.store.bank_name, '')
		self.assertEqual(vendor.store.bank_account_number, '')

	def test_vendor_can_update_bank_and_profile_after_registration(self):
		vendor = Account.objects.create_user(
			username='active_vendor',
			password='StrongPass123!',
			role=Account.Role.VENDOR,
			vendor_status=Account.VendorStatus.APPROVED
		)
		store = VendorStore.objects.create(owner=vendor, name='Old Store', slug='old-store')
		self.client.force_login(vendor)

		response = self.client.post(
			reverse('vendor_profile'),
			{
				'shop_name': 'Updated Store Name',
				'first_name': 'Rahim',
				'last_name': 'Uddin',
				'email': 'rahim@vendor.com',
				'account_holder_name': 'MD. RAHIM UDDIN',
				'bank_name': 'Dutch-Bangla Bank',
				'bank_account_number': '1234567890',
				'bank_branch_name': 'Gulshan',
				'bank_routing_number': '098765432',
				'mobile_banking_provider': 'bKash',
				'mobile_banking_number': '01711223344',
			}
		)
		self.assertRedirects(response, reverse('vendor_profile'))
		store.refresh_from_db()
		vendor.refresh_from_db()
		self.assertEqual(store.name, 'Updated Store Name')
		self.assertEqual(store.bank_name, 'Dutch-Bangla Bank')
		self.assertEqual(store.account_holder_name, 'MD. RAHIM UDDIN')
		self.assertEqual(store.bank_account_number, '1234567890')
		self.assertEqual(store.mobile_banking_provider, 'bKash')
		self.assertEqual(store.mobile_banking_number, '01711223344')
		self.assertEqual(vendor.email, 'rahim@vendor.com')


class AdminUserManagementTests(TestCase):
	def setUp(self):
		self.password = 'StrongPass123!'
		self.admin = Account.objects.create_superuser(
			username='superadmin', password=self.password, email='super@test.com'
		)
		self.customer = Account.objects.create_user(
			username='cust_1', password=self.password, role=Account.Role.CUSTOMER
		)
		self.client.force_login(self.admin)

	def test_admin_user_list_view(self):
		response = self.client.get(reverse('admin_user_list'))
		self.assertEqual(response.status_code, 200)
		self.assertContains(response, 'All Users Directory')
		self.assertContains(response, 'cust_1')
		self.assertNotContains(response, '@superadmin')

	def test_create_view_form_hides_super_admin_and_staff_switch(self):
		response = self.client.get(reverse('admin_user_create'))
		self.assertEqual(response.status_code, 200)
		form = response.context['form']
		# Verify is_staff is NOT in form fields
		self.assertNotIn('is_staff', form.fields)
		# Verify SUPER_ADMIN is NOT in role choices
		role_choice_keys = [c[0] for c in form.fields['role'].choices]
		self.assertNotIn(Account.Role.SUPER_ADMIN, role_choice_keys)
		self.assertIn(Account.Role.CUSTOMER, role_choice_keys)
		self.assertIn(Account.Role.SELLER, role_choice_keys)
		self.assertIn(Account.Role.ADMIN, role_choice_keys)

	def test_admin_create_user(self):
		response = self.client.post(reverse('admin_user_create'), {
			'username': 'new_created_user',
			'email': 'new_created@test.com',
			'role': Account.Role.CUSTOMER,
			'password': 'StrongPass123!',
			'is_active': True,
		}, follow=True)
		self.assertRedirects(response, reverse('admin_user_list'))
		user = Account.objects.get(username='new_created_user')
		self.assertEqual(user.role, Account.Role.CUSTOMER)
		self.assertFalse(user.is_staff)
		self.assertFalse(user.is_superuser)

	def test_admin_create_staff_admin_user(self):
		response = self.client.post(reverse('admin_user_create'), {
			'username': 'new_staff_admin',
			'email': 'staffadmin@test.com',
			'role': Account.Role.ADMIN,
			'password': 'StrongPass123!',
			'is_active': True,
		}, follow=True)
		self.assertRedirects(response, reverse('admin_user_list'))
		user = Account.objects.get(username='new_staff_admin')
		self.assertEqual(user.role, Account.Role.ADMIN)
		self.assertTrue(user.is_staff)
		self.assertFalse(user.is_superuser)

	def test_post_super_admin_role_rejected_in_web_dashboard(self):
		response = self.client.post(reverse('admin_user_create'), {
			'username': 'hacked_superadmin',
			'email': 'hacked@test.com',
			'role': Account.Role.SUPER_ADMIN,
			'password': 'StrongPass123!',
			'is_active': True,
		})
		self.assertEqual(response.status_code, 200)
		self.assertFalse(Account.objects.filter(username='hacked_superadmin').exists())

	def test_admin_edit_user(self):
		response = self.client.post(reverse('admin_user_edit', args=[self.customer.pk]), {
			'username': 'cust_1_updated',
			'email': 'updated@test.com',
			'role': Account.Role.CUSTOMER,
			'is_active': True,
		}, follow=True)
		self.assertRedirects(response, reverse('admin_user_list'))
		self.customer.refresh_from_db()
		self.assertEqual(self.customer.username, 'cust_1_updated')

	def test_cannot_edit_super_admin_from_web_dashboard(self):
		# Attempting to edit superadmin via custom web dashboard is blocked and redirected
		response = self.client.get(reverse('admin_user_edit', args=[self.admin.pk]))
		self.assertRedirects(response, reverse('admin_user_list'))

	def test_cannot_delete_super_admin_from_web_dashboard(self):
		other_super = Account.objects.create_superuser(
			username='other_super', password=self.password, email='othersuper@test.com'
		)
		response = self.client.post(reverse('admin_user_delete', args=[other_super.pk]), follow=True)
		self.assertRedirects(response, reverse('admin_user_list'))
		self.assertTrue(Account.objects.filter(pk=other_super.pk).exists())

	def test_admin_cannot_delete_self(self):
		response = self.client.post(reverse('admin_user_delete', args=[self.admin.pk]), follow=True)
		self.assertRedirects(response, reverse('admin_user_list'))
		self.assertTrue(Account.objects.filter(pk=self.admin.pk).exists())

	def test_admin_can_delete_other_user(self):
		target = Account.objects.create_user(
			username='to_be_deleted', password=self.password, role=Account.Role.CUSTOMER
		)
		response = self.client.post(reverse('admin_user_delete', args=[target.pk]), follow=True)
		self.assertRedirects(response, reverse('admin_user_list'))
		self.assertFalse(Account.objects.filter(pk=target.pk).exists())


@override_settings(SECRET_KEY='email-otp-tests-secret')
class AdminUserDetailPageTests(TestCase):
	def setUp(self):
		self.password = 'StrongPass123!'
		self.admin = Account.objects.create_superuser(
			username='detail_admin', password=self.password, email='detailadmin@test.com'
		)
		self.admin_role = Account.objects.create_user(
			username='detail_admin_role', password=self.password, role=Account.Role.ADMIN
		)
		self.bd_vendor = Account.objects.create_user(
			username='detail_bd_vendor', password=self.password, role=Account.Role.BD_VENDOR,
			vendor_status=Account.VendorStatus.APPROVED,
		)
		VendorStore.objects.create(
			owner=self.bd_vendor, name='BD Detail Store', slug='bd-detail-store', country='BD'
		)
		self.usa_vendor = Account.objects.create_user(
			username='detail_usa_vendor', password=self.password, role=Account.Role.USA_VENDOR,
			vendor_status=Account.VendorStatus.APPROVED,
		)
		VendorStore.objects.create(
			owner=self.usa_vendor, name='USA Detail Store', slug='usa-detail-store', country='US'
		)
		self.customer = Account.objects.create_user(
			username='detail_customer', password=self.password, role=Account.Role.CUSTOMER
		)
		self.client.force_login(self.admin)

	def test_list_details_button_links_to_detail_page(self):
		response = self.client.get(reverse('admin_user_list'))
		self.assertEqual(response.status_code, 200)
		self.assertContains(response, reverse('admin_user_detail', args=[self.customer.pk]))
		self.assertNotContains(response, 'id="userDetailsModal"')

	def test_bd_vendor_detail_page_renders(self):
		response = self.client.get(reverse('admin_user_detail', args=[self.bd_vendor.pk]))
		self.assertEqual(response.status_code, 200)
		self.assertContains(response, 'BD Detail Store')
		self.assertContains(response, 'KYC Verification')
		self.assertContains(response, 'Payout / Gateway Settings')

	def test_usa_vendor_detail_page_renders(self):
		response = self.client.get(reverse('admin_user_detail', args=[self.usa_vendor.pk]))
		self.assertEqual(response.status_code, 200)
		self.assertContains(response, 'USA Detail Store')
		self.assertContains(response, 'KYC Verification')

	def test_customer_detail_page_renders(self):
		response = self.client.get(reverse('admin_user_detail', args=[self.customer.pk]))
		self.assertEqual(response.status_code, 200)
		self.assertContains(response, 'Saved Addresses')
		self.assertContains(response, 'Recent Reviews')

	def test_super_admin_detail_returns_404(self):
		response = self.client.get(reverse('admin_user_detail', args=[self.admin.pk]))
		self.assertEqual(response.status_code, 404)


class EmailRegistrationTests(TestCase):
	@patch('apps.accounts.email_verification.send_configured_email')
	def test_registration_requires_email_otp_before_account_is_active(self, send_email):
		email_settings = EmailOTPSettings.get_solo()
		email_settings.email_otp_enabled = True
		email_settings.set_smtp_password('test-smtp-password')
		email_settings.save()

		with patch('apps.accounts.email_verification.secrets.randbelow', return_value=123456):
			response = self.client.post(reverse('register'), {
				'account_type': Account.Role.CUSTOMER,
				'username': 'email_pending_user',
				'email': 'pending@example.com',
				'phone_number': '01700000000',
				'password1': 'StrongPass123!',
				'password2': 'StrongPass123!',
			})

		self.assertRedirects(response, reverse('verify_email'))
		user = Account.objects.get(username='email_pending_user')
		self.assertFalse(user.is_active)
		verification = EmailVerificationOTP.objects.get(user=user)
		self.assertTrue(check_password('123456', verification.otp_hash))
		send_email.assert_called_once()

		self.assertEqual(self.client.get(reverse('verify_email')).status_code, 200)
		response = self.client.post(reverse('verify_email'), {
			'email': user.email,
			'otp': '123456',
			'action': 'verify',
		})
		self.assertRedirects(response, reverse('login'))
		user.refresh_from_db()
		self.assertTrue(user.is_active)
		self.assertFalse(EmailVerificationOTP.objects.filter(user=user).exists())

	def test_registration_rejects_missing_email_when_email_otp_is_enabled(self):
		email_settings = EmailOTPSettings.get_solo()
		email_settings.email_otp_enabled = True
		email_settings.set_smtp_password('test-smtp-password')
		email_settings.save()

		response = self.client.post(reverse('register'), {
			'account_type': Account.Role.CUSTOMER,
			'username': 'email_missing_user',
			'phone_number': '01700000000',
			'password1': 'StrongPass123!',
			'password2': 'StrongPass123!',
		})

		self.assertEqual(response.status_code, 200)
		self.assertFalse(Account.objects.filter(username='email_missing_user').exists())

	def test_customer_and_seller_signup_require_email_when_email_otp_is_enabled(self):
		email_settings = EmailOTPSettings.get_solo()
		email_settings.email_otp_enabled = True
		email_settings.set_smtp_password('test-smtp-password')
		email_settings.save()

		for route_name in ('register_customer', 'register_vendor'):
			response = self.client.get(reverse(route_name))
			self.assertTrue(response.context['form'].fields['email'].required)

	def test_expired_email_otp_does_not_activate_account(self):
		user = Account.objects.create_user(
			username='expired_otp_user',
			email='expired@example.com',
			password='StrongPass123!',
			is_active=False,
		)
		EmailVerificationOTP.objects.create(
			user=user,
			otp_hash=make_password('123456'),
			expires_at=timezone.now() - timedelta(seconds=1),
		)

		response = self.client.post(reverse('verify_email'), {
			'email': user.email,
			'otp': '123456',
			'action': 'verify',
		})

		self.assertEqual(response.status_code, 200)
		user.refresh_from_db()
		self.assertFalse(user.is_active)
