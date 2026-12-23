from django import forms
from django.conf import settings

from .models import AttendenceSetting, EmailOTPSettings, SiteSetting, StripeSettings


class AttendanceSettingForm(forms.ModelForm):
    class Meta:
        model = AttendenceSetting
        fields = [
            'website_name',
            'send_id_token',
            'reg_sms',
            'login_sms',
            'order_sms',
        ]
        widgets = {
            'website_name': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g. DeshDoor or your Sender ID'
            }),
            'send_id_token': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Enter SMS Gateway API Token...'
            }),
            'reg_sms': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Shortcodes: [name], [phone]'
            }),
            'login_sms': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Shortcodes: [name], [otp]'
            }),
            'order_sms': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Shortcodes: [name], [phone], [order_id]'
            }),
        }
        labels = {
            'website_name': 'Sender ID / Website Name',
            'send_id_token': 'SMS API Token',
            'reg_sms': 'Registration SMS Template',
            'login_sms': 'OTP / Login SMS Template',
            'order_sms': 'Order Confirmation SMS Template',
        }
        help_texts = {
            'website_name': 'Enter the exact approved Sender ID / Originator from your SMS gateway.',
            'reg_sms': 'Use [name] and [phone] placeholders for dynamic values.',
            'login_sms': 'Include the [otp] placeholder for the OTP code.',
            'order_sms': 'Use [order_id] and [name] placeholders for order details.',
        }



from django import forms

from apps.setting.models import SiteSetting


class SiteSettingForm(forms.ModelForm):
    class Meta:
        model = SiteSetting
        fields = '__all__'

        widgets = {
            # --- Institution Information ---
            'institution_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Organization / Site Name'}),
            'email': forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'Email Address'}),
            'post_office': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Post Office'}),
            'location_address': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Full Address'}),
            'upozila': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Upazila / Area'}),
            'district': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'District'}),
            'eiin': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'EIIN / Registration Number'}),
            'school_code': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Code (Optional)'}),
            'established_at': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Established Year'}),
            'phone_number': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Phone Number'}),
            'map_link': forms.URLInput(attrs={'class': 'form-control', 'placeholder': 'Google Maps Link'}),

            # --- New Fields ---
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'Description'}),
            'copyright_text': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Copyright Text'}),

            # --- Weekend Checkboxes ---
            'friday': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'saturday': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'sunday': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'monday': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'tuesday': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'wednesday': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'thursday': forms.CheckboxInput(attrs={'class': 'form-check-input'}),

            # --- Media Elements ---
# --- Media Elements ---
            'banner': forms.ClearableFileInput(attrs={'class': 'form-control'}),
            'left_banner': forms.ClearableFileInput(attrs={'class': 'form-control'}),
            'left_banner_url': forms.URLInput(attrs={'class': 'form-control', 'placeholder': 'https://example.com/left-offer'}),
            'right_banner': forms.ClearableFileInput(attrs={'class': 'form-control'}),
            'right_banner_url': forms.URLInput(attrs={'class': 'form-control', 'placeholder': 'https://example.com/right-offer'}),
            'logo': forms.ClearableFileInput(attrs={'class': 'form-control'}),
            'favicon': forms.ClearableFileInput(attrs={'class': 'form-control'}),

            # --- Payment & App Images ---
            'payment_image': forms.ClearableFileInput(attrs={'class': 'form-control'}),
            'android_app_image': forms.ClearableFileInput(attrs={'class': 'form-control'}),
            'apple_app_image': forms.ClearableFileInput(attrs={'class': 'form-control'}),

            # --- Social Media ---
            'facebook_url': forms.URLInput(attrs={'class': 'form-control', 'placeholder': 'https://facebook.com/'}),
            'twitter_url': forms.URLInput(attrs={'class': 'form-control', 'placeholder': 'https://twitter.com/'}),
            'linkedin_url': forms.URLInput(attrs={'class': 'form-control', 'placeholder': 'https://linkedin.com/'}),
            'instagram_url': forms.URLInput(attrs={'class': 'form-control', 'placeholder': 'https://instagram.com/'}),
            'youtube_url': forms.URLInput(attrs={'class': 'form-control', 'placeholder': 'https://youtube.com/'}),

            # --- Custom Button ---
            'button_text': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Button Text'}),
            'button_url': forms.URLInput(attrs={'class': 'form-control', 'placeholder': 'https://example.com'}),

            # --- PDF Banners ---
            'student_admission_pdf_banner': forms.ClearableFileInput(attrs={'class': 'form-control'}),
            'invoice_pdf_banner': forms.ClearableFileInput(attrs={'class': 'form-control'}),
        }


