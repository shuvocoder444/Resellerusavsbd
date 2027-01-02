from unittest.mock import patch
from urllib.parse import urlsplit

from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import Account


class PasswordResetFlowTests(TestCase):
    def setUp(self):
        self.user = Account.objects.create_user(
            username='reset_customer',
            email='reset.customer@example.com',
            password='OldStrongPass123!',
            role=Account.Role.CUSTOMER,
        )

    @patch('apps.accounts.views.send_dynamic_email')
    def test_password_reset_request_and_confirm_sets_new_password_and_allows_login(self, mock_send_email):
        response = self.client.post(
            reverse('password_reset'),
            {'email': self.user.email},
        )

        self.assertRedirects(response, reverse('password_reset_done'))
        mock_send_email.assert_called_once()
        args, _kwargs = mock_send_email.call_args
        self.assertEqual(args[0], 'password_reset')
        self.assertEqual(args[1], self.user.email)
        self.assertIn('reset_link', args[2])
        reset_link = args[2]['reset_link']
        confirm_path = urlsplit(reset_link).path

        confirm_get = self.client.get(confirm_path)
        self.assertEqual(confirm_get.status_code, 200)
        self.assertContains(confirm_get, 'Set New Password')

        confirm_post = self.client.post(confirm_path, {
            'new_password1': 'NewStrongPass456!',
            'new_password2': 'NewStrongPass456!',
        })
        self.assertRedirects(confirm_post, reverse('login'))

        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('NewStrongPass456!'))

        login_response = self.client.post(reverse('login'), {
            'username': self.user.username,
            'password': 'NewStrongPass456!',
        })
        self.assertEqual(login_response.status_code, 302)
        self.assertNotEqual(login_response.url, reverse('login'))
        self.assertEqual(int(self.client.session['_auth_user_id']), self.user.pk)

    @patch('apps.accounts.views.send_dynamic_email')
    def test_unknown_email_still_redirects_to_done_without_sending(self, mock_send_email):
        response = self.client.post(
            reverse('password_reset'),
            {'email': 'nobody@example.com'},
        )

        self.assertRedirects(response, reverse('password_reset_done'))
        mock_send_email.assert_not_called()
        done_response = self.client.get(reverse('password_reset_done'))
        self.assertEqual(done_response.status_code, 200)
        self.assertContains(done_response, 'spam')

    @patch('apps.accounts.views.send_dynamic_email')
    def test_invalid_reset_token_is_rejected(self, mock_send_email):
        response = self.client.post(
            reverse('password_reset'),
            {'email': self.user.email},
        )
        self.assertEqual(response.status_code, 302)
        reset_link = mock_send_email.call_args.args[2]['reset_link']
        valid_path = urlsplit(reset_link).path.rstrip('/')
        confirm_path = valid_path.rsplit('/', 1)[0] + '/broken-token/'

        invalid_response = self.client.get(confirm_path)
        self.assertEqual(invalid_response.status_code, 200)
        self.assertContains(invalid_response, 'Reset Link Invalid or Expired')
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('OldStrongPass123!'))
