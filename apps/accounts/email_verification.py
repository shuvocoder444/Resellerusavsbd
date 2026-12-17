import secrets
from datetime import timedelta

from django.contrib.auth.hashers import check_password, make_password
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.setting.emailing import send_configured_email
from apps.setting.models import EmailOTPSettings

from .models import EmailVerificationOTP


def send_registration_email_otp(user, enforce_cooldown=False, force=False):
    email_settings = EmailOTPSettings.get_solo()
    if not email_settings.email_otp_enabled and not force:
        raise ValidationError("Email OTP registration is currently disabled.")

    verification, _ = EmailVerificationOTP.objects.get_or_create(user=user)
    now = timezone.now()
    if (
        enforce_cooldown
        and verification.last_sent_at
        and now - verification.last_sent_at < timedelta(seconds=email_settings.resend_cooldown_seconds)
    ):
        wait_seconds = int(
            (timedelta(seconds=email_settings.resend_cooldown_seconds) - (now - verification.last_sent_at)).total_seconds()
        ) + 1
        raise ValidationError(f"অনুগ্রহ করে {wait_seconds} সেকেন্ড পরে আবার চেষ্টা করুন।")

    otp = f"{secrets.randbelow(1_000_000):06d}"
    expiry = email_settings.otp_expiry_minutes
    subject = (email_settings.email_otp_subject or "").strip() or "DeshDoor email verification code"
    raw_template = (email_settings.email_otp_template or "").strip()
    if not raw_template:
        raw_template = (
            "আপনার DeshDoor verification OTP: [otp]\n\n"
            "এই কোডটি [expiry] মিনিটের মধ্যে ব্যবহার করুন। "
            "আপনি account তৈরি না করলে এই email উপেক্ষা করুন।"
        )
    body = (
        raw_template
        .replace("[otp]", otp)
        .replace("{otp}", otp)
        .replace("[expiry]", str(expiry))
        .replace("{expiry}", str(expiry))
    )
    if otp not in body:
        body = f"{body}\n\nOTP: {otp}"

    send_configured_email(
        email_settings,
        subject,
        body,
        user.email,
    )

    verification.otp_hash = make_password(otp)
    verification.expires_at = now + timedelta(minutes=expiry)
    verification.last_sent_at = now
    verification.attempts = 0
    verification.save(update_fields=['otp_hash', 'expires_at', 'last_sent_at', 'attempts'])


def verify_registration_email_otp(user, otp):
    email_settings = EmailOTPSettings.get_solo()
    try:
        verification = user.email_verification_otp
    except EmailVerificationOTP.DoesNotExist:
        raise ValidationError("OTP পাওয়া যায়নি। নতুন OTP পাঠান।")

    now = timezone.now()
    if not verification.otp_hash or not verification.expires_at or verification.expires_at <= now:
        raise ValidationError("OTP-এর মেয়াদ শেষ। নতুন OTP পাঠান।")
    if verification.attempts >= email_settings.max_otp_attempts:
        raise ValidationError("অনেকবার ভুল OTP দেওয়া হয়েছে। নতুন OTP পাঠান।")

    verification.attempts += 1
    verification.save(update_fields=['attempts'])
    if not check_password(otp, verification.otp_hash):
        raise ValidationError("OTP সঠিক নয়।")

    user.is_active = True
    user.save(update_fields=['is_active'])
    verification.delete()
