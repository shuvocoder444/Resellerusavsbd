from django.conf import settings
from django.db import models
from django.utils import timezone


class PaymentChannel(models.TextChoices):
    CASH = 'cash', 'Cash'
    BANK = 'bank', 'Bank'
    STRIPE = 'stripe', 'Stripe'
    MFS = 'mfs', 'MFS'
    OTHER = 'other', 'Other'


class DepositCategory(models.Model):
    name = models.CharField(max_length=120, unique=True)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']
        verbose_name = 'Deposit Category'
        verbose_name_plural = 'Deposit Categories'

    def __str__(self):
        return self.name

    @classmethod
    def seed_defaults(cls):
        defaults = [
            ('Owner Capital', 'Capital injected by the business owner.'),
            ('Bank Interest', 'Interest earned from bank accounts.'),
            ('Investor Deposit', 'Funds deposited by investors.'),
            ('Other Income', 'Any other non-order income.'),
        ]
        for name, description in defaults:
            cls.objects.get_or_create(name=name, defaults={'description': description})


class CashDeposit(models.Model):
    category = models.ForeignKey(
        DepositCategory,
        on_delete=models.PROTECT,
        related_name='deposits',
    )
    title = models.CharField(max_length=180)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    payment_channel = models.CharField(
        max_length=20, choices=PaymentChannel.choices, default=PaymentChannel.BANK,
    )
    reference_no = models.CharField(max_length=120, blank=True)
    note = models.TextField(blank=True)
    deposit_date = models.DateField(default=timezone.localdate)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='cash_deposits_created',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-deposit_date', '-id']
        verbose_name = 'Cash Deposit'
        verbose_name_plural = 'Cash Deposits'

    def __str__(self):
        return f'{self.title} (+${self.amount})'


class OwnerWithdrawal(models.Model):
    title = models.CharField(max_length=180)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    payment_channel = models.CharField(
        max_length=20, choices=PaymentChannel.choices, default=PaymentChannel.BANK,
    )
    reference_no = models.CharField(max_length=120, blank=True)
    note = models.TextField(blank=True)
    withdrawal_date = models.DateField(default=timezone.localdate)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='owner_withdrawals_created',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-withdrawal_date', '-id']
        verbose_name = 'Owner Withdrawal'
        verbose_name_plural = 'Owner Withdrawals'

    def __str__(self):
        return f'{self.title} (-${self.amount})'


class OperatingExpense(models.Model):
    class ExpenseCategory(models.TextChoices):
        COURIER_SHIPPING = 'courier_shipping', 'Courier / Shipping'
        SALARY = 'salary', 'Salary'
        RENT_OFFICE = 'rent_office', 'Office Rent'
        MARKETING = 'marketing', 'Marketing'
        PACKAGING = 'packaging', 'Packaging'
        SOFTWARE_SERVER = 'software_server', 'Software / Server'
        UTILITIES = 'utilities', 'Utilities'
        OTHER = 'other', 'Other'

    title = models.CharField(max_length=180)
    expense_category = models.CharField(
        max_length=30,
        choices=ExpenseCategory.choices,
        default=ExpenseCategory.OTHER,
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    payment_channel = models.CharField(
        max_length=20, choices=PaymentChannel.choices, default=PaymentChannel.BANK,
    )
    reference_no = models.CharField(max_length=120, blank=True)
    note = models.TextField(blank=True)
    expense_date = models.DateField(default=timezone.localdate)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='operating_expenses_created',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-expense_date', '-id']
        verbose_name = 'Operating Expense'
        verbose_name_plural = 'Operating Expenses'

    def __str__(self):
        return f'{self.title} (-${self.amount})'
