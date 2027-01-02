from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError

from apps.setting.utils import clean_bangladeshi_phone

from .models import Account, CustomerAddress, PhoneOTP
from .rbac import is_vendor_role


class RegisterForm(UserCreationForm):
    account_type = forms.ChoiceField(
        choices=[
            (Account.Role.CUSTOMER, 'Customer'),
            (Account.Role.SELLER, 'Seller'),
        ],
        initial=Account.Role.CUSTOMER,
        label='Account type',
    )
    shop_name = forms.CharField(
        max_length=150,
        required=False,
        label='Store name',
        widget=forms.TextInput(attrs={'placeholder': 'My store'}),
    )
    phone_number = forms.CharField(
        max_length=20,
        required=False,
        widget=forms.TextInput(attrs={'placeholder': '01700000000'}),
    )

    class Meta(UserCreationForm.Meta):
        model = Account
        fields = ['username', 'email', 'phone_number', 'account_type', 'shop_name']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.update({'class': 'form-control'})

    def clean_email(self):
        email = (self.cleaned_data.get('email') or '').strip()
        if email and Account.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise ValidationError("An account with this email address already exists.")
        return email or None

    def save(self, commit=True):
        user = super().save(commit=False)
        account_type = self.cleaned_data.get('account_type') or Account.Role.CUSTOMER
        user.role = account_type
        user.phone_number = self.cleaned_data.get('phone_number')
        user.vendor_status = (
            Account.VendorStatus.PENDING
            if is_vendor_role(account_type)
            else Account.VendorStatus.NOT_APPLICABLE
        )
        if commit:
            user.save()
        return user


# class CustomerRegistrationForm(UserCreationForm):
#     phone_number = forms.CharField(
#         max_length=20,
#         required=False,
#         widget=forms.TextInput(attrs={'placeholder': '01700000000'}),
#     )

#     class Meta(UserCreationForm.Meta):
#         model = Account
#         fields = ['username', 'email', 'phone_number']

#     def __init__(self, *args, **kwargs):
#         super().__init__(*args, **kwargs)
#         for field in self.fields.values():
#             field.widget.attrs.update({'class': 'form-control'})

#     def save(self, commit=True):
#         user = super().save(commit=False)
#         user.role = Account.Role.CUSTOMER
#         user.phone_number = self.cleaned_data.get('phone_number')
#         if commit:
#             user.save()
#         return user


# class VendorRegistrationForm(UserCreationForm):
#     shop_name = forms.CharField(
#         label='Store name',
#         max_length=150,
#         widget=forms.TextInput(attrs={'placeholder': 'My store'}),
#     )
#     phone_number = forms.CharField(
#         max_length=20,
#         required=False,
#         widget=forms.TextInput(attrs={'placeholder': '01700000000'}),
#     )

#     class Meta(UserCreationForm.Meta):
#         model = Account
#         fields = ['username', 'email', 'phone_number']

#     def __init__(self, *args, **kwargs):
#         super().__init__(*args, **kwargs)
#         for field in self.fields.values():
#             field.widget.attrs.update({'class': 'form-control'})

#     def save(self, commit=True):
#         user = super().save(commit=False)
#         user.role = Account.Role.VENDOR
#         user.phone_number = self.cleaned_data.get('phone_number')
#         user.vendor_status = Account.VendorStatus.PENDING
#         if commit:
#             user.save()
#         return user


class LoginForm(AuthenticationForm):
    error_messages = {
        'invalid_login': "Invalid username, email, or password.",
        'inactive': "Your account has been deactivated.",
    }
    username = forms.CharField(
        label='Username or Email',
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Username or you@example.com',
            'autocomplete': 'username',
        })
    )
    password = forms.CharField(
        label='Password',
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': '••••••••'})
    )








import re

User = get_user_model()


# ==========================================
# 1. OTP সংক্রান্ত ফর্মসমূহ
# ==========================================

class SendOTPForm(forms.Form):
    """Form to send OTP to a phone number"""
    phone_number = forms.CharField(
        max_length=15,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': '01XXXXXXXXX',
            'maxlength': '11',
            'autocomplete': 'tel'
        }),
        label='Phone Number'
    )

    def clean_phone_number(self):
        phone = self.cleaned_data.get('phone_number', '').strip()
        if not re.match(r'^01[3-9]\d{8}$', phone):
            raise ValidationError("Please enter a valid 11-digit phone number (e.g. 017XXXXXXXX).")
        return phone


class VerifyOTPForm(forms.Form):
    """Form to verify OTP code"""
    phone_number = forms.CharField(widget=forms.HiddenInput())
    otp = forms.CharField(
        max_length=6,
        min_length=6,
        widget=forms.TextInput(attrs={
            'class': 'form-control text-center fw-bold',
            'placeholder': '------',
            'maxlength': '6',
            'autocomplete': 'one-time-code',
            'style': 'letter-spacing: 6px; font-size: 1.4rem;'
        }),
        label='6-Digit OTP Code'
    )

    def clean(self):
        cleaned_data = super().clean()
        phone = cleaned_data.get('phone_number')
        otp = cleaned_data.get('otp')

        if phone and otp:
            record = PhoneOTP.objects.filter(phone=phone, otp=otp).first()
            if not record:
                raise ValidationError("Invalid OTP code.")
            if not record.is_valid():
                raise ValidationError("OTP code has expired. Please request a new code.")
        return cleaned_data


