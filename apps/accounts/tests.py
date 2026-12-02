from django.test import TestCase
from django.urls import reverse

from .models import Account, VendorStore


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
