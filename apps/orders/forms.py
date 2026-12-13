import json
import os

from django import forms
from django.conf import settings

# প্রজেক্টের রুট থেকে ফাইলের ডায়নামিক পাথ
JSON_FILE_PATH = os.path.join(settings.BASE_DIR, 'apps', 'orders', 'data', 'bd_districts_thanas.json')

def get_district_choices():
    choices = [('', 'Select District / State')]
    if os.path.exists(JSON_FILE_PATH):
        with open(JSON_FILE_PATH, 'r', encoding='utf-8') as f:
            data = json.load(f)
            districts = sorted(list({item['district'] for item in data if 'district' in item}))
            choices.extend([(d, d) for d in districts])
    return choices

class CheckoutForm(forms.Form):
    COUNTRY_CHOICES = [
        ('US', 'United States (USA)'),
        ('BD', 'Bangladesh (BD)'),
    ]
    USA_ZONE_CHOICES = [
        ('usa_domestic', 'USA Domestic (USA Warehouse)'),
        ('bd_to_usa', 'Bangladesh → USA International (Air/Cargo)'),
    ]

    full_name = forms.CharField(max_length=200, widget=forms.TextInput(attrs={'class': 'form-control'}))
    email = forms.EmailField(required=False, widget=forms.EmailInput(attrs={'class': 'form-control'}))
    phone_number = forms.CharField(max_length=20, widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': '+1 (555) 123-4567'}))

    shipping_country = forms.ChoiceField(
        choices=COUNTRY_CHOICES,
        initial='US',
        required=False,
        widget=forms.Select(attrs={'class': 'form-select', 'id': 'id_shipping_country'})
    )
    shipping_zone_type = forms.ChoiceField(
        choices=USA_ZONE_CHOICES,
        initial='usa_domestic',
        required=False,
        widget=forms.Select(attrs={'class': 'form-select', 'id': 'id_shipping_zone_type'})
    )
    us_state = forms.CharField(max_length=50, required=False, widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. NY, CA, TX'}))
    us_city = forms.CharField(max_length=100, required=False, widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. New York'}))
    us_zip_code = forms.CharField(max_length=20, required=False, widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. 10001'}))

    district = forms.ChoiceField(
        choices=[],
        required=False,
        widget=forms.Select(attrs={'class': 'form-select', 'id': 'id_district'})
    )
    thana = forms.ChoiceField(
        choices=[('', 'Select District / State first')],
        required=False,
        widget=forms.Select(attrs={'class': 'form-select', 'id': 'id_thana'})
    )

    shipping_address = forms.CharField(widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 3}))
    create_account = forms.BooleanField(
        required=False,
        initial=False,
        label='Create an account for faster checkout',
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
    )
    username = forms.CharField(max_length=150, required=False, widget=forms.TextInput(attrs={'class': 'form-control'}))
    password1 = forms.CharField(required=False, widget=forms.PasswordInput(attrs={'class': 'form-control'}), label='Password')
    password2 = forms.CharField(required=False, widget=forms.PasswordInput(attrs={'class': 'form-control'}), label='Confirm Password')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['district'].choices = get_district_choices()

        # পোস্ট রিকোয়েস্টের সময় সিলেক্ট করা থানার ভ্যালিডেশন নিশ্চিত করা
        if 'district' in self.data and 'thana' in self.data:
            selected_thana = self.data.get('thana')
            if selected_thana:
                self.fields['thana'].choices = [(selected_thana, selected_thana)]
        elif self.initial.get('thana'):
            selected_thana = self.initial['thana']
            self.fields['thana'].choices = [('', 'Select Area'), (selected_thana, selected_thana)]

    def clean(self):
        cleaned_data = super().clean()
        create_account = cleaned_data.get('create_account')
        username = cleaned_data.get('username')
        password1 = cleaned_data.get('password1')
        password2 = cleaned_data.get('password2')

        if create_account:
            if not username:
                self.add_error('username', 'Username is required to create an account.')
            if not password1:
                self.add_error('password1', 'Password is required to create an account.')
            if not password2:
                self.add_error('password2', 'Please confirm your password.')
            if password1 and password2 and password1 != password2:
                self.add_error('password2', 'Passwords do not match.')

        return cleaned_data


from apps.products.models import DeliverySettings

from .models import Coupon


class CouponForm(forms.ModelForm):
    class Meta:
        model = Coupon
        fields = [
            'code', 'seller', 'discount_type', 'discount_value',
            'min_purchase_amount', 'max_discount_amount',
            'start_date', 'end_date', 'usage_limit', 'is_active'
        ]
        widgets = {
            'code': forms.TextInput(attrs={'class': 'form-control text-uppercase', 'placeholder': 'যেমন: EID50, SAVE20'}),
            'seller': forms.Select(attrs={'class': 'form-select'}),
            'discount_type': forms.Select(attrs={'class': 'form-select'}),
            'discount_value': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'যেমন: 10 অথবা 50', 'step': '0.01'}),
            'min_purchase_amount': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'যেমন: 500', 'step': '0.01'}),
            'max_discount_amount': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'যেমন: 200 (শতাংশের ক্ষেত্রে প্রযোজ্য)', 'step': '0.01'}),
            'start_date': forms.DateTimeInput(attrs={'class': 'form-control', 'type': 'datetime-local'}),
            'end_date': forms.DateTimeInput(attrs={'class': 'form-control', 'type': 'datetime-local'}),
            'usage_limit': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'খালি রাখলে সীমাহীন'}),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }

    def __init__(self, *args, **kwargs):
        user = kwargs.pop('user', None)
        super().__init__(*args, **kwargs)
        if user and not user.is_superuser and getattr(user, 'role', None) not in ['SUPER_ADMIN', 'ADMIN']:
            if 'seller' in self.fields:
                self.fields['seller'].widget = forms.HiddenInput()
                self.fields['seller'].required = False
                self.fields['seller'].initial = user
        elif 'seller' in self.fields:
            from apps.accounts.models import Account
            self.fields['seller'].queryset = Account.objects.filter(role__in=[Account.Role.SELLER, Account.Role.BD_VENDOR, Account.Role.USA_VENDOR, 'VENDOR'])
            self.fields['seller'].empty_label = "— গ্লোবাল কুপন (সকল সেলার / পুরো সাইট) —"