# ==========================================
# 2. কাস্টমার রেজিস্ট্রেশন ফর্ম
# ==========================================

class CustomerRegistrationForm(forms.ModelForm):
    phone_number = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': '(555) 123-4567 (Optional)',
            'maxlength': '20',
        }),
        label='USA Phone Number (Optional)'
    )
    password1 = forms.CharField(
        label='Password *',
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': '••••••••', 'autocomplete': 'new-password'}),
        required=True,
    )
    password2 = forms.CharField(
        label='Confirm Password *',
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': '••••••••', 'autocomplete': 'new-password'}),
        required=True,
    )

    class Meta:
        model = User
        fields = ['username', 'phone_number', 'email', 'password1', 'password2']
        widgets = {
            'username': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. john_doe', 'autocomplete': 'username'}),
            'email': forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'you@example.com', 'autocomplete': 'email'}),
        }
        labels = {
            'username': 'Username *',
            'email': 'Email Address *',
            'phone_number': 'USA Phone Number (Optional)',
            'password1': 'Password *',
            'password2': 'Confirm Password *',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['email'].required = True
        self.fields['phone_number'].required = False

    def clean_phone_number(self):
        phone = (self.cleaned_data.get('phone_number') or '').strip()
        if not phone:
            return None
        digits = re.sub(r'\D', '', phone)
        if len(digits) == 11 and digits.startswith('1'):
            digits = digits[1:]
        if not re.match(r'^[2-9]\d{9}$', digits):
            raise ValidationError("Please enter a valid 10-digit USA phone number (e.g. (555) 234-5678 or +1 555 234 5678).")

        normalized = f"+1{digits}"
        if User.objects.filter(phone_number__in=[normalized, digits, f"1{digits}", phone]).exists():
            raise ValidationError("An account with this phone number already exists.")
        return normalized

    def clean_email(self):
        email = (self.cleaned_data.get('email') or '').strip()
        if not email:
            raise ValidationError("Email address is required for verification.")
        if User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise ValidationError("An account with this email address already exists.")
        return email

    def clean(self):
        cleaned_data = super().clean()
        p1 = cleaned_data.get('password1')
        p2 = cleaned_data.get('password2')

        if not p1:
            self.add_error('password1', "Please enter a password.")
        elif len(p1) < 6:
            self.add_error('password1', "Password must be at least 6 characters long.")

        if not p2:
            self.add_error('password2', "Please confirm your password.")
        elif p1 and p2 and p1 != p2:
            self.add_error('password2', "Both passwords must match.")
        return cleaned_data

    def save(self, commit=True):
        user = super().save(commit=False)
        p1 = self.cleaned_data.get('password1')
        if p1:
            user.set_password(p1)
        else:
            user.set_password(self.cleaned_data.get('phone_number', ''))

        email = self.cleaned_data.get('email')
        user.email = email if email else None

        if hasattr(user, 'phone'):
            user.phone = self.cleaned_data['phone_number']
        elif hasattr(user, 'phone_number'):
            user.phone_number = self.cleaned_data['phone_number']

        if hasattr(user, 'role') and hasattr(User, 'Role'):
            user.role = User.Role.CUSTOMER

        if commit:
            user.save()
        return user


# ==========================================
# 3. ভেন্ডর রেজিস্ট্রেশন ফর্ম
# ==========================================

class VendorRegistrationForm(forms.ModelForm):
    COUNTRY_CHOICES = [
        ('BD', 'Bangladesh (BD Vendor - BDT)'),
        ('US', 'United States (USA Vendor - USD)'),
    ]
    country = forms.ChoiceField(
        choices=COUNTRY_CHOICES,
        initial='BD',
        widget=forms.Select(attrs={'class': 'form-select', 'id': 'id_vendor_country'}),
        label='Vendor Country / Region'
    )
    shop_name = forms.CharField(
        max_length=200,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Your store name', 'autocomplete': 'organization'}),
        label='Your store name'
    )
    first_name = forms.CharField(
        max_length=150,
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Your name', 'autocomplete': 'name'}),
        label='Your name'
    )
    phone_number = forms.CharField(
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': '01XXXXXXXXX or +1XXXXXXXXXX',
            'maxlength': '20',
            'autocomplete': 'tel',
        }),
        label='Mobile / Phone number'
    )
    email = forms.EmailField(
        required=False,
        widget=forms.EmailInput(attrs={
            'class': 'form-control',
            'placeholder': 'seller@example.com',
            'autocomplete': 'email',
        }),
        label='Email address'
    )
    password1 = forms.CharField(
        label='Password',
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': '••••••••', 'autocomplete': 'new-password'}),
        help_text='Use a strong password of at least 8 characters.'
    )
    password2 = forms.CharField(
        label='Confirm password',
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': '••••••••', 'autocomplete': 'new-password'})
    )
    username = forms.CharField(
        required=False,
        widget=forms.HiddenInput(),
    )
    agree_terms = forms.BooleanField(
        required=True,
        error_messages={
            'required': 'Please agree to the Seller Privacy Policy and Seller Terms & Conditions.'
        },
        widget=forms.CheckboxInput(attrs={
            'class': 'form-check-input',
            'id': 'id_seller_agree_terms',
            'required': 'required',
        }),
    )

    class Meta:
        model = User
        fields = ['username', 'country', 'first_name', 'phone_number', 'email', 'shop_name', 'password1', 'password2']
        labels = {
            'shop_name': 'Your store name',
            'first_name': 'Your name',
            'phone_number': 'Mobile number',
            'email': 'Email address',
            'password1': 'Password',
            'password2': 'Confirm password',
        }

    def clean_shop_name(self):
        shop_name = self.cleaned_data.get('shop_name', '').strip()
        if len(shop_name) < 3:
            raise ValidationError("Store name must be at least 3 characters long.")
        return shop_name

    def clean_phone_number(self):
        phone = self.cleaned_data.get('phone_number', '').strip()
        country = (self.data.get('country') or 'BD').upper()
        if country == 'US':
            clean_phone = re.sub(r'[\s\-().]', '', phone)
            if not re.match(r'^(?:\+?1)?\d{10}$', clean_phone):
                raise ValidationError("Please enter a valid 10-digit USA phone number (e.g. +1 555 123 4567).")
        else:
            clean_phone = re.sub(r'[\s\-]', '', phone)
            if not re.match(r'^(?:\+?88)?01[3-9]\d{8}$', clean_phone):
                raise ValidationError("Please enter a valid 11-digit mobile number (e.g. 017XXXXXXXX).")
        user_model_fields = [f.name for f in User._meta.get_fields()]
        phone_field = 'phone' if 'phone' in user_model_fields else 'phone_number'

        if User.objects.filter(**{phone_field: phone}).exists():
            raise ValidationError("An account with this phone number already exists.")
        return phone

    def clean_email(self):
        email = self.cleaned_data.get('email', '')
        if not email:
            return None
        email = email.strip()
        if not email:
            return None
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError("An account with this email address already exists.")
        return email

    def clean(self):
        cleaned_data = super().clean()
        p1 = cleaned_data.get('password1')
        p2 = cleaned_data.get('password2')

        if p1 and p2 and p1 != p2:
            self.add_error('password2', "Both passwords must match.")

        # Auto-generate username if not explicitly passed
        username = cleaned_data.get('username')
        if not username:
            raw_base = cleaned_data.get('shop_name') or cleaned_data.get('first_name') or cleaned_data.get('phone_number') or 'seller'
            from django.utils.text import slugify
            base_slug = slugify(raw_base).replace('-', '_')
            if not base_slug:
                base_slug = f"seller_{cleaned_data.get('phone_number', '')[-4:]}"
            candidate = base_slug
            counter = 1
            while User.objects.filter(username=candidate).exists():
                candidate = f"{base_slug}_{counter}"
                counter += 1
            cleaned_data['username'] = candidate

        return cleaned_data

    def save(self, commit=True):
        user = super().save(commit=False)
        user.username = self.cleaned_data['username']
        user.set_password(self.cleaned_data['password1'])

        email = self.cleaned_data.get('email')
        user.email = email if email else None

        country = self.cleaned_data.get('country', 'BD')
        if hasattr(user, 'role') and hasattr(User, 'Role'):
            user.role = User.Role.USA_VENDOR if country == 'US' else User.Role.BD_VENDOR

        if hasattr(user, 'phone'):
            user.phone = self.cleaned_data['phone_number']
        elif hasattr(user, 'phone_number'):
            user.phone_number = self.cleaned_data['phone_number']

        if self.cleaned_data.get('first_name'):
            user.first_name = self.cleaned_data['first_name']

        if commit:
            user.save()
        return user