class EmailOTPSettingsForm(forms.ModelForm):
    smtp_password = forms.CharField(
        required=False,
        strip=False,
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'autocomplete': 'new-password'}),
        help_text="Leave blank to keep the existing saved password.",
    )
    test_recipient = forms.EmailField(
        required=False,
        widget=forms.EmailInput(attrs={'class': 'form-control'}),
        label="Test email recipient",
    )

    class Meta:
        model = EmailOTPSettings
        fields = [
            'email_otp_enabled',
            'smtp_host',
            'smtp_port',
            'smtp_username',
            'from_email',
            'use_ssl',
            'use_tls',
            'otp_expiry_minutes',
            'resend_cooldown_seconds',
            'max_otp_attempts',
            'email_otp_subject',
            'email_otp_template',
        ]
        widgets = {
            'email_otp_enabled': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'smtp_host': forms.TextInput(attrs={'class': 'form-control'}),
            'smtp_port': forms.NumberInput(attrs={'class': 'form-control', 'min': 1, 'max': 65535}),
            'smtp_username': forms.EmailInput(attrs={'class': 'form-control', 'autocomplete': 'username'}),
            'from_email': forms.EmailInput(attrs={'class': 'form-control'}),
            'use_ssl': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'use_tls': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'otp_expiry_minutes': forms.NumberInput(attrs={'class': 'form-control', 'min': 1, 'max': 60}),
            'resend_cooldown_seconds': forms.NumberInput(attrs={'class': 'form-control', 'min': 30, 'max': 3600}),
            'max_otp_attempts': forms.NumberInput(attrs={'class': 'form-control', 'min': 1, 'max': 10}),
            'email_otp_subject': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'DeshDoor email verification code'}),
            'email_otp_template': forms.Textarea(attrs={'class': 'form-control', 'rows': 4, 'placeholder': 'Your DeshDoor verification OTP: [otp]'}),
        }

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get('use_ssl') and cleaned_data.get('use_tls'):
            raise forms.ValidationError("SSL and TLS cannot be enabled at the same time.")

        for field_name, lower, upper in (
            ('smtp_port', 1, 65535),
            ('otp_expiry_minutes', 1, 60),
            ('resend_cooldown_seconds', 30, 3600),
            ('max_otp_attempts', 1, 10),
        ):
            value = cleaned_data.get(field_name)
            if value is not None and not lower <= value <= upper:
                self.add_error(field_name, f"Value must be between {lower} and {upper}.")

        password = cleaned_data.get('smtp_password')
        if password and not settings.SECRET_KEY:
            self.add_error(
                'smtp_password',
                "Server SECRET_KEY is not configured for encrypting SMTP passwords. Please set SECRET_KEY in the hosting environment.",
            )

        if cleaned_data.get('email_otp_enabled'):
            required_fields = ('smtp_host', 'smtp_username', 'from_email')
            for field_name in required_fields:
                if not cleaned_data.get(field_name):
                    self.add_error(field_name, "This field is required when Email OTP is enabled.")
            if not cleaned_data.get('use_ssl') and not cleaned_data.get('use_tls'):
                self.add_error('use_ssl', "Enable either SSL or TLS when Email OTP is enabled.")

            if not password and not self.instance.smtp_password_encrypted:
                self.add_error('smtp_password', "Please enter the SMTP password to enable Email OTP.")

        return cleaned_data

    def save(self, commit=True):
        instance = super().save(commit=False)
        instance.set_smtp_password(self.cleaned_data.get('smtp_password', ''))
        if commit:
            instance.save()
        return instance


class StripeSettingsForm(forms.ModelForm):
    secret_key = forms.CharField(
        required=False,
        strip=True,
        widget=forms.PasswordInput(
            attrs={
                'class': 'form-control',
                'autocomplete': 'new-password',
                'placeholder': 'sk_test_... (test) or sk_live_... (live)',
            }
        ),
        label="Secret key",
        help_text="Leave blank to keep the saved secret key.",
    )
    webhook_secret = forms.CharField(
        required=False,
        strip=True,
        widget=forms.PasswordInput(
            attrs={
                'class': 'form-control',
                'autocomplete': 'new-password',
                'placeholder': 'whsec_...',
            }
        ),
        label="Webhook signing secret",
        help_text="From Stripe Dashboard → Developers → Webhooks. Leave blank to keep the saved secret.",
    )

    class Meta:
        model = StripeSettings
        fields = ['is_enabled', 'mode', 'publishable_key', 'currency']
        widgets = {
            'is_enabled': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'mode': forms.Select(attrs={'class': 'form-select'}),
            'publishable_key': forms.TextInput(
                attrs={'class': 'form-control', 'placeholder': 'pk_test_... or pk_live_...'}
            ),
            'currency': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'usd'}),
        }

    def save(self, commit=True):
        obj = super().save(commit=False)
        secret_key = (self.cleaned_data.get('secret_key') or '').strip()
        webhook_secret = (self.cleaned_data.get('webhook_secret') or '').strip()
        if secret_key:
            obj.set_secret_key(secret_key)
        if webhook_secret:
            obj.set_webhook_secret(webhook_secret)
        if commit:
            obj.save()
        return obj
