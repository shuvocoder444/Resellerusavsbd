import logging
import smtplib

from django.core.exceptions import ImproperlyConfigured

from apps.setting.emailing import send_configured_email, send_dynamic_email
from apps.setting.models import AttendenceSetting, EmailOTPSettings
from apps.setting.utils import send_sms

logger = logging.getLogger(__name__)


def notify_user_email_and_sms(user, subject, email_body, sms_message, template_key=None, context_dict=None):
    """Send automated Email & SMS notifications safely without breaking caller workflows."""
    email_sent = False
    sms_sent = False

    if user and getattr(user, 'email', None):
        email_settings = EmailOTPSettings.get_solo()
        if email_settings.smtp_host and email_settings.smtp_username and email_settings.smtp_password_encrypted:
            try:
                if template_key:
                    send_dynamic_email(template_key, user.email, context_dict or {}, fallback_subject=subject, fallback_body=email_body)
                else:
                    send_configured_email(email_settings, subject, email_body, user.email)
                email_sent = True
            except (OSError, smtplib.SMTPException, ImproperlyConfigured, ValueError) as exc:
                logger.warning("Automated email failed for user %s: %s", getattr(user, 'pk', None), exc)

    if user and getattr(user, 'phone_number', None):
        sms_settings = AttendenceSetting.objects.first()
        if sms_settings and sms_settings.send_id_token:
            try:
                ok, _ = send_sms(user.phone_number, sms_message)
                sms_sent = bool(ok)
            except Exception as exc:
                logger.warning("Automated SMS failed for user %s: %s", getattr(user, 'pk', None), exc)

    return {'email_sent': email_sent, 'sms_sent': sms_sent}
