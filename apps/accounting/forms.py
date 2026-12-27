from django import forms

from .models import CashDeposit, DepositCategory, OperatingExpense, OwnerWithdrawal

DATE_INPUT = forms.DateInput(attrs={'type': 'date', 'class': 'form-control'})
TEXT_INPUT = {'class': 'form-control'}
SELECT_INPUT = {'class': 'form-select'}


class CashDepositForm(forms.ModelForm):
    class Meta:
        model = CashDeposit
        fields = ['category', 'title', 'amount', 'payment_channel', 'reference_no', 'deposit_date', 'note']
        widgets = {
            'category': forms.Select(attrs=SELECT_INPUT),
            'title': forms.TextInput(attrs=TEXT_INPUT),
            'amount': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': '0.01'}),
            'payment_channel': forms.Select(attrs=SELECT_INPUT),
            'reference_no': forms.TextInput(attrs=TEXT_INPUT),
            'deposit_date': DATE_INPUT,
            'note': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['category'].queryset = DepositCategory.objects.filter(is_active=True)
        if not self.initial.get('deposit_date'):
            from django.utils import timezone
            self.initial['deposit_date'] = timezone.localdate()


class OwnerWithdrawalForm(forms.ModelForm):
    class Meta:
        model = OwnerWithdrawal
        fields = ['title', 'amount', 'payment_channel', 'reference_no', 'withdrawal_date', 'note']
        widgets = {
            'title': forms.TextInput(attrs=TEXT_INPUT),
            'amount': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': '0.01'}),
            'payment_channel': forms.Select(attrs=SELECT_INPUT),
            'reference_no': forms.TextInput(attrs=TEXT_INPUT),
            'withdrawal_date': DATE_INPUT,
            'note': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.initial.get('withdrawal_date'):
            from django.utils import timezone
            self.initial['withdrawal_date'] = timezone.localdate()


class OperatingExpenseForm(forms.ModelForm):
    class Meta:
        model = OperatingExpense
        fields = ['title', 'expense_category', 'amount', 'payment_channel', 'reference_no', 'expense_date', 'note']
        widgets = {
            'title': forms.TextInput(attrs=TEXT_INPUT),
            'expense_category': forms.Select(attrs=SELECT_INPUT),
            'amount': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': '0.01'}),
            'payment_channel': forms.Select(attrs=SELECT_INPUT),
            'reference_no': forms.TextInput(attrs=TEXT_INPUT),
            'expense_date': DATE_INPUT,
            'note': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.initial.get('expense_date'):
            from django.utils import timezone
            self.initial['expense_date'] = timezone.localdate()


class DepositCategoryForm(forms.ModelForm):
    class Meta:
        model = DepositCategory
        fields = ['name', 'description', 'is_active']
        widgets = {
            'name': forms.TextInput(attrs=TEXT_INPUT),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }
