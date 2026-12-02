from django import forms
from apps.accounts.models import Account
from apps.products.models import Category
from .models import (
    SubscriptionPlan,
    SellerSubscription,
    CommissionSetting,
    CategoryCommission,
    SellerCommissionOverride
)


class SubscriptionPlanForm(forms.ModelForm):
    class Meta:
        model = SubscriptionPlan
        fields = [
            'name', 'badge_text', 'price', 'billing_cycle', 'duration_days',
            'product_limit', 'commission_rate', 'description', 'features',
            'is_featured', 'is_active', 'order'
        ]
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'যেমন: Silver / Gold / Premium'}),
            'badge_text': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'যেমন: Popular / Best Value'}),
            'price': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
            'billing_cycle': forms.Select(attrs={'class': 'form-select'}),
            'duration_days': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'যেমন: 30 দিন (০ দিলে আজীবন)'}),
            'product_limit': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'যেমন: 50 টি (০ দিলে আনলিমিটেড)'}),
            'commission_rate': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'placeholder': 'যেমন: 8.00 (%)'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 2, 'placeholder': 'প্ল্যানের সংক্ষিপ্ত হাইলাইটস'}),
            'features': forms.Textarea(attrs={'class': 'form-control', 'rows': 4, 'placeholder': 'প্রতি লাইনে একটি করে সুবিধা লিখুন'}),
            'is_featured': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'order': forms.NumberInput(attrs={'class': 'form-control'}),
        }


class SellerSubscriptionAssignForm(forms.ModelForm):
    class Meta:
        model = SellerSubscription
        fields = ['seller', 'plan', 'status', 'start_date', 'end_date', 'custom_product_limit', 'admin_notes']
        widgets = {
            'seller': forms.Select(attrs={'class': 'form-select select2'}),
            'plan': forms.Select(attrs={'class': 'form-select'}),
            'status': forms.Select(attrs={'class': 'form-select'}),
            'start_date': forms.DateTimeInput(attrs={'class': 'form-control', 'type': 'datetime-local'}),
            'end_date': forms.DateTimeInput(attrs={'class': 'form-control', 'type': 'datetime-local'}),
            'custom_product_limit': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'খালি রাখলে প্ল্যানের ডিফল্ট লিমিট কার্যকর হবে'}),
            'admin_notes': forms.Textarea(attrs={'class': 'form-control', 'rows': 2, 'placeholder': 'অ্যাডমিন রিমার্কস বা নোট'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # শুধু সেলার ইউজারদের ফিল্টার করুন
        self.fields['seller'].queryset = Account.objects.filter(
            role__in=[Account.Role.SELLER, Account.Role.BD_VENDOR, Account.Role.USA_VENDOR, 'VENDOR', 'seller', 'vendor']
        ).order_by('username')
        self.fields['plan'].queryset = SubscriptionPlan.objects.filter(is_active=True).order_by('order', 'price')


class GlobalCommissionSettingForm(forms.ModelForm):
    class Meta:
        model = CommissionSetting
        fields = ['default_type', 'default_rate']
        widgets = {
            'default_type': forms.Select(attrs={'class': 'form-select'}),
            'default_rate': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
        }


class CategoryCommissionForm(forms.ModelForm):
    class Meta:
        model = CategoryCommission
        fields = ['category', 'commission_type', 'rate', 'is_active']
        widgets = {
            'category': forms.Select(attrs={'class': 'form-select select2'}),
            'commission_type': forms.Select(attrs={'class': 'form-select'}),
            'rate': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['category'].queryset = Category.objects.filter(is_active=True).order_by('name')


class SellerCommissionOverrideForm(forms.ModelForm):
    class Meta:
        model = SellerCommissionOverride
        fields = ['seller', 'commission_type', 'rate', 'note', 'is_active']
        widgets = {
            'seller': forms.Select(attrs={'class': 'form-select select2'}),
            'commission_type': forms.Select(attrs={'class': 'form-select'}),
            'rate': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
            'note': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'যেমন: বিশেষ এগ্রিমেন্ট'}),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['seller'].queryset = Account.objects.filter(
            role__in=[Account.Role.SELLER, Account.Role.BD_VENDOR, Account.Role.USA_VENDOR, 'VENDOR', 'seller', 'vendor']
        ).order_by('username')
