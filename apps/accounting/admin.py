from django.contrib import admin

from .models import CashDeposit, DepositCategory, OperatingExpense, OwnerWithdrawal


@admin.register(DepositCategory)
class DepositCategoryAdmin(admin.ModelAdmin):
    list_display = ['name', 'is_active', 'created_at']


@admin.register(CashDeposit)
class CashDepositAdmin(admin.ModelAdmin):
    list_display = ['title', 'category', 'amount', 'payment_channel', 'deposit_date']


@admin.register(OwnerWithdrawal)
class OwnerWithdrawalAdmin(admin.ModelAdmin):
    list_display = ['title', 'amount', 'payment_channel', 'withdrawal_date']


@admin.register(OperatingExpense)
class OperatingExpenseAdmin(admin.ModelAdmin):
    list_display = ['title', 'expense_category', 'amount', 'payment_channel', 'expense_date']
