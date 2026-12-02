from django import forms

from .models import AttendenceSetting, SiteSetting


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