class SellerDeliverySettingsForm(forms.ModelForm):
    class Meta:
        from apps.vendor.models import VendorStore
        model = VendorStore
        fields = ['free_delivery_enabled', 'free_delivery_min_order_amount']
        labels = {
            'free_delivery_enabled': "স্টোর ফ্রি ডেলিভারি চালু করুন",
            'free_delivery_min_order_amount': "ফ্রি ডেলিভারির জন্য ন্যূনতম অর্ডার মূল্য (৳)",
        }
        widgets = {
            'free_delivery_enabled': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'free_delivery_min_order_amount': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'যেমন: 200', 'step': '0.01'}),
        }

    def clean_free_delivery_min_order_amount(self):
        amount = self.cleaned_data.get('free_delivery_min_order_amount')
        if amount is None:
            return 0.00
        if amount < 0:
            raise forms.ValidationError("ন্যূনতম অর্ডারের পরিমাণ ঋণাত্মক হতে পারে না।")
        return amount


class GlobalDeliverySettingsForm(forms.ModelForm):
    class Meta:
        model = DeliverySettings
        fields = ['inside_dhaka_charge', 'outside_dhaka_charge']
        widgets = {
            'inside_dhaka_charge': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': '0',
                'step': '0.01',
            }),
            'outside_dhaka_charge': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': '0',
                'step': '0.01',
            }),
        }

    def clean_inside_dhaka_charge(self):
        charge = self.cleaned_data['inside_dhaka_charge']
        if charge < 0:
            raise forms.ValidationError("ডেলিভারি চার্জ ঋণাত্মক হতে পারে না।")
        return charge

    def clean_outside_dhaka_charge(self):
        charge = self.cleaned_data['outside_dhaka_charge']
        if charge < 0:
            raise forms.ValidationError("ডেলিভারি চার্জ ঋণাত্মক হতে পারে না।")
        return charge


class OrderStatusUpdateForm(forms.ModelForm):
    COURIER_CHOICES = [
        ('', '— Select Courier Service —'),
        ('Steadfast Courier', 'Steadfast Courier'),
        ('Pathao Courier', 'Pathao Courier'),
        ('RedX Delivery', 'RedX Delivery'),
        ('Paperfly', 'Paperfly'),
        ('eCourier', 'eCourier'),
        ('Sundarban Courier', 'Sundarban Courier'),
        ('SA Paribahan', 'SA Paribahan'),
        ('In-house Delivery', 'In-house Delivery (নিজেদের ডেলিভারি)'),
        ('Other', 'Other / অন্যান্য'),
    ]

    courier_select = forms.ChoiceField(
        choices=COURIER_CHOICES,
        required=False,
        widget=forms.Select(attrs={'class': 'form-select'})
    )

    class Meta:
        from .models import Order
        model = Order
        fields = [
            'status', 'payment_status', 'courier_name',
            'tracking_number', 'estimated_delivery_date',
            'cancel_reason', 'cancel_note'
        ]
        widgets = {
            'status': forms.Select(attrs={'class': 'form-select fw-bold'}),
            'payment_status': forms.Select(attrs={'class': 'form-select'}),
            'courier_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. Steadfast / Pathao'}),
            'tracking_number': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. ST123456789BD'}),
            'estimated_delivery_date': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'cancel_reason': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Reason if cancelled'}),
            'cancel_note': forms.Textarea(attrs={'class': 'form-control', 'rows': 2, 'placeholder': 'Optional internal note'}),
        }


class AdminOrderEditForm(forms.ModelForm):
    class Meta:
        from .models import Order
        model = Order
        fields = [
            'full_name', 'phone_number', 'email', 'district', 'thana',
            'shipping_address', 'payment_method', 'payment_status',
            'delivery_charge', 'discount_amount', 'courier_name',
            'tracking_number', 'estimated_delivery_date', 'cancel_reason', 'cancel_note',
        ]
