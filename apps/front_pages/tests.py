from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import Account
from apps.front_pages.models import ContactMessage, CustomerServiceSettings, Slider
from apps.products.models import Category, Product


class FrontPagesNewModulesTests(TestCase):
    def setUp(self):
        self.admin = Account.objects.create_superuser(
            username='cs_admin', email='cs_admin@deshidoor.com', password='StrongPass123!'
        )
        self.vendor = Account.objects.create_user(
            username='fp_vendor', password='StrongPass123!', role=Account.Role.BD_VENDOR
        )
        self.cat = Category.objects.create(name='Electronics', slug='electronics-fp')
        self.prod = Product.objects.create(
            vendor=self.vendor,
            category=self.cat,
            title='Latest Smart Watch',
            price=2500,
            old_price=3200,
            is_featured=True,
            is_active=True,
            status='published',
        )

    def test_deshidoor_live_and_todays_deals_pages(self):
        live_res = self.client.get(reverse('deshidoor_live'))
        self.assertEqual(live_res.status_code, 200)
        self.assertContains(live_res, 'Latest Smart Watch')

        deals_res = self.client.get(reverse('todays_deals'))
        self.assertEqual(deals_res.status_code, 200)
        self.assertContains(deals_res, 'Latest Smart Watch')

    def test_homepage_uses_active_admin_sliders(self):
        active_slider = Slider.objects.create(
            title='Admin slider title',
            subtitle='Admin slider subtitle',
            image='sliders/admin-banner.jpg',
            button_text='Shop now',
            button_url='https://example.com/shop',
            is_active=True,
        )
        Slider.objects.create(
            title='Inactive slider title',
            image='sliders/inactive-banner.jpg',
            is_active=False,
        )

        response = self.client.get(reverse('landing-page'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, active_slider.image.url)
        self.assertContains(response, 'Admin slider title')
        self.assertContains(response, 'Admin slider subtitle')
        self.assertContains(response, 'https://example.com/shop')
        self.assertNotContains(response, 'Inactive slider title')
        self.assertNotContains(response, 'Jute Products')

    def test_customer_service_contact_and_admin_control(self):
        # Public contact submission
        res = self.client.post(reverse('customer_service'), {
            'name': 'Karim',
            'email': 'karim@example.com',
            'phone': '01700000000',
            'order_id': 'ORD-123',
            'subject': 'Delivery Inquiry',
            'message': 'When will my package arrive?',
        })
        self.assertEqual(res.status_code, 302)
        msg = ContactMessage.objects.get(email='karim@example.com')
        self.assertEqual(msg.status, ContactMessage.Status.NEW)

        # Admin updates Customer Service settings and message status
        self.client.force_login(self.admin)
        admin_res = self.client.post(reverse('admin_customer_service'), {
            'action': 'save_settings',
            'hero_title': 'DeshDoor Help Desk',
            'hero_subtitle': 'Updated subtitle',
            'support_email': 'help@deshidoor.com',
            'bd_phone': '+880 1800-000000',
            'usa_phone': '+1 555-999-0000',
            'bd_office_address': 'Banani, Dhaka',
            'usa_office_address': 'Queens, NY',
            'support_hours': '24/7',
            'is_contact_form_enabled': 'on',
        })
        self.assertEqual(admin_res.status_code, 302)
        cs = CustomerServiceSettings.get_solo()
        self.assertEqual(cs.hero_title, 'DeshDoor Help Desk')
        self.assertEqual(cs.support_email, 'help@deshidoor.com')

        msg_res = self.client.post(reverse('admin_customer_service'), {
            'action': 'update_message',
            'message_id': msg.pk,
            'status': 'RESOLVED',
            'admin_note': 'Replied via email',
        })
        self.assertEqual(msg_res.status_code, 302)
        msg.refresh_from_db()
        self.assertEqual(msg.status, ContactMessage.Status.RESOLVED)
