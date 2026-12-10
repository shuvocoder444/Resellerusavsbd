from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse

from apps.accounts.models import Account

from .models import EmailOTPSettings


@override_settings(SECRET_KEY='email-settings-tests-secret')
class EmailOTPSettingsTests(TestCase):
    def setUp(self):
        self.admin = Account.objects.create_superuser(
            username='email_settings_admin',
            email='admin@example.com',
            password='StrongPass123!',
        )
        self.client.force_login(self.admin)

    def settings_data(self, **overrides):
        data = {
            'email_otp_enabled': 'on',
            'smtp_host': 'mail.example.com',
            'smtp_port': '465',
            'smtp_username': 'no-reply@example.com',
            'from_email': 'no-reply@example.com',
            'smtp_password': 'smtp-password',
            'use_ssl': 'on',
            'otp_expiry_minutes': '5',
            'resend_cooldown_seconds': '60',
            'max_otp_attempts': '5',
            'action': 'save',
        }
        data.update(overrides)
        return data

    def test_admin_can_open_email_settings(self):
        response = self.client.get(reverse('email_otp_settings'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-password-toggle="id_smtp_password"')
        self.assertContains(response, 'aria-pressed="false"')
        self.assertContains(response, 'action="/settings/email-otp/"')

    def test_old_mail_api_url_redirect_alias_can_save_settings(self):
        response = self.client.post(
            reverse('email_otp_settings_mail_api'),
            self.settings_data(),
        )

        self.assertRedirects(response, reverse('email_otp_settings'))
        email_settings = EmailOTPSettings.get_solo()
        self.assertTrue(email_settings.email_otp_enabled)

    def test_admin_can_save_smtp_settings_without_plaintext_password_storage(self):
        response = self.client.post(
            reverse('email_otp_settings'),
            self.settings_data(),
        )

        self.assertRedirects(response, reverse('email_otp_settings'))
        email_settings = EmailOTPSettings.get_solo()
        self.assertTrue(email_settings.email_otp_enabled)
        self.assertNotIn('smtp-password', email_settings.smtp_password_encrypted)
        self.assertEqual(email_settings.get_smtp_password(), 'smtp-password')

    @patch('apps.setting.views.send_configured_email')
    def test_admin_can_test_smtp_settings(self, send_email):
        response = self.client.post(
            reverse('email_otp_settings'),
            self.settings_data(action='test', test_recipient='test@example.com'),
        )

        self.assertRedirects(response, reverse('email_otp_settings'))
        send_email.assert_called_once()

    def test_non_admin_cannot_open_email_settings(self):
        customer = Account.objects.create_user(
            username='email_settings_customer',
            password='StrongPass123!',
            role=Account.Role.CUSTOMER,
        )
        self.client.force_login(customer)

        response = self.client.get(reverse('email_otp_settings'))
        self.assertEqual(response.status_code, 403)