# ==========================================
# 3.1. ভেন্ডর প্রোফাইল ও ব্যাংক/পেমেন্ট ফর্ম
# ==========================================

class VendorStoreProfileForm(forms.ModelForm):
    avatar = forms.ImageField(
        required=False,
        label='Profile Photo (Avatar)',
        widget=forms.FileInput(attrs={'class': 'form-control', 'accept': 'image/*', 'id': 'id_vendor_avatar'}),
    )
    shop_name = forms.CharField(
        max_length=150,
        required=True,
        label='Store / Shop Name',
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. Fashion Hub'})
    )
    first_name = forms.CharField(
        max_length=150,
        required=False,
        label='First Name',
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'First Name'})
    )
    last_name = forms.CharField(
        max_length=150,
        required=False,
        label='Last Name',
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Last Name'})
    )
    email = forms.EmailField(
        required=False,
        label='Business Email',
        widget=forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'seller@example.com'})
    )

    class Meta:
        from apps.vendor.models import VendorStore
        model = VendorStore
        fields = [
            'logo', 'banner', 'promo_banner_1', 'promo_banner_2',
            'country', 'payout_currency', 'preferred_payout_method',
            'bd_district', 'bd_city', 'bd_address',
            'nid_number', 'nid_front_document', 'nid_back_document',
            'trade_license_number', 'trade_license_document', 'tin_number',
            'us_street_address', 'us_city', 'us_state', 'us_zip_code',
            'ein_or_ssn_last4', 'us_business_license_document', 'us_gov_id_document',
            'ach_routing_number', 'ach_account_number', 'us_payout_email',
            'account_holder_name', 'bank_name', 'bank_account_number',
            'bank_branch_name', 'bank_routing_number',
            'mobile_banking_provider', 'mobile_banking_number'
        ]
        widgets = {
            'logo': forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': 'image/*', 'id': 'id_store_logo'}),
            'banner': forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': 'image/*', 'id': 'id_store_banner'}),
            'promo_banner_1': forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': 'image/*', 'id': 'id_promo_banner_1'}),
            'promo_banner_2': forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': 'image/*', 'id': 'id_promo_banner_2'}),
            'country': forms.Select(attrs={'class': 'form-select', 'id': 'id_store_country'}),
            'payout_currency': forms.Select(attrs={'class': 'form-select'}),
            'preferred_payout_method': forms.Select(attrs={'class': 'form-select'}),
            'bd_district': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. Dhaka'}),
            'bd_city': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. Gulshan'}),
            'bd_address': forms.Textarea(attrs={'class': 'form-control', 'rows': 2, 'placeholder': 'Full Address'}),
            'nid_number': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'NID Number'}),
            'nid_front_document': forms.ClearableFileInput(attrs={'class': 'form-control'}),
            'nid_back_document': forms.ClearableFileInput(attrs={'class': 'form-control'}),
            'trade_license_number': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Trade License Number'}),
            'trade_license_document': forms.ClearableFileInput(attrs={'class': 'form-control'}),
            'tin_number': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'TIN / BIN Number (Optional)'}),
            'us_street_address': forms.TextInput(attrs={'class': 'form-control', 'placeholder': '123 Main St, Suite 100'}),
            'us_city': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'New York'}),
            'us_state': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'NY'}),
            'us_zip_code': forms.TextInput(attrs={'class': 'form-control', 'placeholder': '10001'}),
            'ein_or_ssn_last4': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'XX-XXXXXXX or Last 4 SSN'}),
            'us_business_license_document': forms.ClearableFileInput(attrs={'class': 'form-control'}),
            'us_gov_id_document': forms.ClearableFileInput(attrs={'class': 'form-control'}),
            'ach_routing_number': forms.TextInput(attrs={'class': 'form-control', 'placeholder': '9-digit ACH Routing'}),
            'ach_account_number': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'US Bank Account Number'}),
            'us_payout_email': forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'payout@usstore.com'}),
            'account_holder_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. MD. RAHIM'}),
            'bank_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. Dutch-Bangla Bank'}),
            'bank_account_number': forms.TextInput(attrs={'class': 'form-control', 'inputmode': 'numeric', 'placeholder': 'Bank Account Number'}),
            'bank_branch_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. Gulshan Branch'}),
            'bank_routing_number': forms.TextInput(attrs={'class': 'form-control', 'inputmode': 'numeric', 'placeholder': 'Routing Number'}),
            'mobile_banking_provider': forms.Select(
                choices=[('', 'Select Provider'), ('bKash', 'bKash'), ('Nagad', 'Nagad'), ('Rocket', 'Rocket'), ('Upay', 'Upay')],
                attrs={'class': 'form-select'}
            ),
            'mobile_banking_number': forms.TextInput(attrs={'class': 'form-control', 'placeholder': '01XXXXXXXXX', 'inputmode': 'tel'}),
        }
        labels = {
            'account_holder_name': 'Account Holder Name',
            'bank_name': 'Bank Name',
            'bank_account_number': 'Bank Account Number',
            'bank_branch_name': 'Branch Name',
            'bank_routing_number': 'Routing Number',
            'mobile_banking_provider': 'Mobile Banking Provider',
            'mobile_banking_number': 'Mobile Banking Number',
        }

    def __init__(self, *args, user=None, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk:
            self.fields['shop_name'].initial = self.instance.name
        if self.user:
            self.fields['first_name'].initial = self.user.first_name
            self.fields['last_name'].initial = self.user.last_name
            self.fields['email'].initial = self.user.email
            is_admin = self.user.is_superuser or getattr(self.user, 'role', None) == 'ADMIN'
            if not is_admin and self.instance and self.instance.pk and 'country' in self.fields:
                self.fields['country'].disabled = True

    def save(self, commit=True):
        from django.utils import timezone

        from apps.vendor.models import VendorStore

        store = super().save(commit=False)
        store.name = self.cleaned_data['shop_name'].strip()
        has_bd_kyc = bool(store.nid_number or store.trade_license_number or store.nid_front_document)
        has_us_kyc = bool(store.ein_or_ssn_last4 or store.us_business_license_document or store.us_gov_id_document)
        if (has_bd_kyc or has_us_kyc) and store.kyc_status in (
            VendorStore.KYCStatus.NOT_SUBMITTED,
            VendorStore.KYCStatus.REJECTED,
        ):
            store.kyc_status = VendorStore.KYCStatus.PENDING
            store.kyc_submitted_at = timezone.now()
            store.kyc_rejection_reason = ''

        if commit:
            store.save()
            if self.user:
                self.user.first_name = self.cleaned_data.get('first_name', '').strip()
                self.user.last_name = self.cleaned_data.get('last_name', '').strip()
                self.user.email = self.cleaned_data.get('email', '').strip() or None
                new_role = Account.Role.USA_VENDOR if store.country == VendorStore.Country.US else Account.Role.BD_VENDOR
                if self.user.role in (Account.Role.SELLER, Account.Role.BD_VENDOR, Account.Role.USA_VENDOR):
                    self.user.role = new_role
                update_fields = ['first_name', 'last_name', 'email', 'role']
                new_avatar = self.cleaned_data.get('avatar')
                if new_avatar:
                    self.user.avatar = new_avatar
                    update_fields.append('avatar')
                self.user.save(update_fields=update_fields)
        return store


# ==========================================
# 4. অ্যাডমিন ইউজার ম্যানেজমেন্ট ফর্ম
# ==========================================

DASHBOARD_ROLE_CHOICES = [
    (Account.Role.CUSTOMER, 'Customer'),
    (Account.Role.SELLER, 'Seller'),
    (Account.Role.BD_VENDOR, 'Bangladesh Vendor'),
    (Account.Role.USA_VENDOR, 'USA Vendor'),
    (Account.Role.WMS, 'Warehouse Management (WMS)'),
    (Account.Role.ADMIN, 'Admin / Staff'),
]


class AdminUserCreateForm(forms.ModelForm):
    password = forms.CharField(
        label='Password',
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': '••••••••'}),
        help_text='Use a strong password of at least 8 characters.'
    )
    role = forms.ChoiceField(
        choices=DASHBOARD_ROLE_CHOICES,
        initial=Account.Role.CUSTOMER,
        label='Assigned Role',
        widget=forms.Select(attrs={'class': 'form-select'})
    )
    shop_name = forms.CharField(
        max_length=150,
        required=False,
        label='Store / Shop Name (for Sellers)',
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. Dhaka Fashion Store'})
    )
    account_holder_name = forms.CharField(max_length=150, required=False, label='Account Holder Name', widget=forms.TextInput(attrs={'class': 'form-control'}))
    bank_name = forms.CharField(max_length=150, required=False, label='Bank Name', widget=forms.TextInput(attrs={'class': 'form-control'}))
    bank_account_number = forms.CharField(max_length=50, required=False, label='Bank Account Number', widget=forms.TextInput(attrs={'class': 'form-control'}))
    bank_branch_name = forms.CharField(max_length=150, required=False, label='Branch Name', widget=forms.TextInput(attrs={'class': 'form-control'}))
    bank_routing_number = forms.CharField(max_length=50, required=False, label='Routing Number', widget=forms.TextInput(attrs={'class': 'form-control'}))
    mobile_banking_provider = forms.ChoiceField(
        required=False,
        label='Mobile Banking Provider',
        choices=[('', 'Select provider'), ('bKash', 'bKash'), ('Nagad', 'Nagad'), ('Rocket', 'Rocket'), ('Upay', 'Upay')],
        widget=forms.Select(attrs={'class': 'form-select'})
    )
    mobile_banking_number = forms.CharField(max_length=20, required=False, label='Mobile Banking Number', widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': '01XXXXXXXXX'}))
    free_delivery_enabled = forms.BooleanField(required=False, label='Free Delivery Enabled?', widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}))
    free_delivery_min_order_amount = forms.DecimalField(required=False, decimal_places=2, max_digits=10, initial=0.00, label='Min Order for Free Delivery (৳)', widget=forms.NumberInput(attrs={'class': 'form-control'}))
    vendor_status = forms.ChoiceField(
        choices=Account.VendorStatus.choices,
        required=False,
        initial=Account.VendorStatus.NOT_APPLICABLE,
        widget=forms.Select(attrs={'class': 'form-select'})
    )

    class Meta:
        model = Account
        fields = [
            'username', 'first_name', 'last_name', 'email', 'phone_number',
            'role', 'vendor_status', 'is_paimart_verified', 'is_active'
        ]
        widgets = {
            'username': forms.TextInput(attrs={'class': 'form-control'}),
            'first_name': forms.TextInput(attrs={'class': 'form-control'}),
            'last_name': forms.TextInput(attrs={'class': 'form-control'}),
            'email': forms.EmailInput(attrs={'class': 'form-control'}),
            'phone_number': forms.TextInput(attrs={'class': 'form-control'}),
            'is_paimart_verified': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }

    def clean_role(self):
        role = self.cleaned_data.get('role')
        if role == Account.Role.SUPER_ADMIN:
            raise ValidationError("Super Admin accounts can only be created from the Django admin panel.")
        return role

    def clean(self):
        cleaned_data = super().clean()
        role = cleaned_data.get('role')
        vendor_status = cleaned_data.get('vendor_status')
        if is_vendor_role(role):
            if not vendor_status or vendor_status == Account.VendorStatus.NOT_APPLICABLE:
                cleaned_data['vendor_status'] = Account.VendorStatus.APPROVED
        else:
            cleaned_data['vendor_status'] = Account.VendorStatus.NOT_APPLICABLE
        return cleaned_data

    def clean_email(self):
        email = self.cleaned_data.get('email')
        if email:
            email = email.strip()
            if Account.objects.filter(email__iexact=email).exists():
                raise ValidationError("This email address is already in use.")
        return email or None

    def clean_username(self):
        username = self.cleaned_data.get('username', '').strip()
        if Account.objects.filter(username__iexact=username).exists():
            raise ValidationError("This username already exists.")
        return username

    def save(self, commit=True):
        user = super().save(commit=False)
        password = self.cleaned_data.get('password')
        if password:
            user.set_password(password)

        # Super admin cannot be created via website dashboard
        user.is_superuser = False
        user.is_staff = (user.role == Account.Role.ADMIN)

        if commit:
            user.save()
            role = self.cleaned_data.get('role')
            if is_vendor_role(role):
                shop_name = self.cleaned_data.get('shop_name', '').strip() or f"{user.username}'s Store"
                from django.utils.text import slugify

                from apps.vendor.models import VendorStore
                base_slug = slugify(shop_name) or f"store-{user.id}"
                slug = f"{base_slug}-{user.id}"
                store, _ = VendorStore.objects.get_or_create(
                    owner=user,
                    defaults={'name': shop_name, 'slug': slug}
                )
                store.name = shop_name
                store.account_holder_name = self.cleaned_data.get('account_holder_name', '')
                store.bank_name = self.cleaned_data.get('bank_name', '')
                store.bank_account_number = self.cleaned_data.get('bank_account_number', '')
                store.bank_branch_name = self.cleaned_data.get('bank_branch_name', '')
                store.bank_routing_number = self.cleaned_data.get('bank_routing_number', '')
                store.mobile_banking_provider = self.cleaned_data.get('mobile_banking_provider', '')
                store.mobile_banking_number = self.cleaned_data.get('mobile_banking_number', '')
                store.free_delivery_enabled = self.cleaned_data.get('free_delivery_enabled', False)
                store.free_delivery_min_order_amount = self.cleaned_data.get('free_delivery_min_order_amount') or 0.00
                store.save()
        return user


class AdminUserEditForm(forms.ModelForm):
    password = forms.CharField(
        label='Reset Password (leave blank to keep current)',
        required=False,
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': '••••••••'}),
        help_text='Leave blank to keep the current password.'
    )
    role = forms.ChoiceField(
        choices=DASHBOARD_ROLE_CHOICES,
        label='Assigned Role',
        widget=forms.Select(attrs={'class': 'form-select'})
    )
    shop_name = forms.CharField(
        max_length=150,
        required=False,
        label='Store / Shop Name (for Sellers)',
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. Dhaka Fashion Store'})
    )
    account_holder_name = forms.CharField(max_length=150, required=False, label='Account Holder Name', widget=forms.TextInput(attrs={'class': 'form-control'}))
    bank_name = forms.CharField(max_length=150, required=False, label='Bank Name', widget=forms.TextInput(attrs={'class': 'form-control'}))
    bank_account_number = forms.CharField(max_length=50, required=False, label='Bank Account Number', widget=forms.TextInput(attrs={'class': 'form-control'}))
    bank_branch_name = forms.CharField(max_length=150, required=False, label='Branch Name', widget=forms.TextInput(attrs={'class': 'form-control'}))
    bank_routing_number = forms.CharField(max_length=50, required=False, label='Routing Number', widget=forms.TextInput(attrs={'class': 'form-control'}))
    mobile_banking_provider = forms.ChoiceField(
        required=False,
        label='Mobile Banking Provider',
        choices=[('', 'Select provider'), ('bKash', 'bKash'), ('Nagad', 'Nagad'), ('Rocket', 'Rocket'), ('Upay', 'Upay')],
        widget=forms.Select(attrs={'class': 'form-select'})
    )
    mobile_banking_number = forms.CharField(max_length=20, required=False, label='Mobile Banking Number', widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': '01XXXXXXXXX'}))
    free_delivery_enabled = forms.BooleanField(required=False, label='Free Delivery Enabled?', widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}))
    free_delivery_min_order_amount = forms.DecimalField(required=False, decimal_places=2, max_digits=10, initial=0.00, label='Min Order for Free Delivery (৳)', widget=forms.NumberInput(attrs={'class': 'form-control'}))
    vendor_status = forms.ChoiceField(
        choices=Account.VendorStatus.choices,
        required=False,
        widget=forms.Select(attrs={'class': 'form-select'})
    )

    class Meta:
        model = Account
        fields = [
            'username', 'first_name', 'last_name', 'email', 'phone_number',
            'role', 'vendor_status', 'is_paimart_verified', 'is_active'
        ]
        widgets = {
            'username': forms.TextInput(attrs={'class': 'form-control'}),
            'first_name': forms.TextInput(attrs={'class': 'form-control'}),
            'last_name': forms.TextInput(attrs={'class': 'form-control'}),
            'email': forms.EmailInput(attrs={'class': 'form-control'}),
            'phone_number': forms.TextInput(attrs={'class': 'form-control'}),
            'is_paimart_verified': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk:
            self.fields['role'].initial = self.instance.role
            self.fields['vendor_status'].initial = self.instance.vendor_status
            store = getattr(self.instance, 'store', None)
            if store:
                self.fields['shop_name'].initial = store.name
                self.fields['account_holder_name'].initial = store.account_holder_name
                self.fields['bank_name'].initial = store.bank_name
                self.fields['bank_account_number'].initial = store.bank_account_number
                self.fields['bank_branch_name'].initial = store.bank_branch_name
                self.fields['bank_routing_number'].initial = store.bank_routing_number
                self.fields['mobile_banking_provider'].initial = store.mobile_banking_provider
                self.fields['mobile_banking_number'].initial = store.mobile_banking_number
                self.fields['free_delivery_enabled'].initial = store.free_delivery_enabled
                self.fields['free_delivery_min_order_amount'].initial = store.free_delivery_min_order_amount

    def clean_role(self):
        role = self.cleaned_data.get('role')
        if role == Account.Role.SUPER_ADMIN:
            raise ValidationError("Super Admin accounts can only be managed from the Django admin panel.")
        return role

    def clean(self):
        cleaned_data = super().clean()
        role = cleaned_data.get('role')
        vendor_status = cleaned_data.get('vendor_status')
        if is_vendor_role(role):
            if not vendor_status or vendor_status == Account.VendorStatus.NOT_APPLICABLE:
                cleaned_data['vendor_status'] = Account.VendorStatus.APPROVED
        else:
            cleaned_data['vendor_status'] = Account.VendorStatus.NOT_APPLICABLE
        return cleaned_data

    def clean_email(self):
        email = self.cleaned_data.get('email')
        if email:
            email = email.strip()
            qs = Account.objects.filter(email__iexact=email)
            if self.instance and self.instance.pk:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise ValidationError("This email is already used by another account.")
        return email or None

    def clean_username(self):
        username = self.cleaned_data.get('username', '').strip()
        qs = Account.objects.filter(username__iexact=username)
        if self.instance and self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise ValidationError("This username is already taken.")
        return username

    def save(self, commit=True):
        user = super().save(commit=False)
        password = self.cleaned_data.get('password')
        if password:
            user.set_password(password)

        # Never grant superuser via website dashboard
        user.is_superuser = False
        user.is_staff = (user.role == Account.Role.ADMIN)

        if commit:
            user.save()
            role = self.cleaned_data.get('role')
            if is_vendor_role(role):
                shop_name = self.cleaned_data.get('shop_name', '').strip() or f"{user.username}'s Store"
                from django.utils.text import slugify

                from apps.vendor.models import VendorStore
                base_slug = slugify(shop_name) or f"store-{user.id}"
                slug = f"{base_slug}-{user.id}"
                store, _ = VendorStore.objects.get_or_create(
                    owner=user,
                    defaults={'name': shop_name, 'slug': slug}
                )
                store.name = shop_name
                store.account_holder_name = self.cleaned_data.get('account_holder_name', '')
                store.bank_name = self.cleaned_data.get('bank_name', '')
                store.bank_account_number = self.cleaned_data.get('bank_account_number', '')
                store.bank_branch_name = self.cleaned_data.get('bank_branch_name', '')
                store.bank_routing_number = self.cleaned_data.get('bank_routing_number', '')
                store.mobile_banking_provider = self.cleaned_data.get('mobile_banking_provider', '')
                store.mobile_banking_number = self.cleaned_data.get('mobile_banking_number', '')
                store.free_delivery_enabled = self.cleaned_data.get('free_delivery_enabled', False)
                store.free_delivery_min_order_amount = self.cleaned_data.get('free_delivery_min_order_amount') or 0.00
                store.save()
        return user


# ==========================================
# CUSTOMER DARAZ-STYLE DASHBOARD FORMS
# ==========================================

class CustomerProfileForm(forms.ModelForm):
    class Meta:
        model = Account
        fields = [
            'first_name',
            'last_name',
            'email',
            'phone_number',
            'gender',
            'date_of_birth',
            'avatar',
        ]
        widgets = {
            'first_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'First Name'}),
            'last_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Last Name'}),
            'email': forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'email@example.com'}),
            'phone_number': forms.TextInput(attrs={'class': 'form-control', 'placeholder': '01XXXXXXXXX'}),
            'gender': forms.Select(attrs={'class': 'form-select'}),
            'date_of_birth': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'avatar': forms.FileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
        }

    def clean_email(self):
        email = self.cleaned_data.get('email')
        if email:
            email = email.strip()
            qs = Account.objects.filter(email__iexact=email)
            if self.instance and self.instance.pk:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise ValidationError("This email address is already in use by another account.")
        return email or None

    def clean_phone_number(self):
        phone = self.cleaned_data.get('phone_number')
        if phone:
            phone = str(phone).strip()
            clean_11, _ = clean_bangladeshi_phone(phone)
            if clean_11 and len(clean_11) == 11:
                phone = clean_11
        return phone


class AdminProfileForm(forms.ModelForm):
    class Meta:
        model = Account
        fields = ['first_name', 'last_name', 'email', 'phone_number', 'avatar']
        widgets = {
            'first_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'First Name'}),
            'last_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Last Name'}),
            'email': forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'admin@example.com'}),
            'phone_number': forms.TextInput(attrs={'class': 'form-control', 'placeholder': '01XXXXXXXXX'}),
            'avatar': forms.FileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
        }

    def clean_email(self):
        email = self.cleaned_data.get('email')
        if email:
            email = email.strip()
            qs = Account.objects.filter(email__iexact=email)
            if self.instance and self.instance.pk:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise ValidationError("This email address is already in use by another account.")
        return email or None


class CustomerPasswordChangeForm(forms.Form):
    old_password = forms.CharField(
        label="Current Password",
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': '••••••••'}),
        required=True
    )
    new_password = forms.CharField(
        label="New Password",
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': '••••••••'}),
        min_length=6,
        required=True
    )
    confirm_password = forms.CharField(
        label="Confirm New Password",
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': '••••••••'}),
        min_length=6,
        required=True
    )

    def __init__(self, user, *args, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean_old_password(self):
        old_password = self.cleaned_data.get('old_password')
        if not self.user.check_password(old_password):
            raise ValidationError("Current password is incorrect.")
        return old_password

    def clean(self):
        cleaned_data = super().clean()
        new_pass = cleaned_data.get('new_password')
        confirm_pass = cleaned_data.get('confirm_password')

        if new_pass and confirm_pass and new_pass != confirm_pass:
            self.add_error('confirm_password', "The two passwords do not match.")
        return cleaned_data


class CustomerAddressForm(forms.ModelForm):
    class Meta:
        model = CustomerAddress
        fields = [
            'full_name',
            'phone_number',
            'district',
            'thana',
            'address',
            'landmark',
            'address_type',
            'is_default_shipping',
            'is_default_billing',
        ]
        widgets = {
            'full_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Recipient Full Name', 'required': True}),
            'phone_number': forms.TextInput(attrs={'class': 'form-control', 'placeholder': '01XXXXXXXXX', 'required': True}),
            'district': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Select District', 'required': True}),
            'thana': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Select Thana / Upazila', 'required': True}),
            'address': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'House / Building No, Road No, Area details...', 'required': True}),
            'landmark': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. Near City School, Opposite Mosque (Optional)'}),
            'address_type': forms.Select(attrs={'class': 'form-select'}),
            'is_default_shipping': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'is_default_billing': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }


class PasswordResetRequestForm(forms.Form):
    email = forms.EmailField(
        label='Email address',
        widget=forms.EmailInput(attrs={
            'class': 'form-control',
            'placeholder': 'Enter your registered email address',
            'autocomplete': 'email',
            'autofocus': True,
        }),
    )


class SetNewPasswordForm(forms.Form):
    new_password1 = forms.CharField(
        label='New Password',
        strip=False,
        widget=forms.PasswordInput(attrs={
            'class': 'form-control',
            'placeholder': 'Enter a strong new password',
            'autocomplete': 'new-password',
        }),
    )
    new_password2 = forms.CharField(
        label='Confirm Password',
        strip=False,
        widget=forms.PasswordInput(attrs={
            'class': 'form-control',
            'placeholder': 'Re-enter your new password',
            'autocomplete': 'new-password',
        }),
    )

    def __init__(self, *args, user=None, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned_data = super().clean()
        password1 = cleaned_data.get('new_password1')
        password2 = cleaned_data.get('new_password2')
        if password1 and password2 and password1 != password2:
            self.add_error('new_password2', 'The two passwords do not match.')
        if password1 and password2 and password1 == password2:
            try:
                validate_password(password1, self.user)
            except ValidationError as exc:
                self.add_error('new_password1', exc)
        return cleaned_data


class OrderCancelForm(forms.Form):
    REASON_CHOICES = [
        ('changed_mind', 'Changed mind / No longer needed'),
        ('wrong_address', 'Incorrect delivery address'),
        ('found_cheaper', 'Found a cheaper price elsewhere'),
        ('delayed_delivery', 'Delivery time is taking too long'),
        ('ordered_wrong_item', 'Ordered wrong item or size'),
        ('duplicate_order', 'Placed duplicate order by mistake'),
        ('other', 'Other reason'),
    ]

    cancel_reason = forms.ChoiceField(
        choices=REASON_CHOICES,
        widget=forms.Select(attrs={'class': 'form-select'}),
        label="Select Cancellation Reason"
    )
    cancel_note = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'Write any additional comments (Optional)...'}),
        label="Comments (Optional)"
    )


class OrderReturnForm(forms.Form):
    REASON_CHOICES = [
        ('defective', 'Defective / Damaged Product'),
        ('wrong_item', 'Wrong Item Delivered'),
        ('not_matching', 'Does Not Match Description or Picture'),
        ('size_fit', 'Size / Fitting Issue'),
        ('change_mind', 'Changed Mind / No Longer Needed'),
        ('other', 'Other Issue'),
    ]

    REFUND_METHODS = [
        ('bKash', 'bKash'),
        ('Nagad', 'Nagad'),
        ('Rocket', 'Rocket'),
        ('Bank', 'Bank Transfer'),
    ]

    reason = forms.ChoiceField(
        choices=REASON_CHOICES,
        widget=forms.Select(attrs={'class': 'form-select'}),
        label="Reason for Return"
    )
    details = forms.CharField(
        widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'Please explain the issue with the product in detail...', 'required': True}),
        label="Detailed Issue & Explanation"
    )
    refund_method = forms.ChoiceField(
        choices=REFUND_METHODS,
        widget=forms.Select(attrs={'class': 'form-select'}),
        label="Preferred Refund Method"
    )
    refund_account = forms.CharField(
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'bKash / Nagad Number or Bank Name & Account No.', 'required': True}),
        label="Refund Account Number / Bank Details"
    )
