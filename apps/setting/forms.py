from django import forms
from django.conf import settings

from .models import AttendenceSetting, EmailOTPSettings, SiteSetting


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
                'placeholder': 'যেমন: JBD IT বা আপনার শপের নাম'
            }),
            'send_id_token': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'SMS Gateway API Token লিখুন...'
            }),
            'reg_sms': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'শর্টকোড: [name], [phone]'
            }),
            'login_sms': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'শর্টকোড: [name], [otp]'
            }),
            'order_sms': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'শর্টকোড: [name], [phone], [order_id]'
            }),
        }
        labels = {
            'website_name': 'Sender ID / Website Name',
            'send_id_token': 'SMS API Token',
            'reg_sms': 'রেজিস্ট্রেশন SMS টেমপ্লেট (বাংলা)',
            'login_sms': 'OTP / লগইন SMS টেমপ্লেট (বাংলা)',
            'order_sms': 'অর্ডার কনফার্মেশন SMS টেমপ্লেট (বাংলা)',
        }
        help_texts = {
            'website_name': 'এখানে SMS gateway থেকে অনুমোদিত Sender ID/Originator হুবহু লিখুন। Website-এর সাধারণ নাম দিলে SMS পাঠানো নাও যেতে পারে।',
            'reg_sms': 'ডায়নামিক মান বসাতে [name] এবং [phone] ট্যাগ ব্যবহার করুন।',
            'login_sms': 'ওটিপির জন্য অবশ্যই [otp] ট্যাগ যুক্ত রাখবেন।',
            'order_sms': 'অর্ডার আইডির জন্য [order_id] এবং গ্রাহকের জন্য [name] ট্যাগ ব্যবহার করুন।',
        }



from django import forms

from apps.setting.models import SiteSetting


class SiteSettingForm(forms.ModelForm):
    class Meta:
        model = SiteSetting
        fields = '__all__'

        widgets = {
            # --- Institution Information ---
            'institution_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'প্রতিষ্ঠানের নাম'}),
            'email': forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'ইমেইল ঠিকানা'}),
            'post_office': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'পোস্ট অফিস'}),
            'location_address': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'সম্পূর্ণ লোকেশন লিখুন'}),
            'upozila': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'উপজেলা'}),
            'district': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'জেলা'}),
            'eiin': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'EIIN নম্বর'}),
            'school_code': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'স্কুল কোড (ঐচ্ছিক)'}),
            'established_at': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'স্থাপিত সাল'}),
            'phone_number': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'ফোন নম্বর'}),
            'map_link': forms.URLInput(attrs={'class': 'form-control', 'placeholder': 'গুগল ম্যাপ লিংক'}),

            # --- New Fields ---
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'প্রতিষ্ঠানের বর্ণনা'}),
            'copyright_text': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'কপিরাইট টেক্সট'}),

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
        help_text="ফাঁকা রাখলে আগের সংরক্ষিত password অপরিবর্তিত থাকবে।",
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
            'email_otp_subject': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'DeshiDoor email verification code'}),
            'email_otp_template': forms.Textarea(attrs={'class': 'form-control', 'rows': 4, 'placeholder': 'আপনার DeshiDoor verification OTP: [otp]'}),
        }

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get('use_ssl') and cleaned_data.get('use_tls'):
            raise forms.ValidationError("SSL এবং TLS একই সাথে চালু করা যাবে না।")

        for field_name, lower, upper in (
            ('smtp_port', 1, 65535),
            ('otp_expiry_minutes', 1, 60),
            ('resend_cooldown_seconds', 30, 3600),
            ('max_otp_attempts', 1, 10),
        ):
            value = cleaned_data.get(field_name)
            if value is not None and not lower <= value <= upper:
                self.add_error(field_name, f"মানটি {lower} থেকে {upper}-এর মধ্যে হতে হবে।")

        password = cleaned_data.get('smtp_password')
        if password and not settings.SECRET_KEY:
            self.add_error(
                'smtp_password',
                "SMTP password নিরাপদে সংরক্ষণের জন্য server-এর SECRET_KEY সেট করা নেই। Hosting environment-এ SECRET_KEY দিন।",
            )

        if cleaned_data.get('email_otp_enabled'):
            required_fields = ('smtp_host', 'smtp_username', 'from_email')
            for field_name in required_fields:
                if not cleaned_data.get(field_name):
                    self.add_error(field_name, "Email OTP চালু করতে এই তথ্যটি প্রয়োজন।")
            if not cleaned_data.get('use_ssl') and not cleaned_data.get('use_tls'):
                self.add_error('use_ssl', "Email OTP চালু করতে SSL অথবা TLS ব্যবহার করুন।")

            if not password and not self.instance.smtp_password_encrypted:
                self.add_error('smtp_password', "Email OTP চালু করতে SMTP password দিন।")

        return cleaned_data

    def save(self, commit=True):
        instance = super().save(commit=False)
        instance.set_smtp_password(self.cleaned_data.get('smtp_password', ''))
        if commit:
            instance.save()
        return instance
