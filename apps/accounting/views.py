from datetime import date, datetime, timedelta
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views.generic import TemplateView

from apps.accounts.views import AdminRoleRequiredMixin, VuxyVerticalLayoutMixin
from apps.orders.models import Order
from apps.vendor.models import SellerWithdrawalRequest

from .forms import (
    CashDepositForm,
    DepositCategoryForm,
    OperatingExpenseForm,
    OwnerWithdrawalForm,
)
from .models import CashDeposit, DepositCategory, OperatingExpense, OwnerWithdrawal
from .services import ZERO, _collectable_orders, get_cash_overview, get_usd_bdt_rate


class AccountingBaseMixin(LoginRequiredMixin, AdminRoleRequiredMixin, VuxyVerticalLayoutMixin):
    active_menu = 'accounting_overview'


def _parse_date(value):
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except (ValueError, TypeError):
        return None


def _filter_date_range(qs, field, date_from, date_to):
    if date_from:
        qs = qs.filter(**{f'{field}__gte': date_from})
    if date_to:
        qs = qs.filter(**{f'{field}__lte': date_to})
    return qs


# ==============================================================================
# CASH & ACCOUNTS OVERVIEW
# ==============================================================================

class CashOverviewView(AccountingBaseMixin, TemplateView):
    template_name = 'accounting/overview.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        overview = get_cash_overview()
        context.update(overview)
        context.update({
            'title': 'Cash & Accounts / Overview',
            'active_menu': 'accounting_overview',
        })
        return context


# ==============================================================================
# CASH DEPOSITS (INFLOW)
# ==============================================================================

class CashDepositListCreateView(AccountingBaseMixin, TemplateView):
    template_name = 'accounting/deposits.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        date_from = _parse_date(self.request.GET.get('date_from'))
        date_to = _parse_date(self.request.GET.get('date_to'))
        qs = CashDeposit.objects.select_related('category', 'created_by')
        qs = _filter_date_range(qs, 'deposit_date', date_from, date_to)
        form = kwargs.get('form') or CashDepositForm()
        context.update({
            'title': 'Cash Deposits (Inflow)',
            'active_menu': 'accounting_deposits',
            'deposits': qs,
            'form': form,
            'date_from': date_from,
            'date_to': date_to,
            'total_amount': qs.aggregate(s=models_sum('amount'))['s'] or ZERO,
            'categories': DepositCategory.objects.filter(is_active=True),
        })
        return context

    def post(self, request, *args, **kwargs):
        action = request.POST.get('action', 'create')
        if action == 'delete':
            obj = get_object_or_404(CashDeposit, pk=request.POST.get('pk'))
            obj.delete()
            messages.success(request, 'Deposit deleted.')
            return redirect('accounting_deposits')

        form = CashDepositForm(request.POST)
        if form.is_valid():
            deposit = form.save(commit=False)
            deposit.created_by = request.user
            deposit.save()
            messages.success(request, f"Deposit '{deposit.title}' of ${deposit.amount} added.")
            return redirect('accounting_deposits')
        messages.error(request, 'Please fix the errors in the deposit form.')
        return self.render_to_response(self.get_context_data(form=form))


# ==============================================================================
# OWNER WITHDRAWALS (OUTFLOW / DRAWINGS)
# ==============================================================================

class OwnerWithdrawalListCreateView(AccountingBaseMixin, TemplateView):
    template_name = 'accounting/withdrawals.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        date_from = _parse_date(self.request.GET.get('date_from'))
        date_to = _parse_date(self.request.GET.get('date_to'))
        qs = OwnerWithdrawal.objects.select_related('created_by')
        qs = _filter_date_range(qs, 'withdrawal_date', date_from, date_to)
        form = kwargs.get('form') or OwnerWithdrawalForm()
        context.update({
            'title': 'Owner Withdrawals (Outflow)',
            'active_menu': 'accounting_withdrawals',
            'withdrawals': qs,
            'form': form,
            'date_from': date_from,
            'date_to': date_to,
            'total_amount': qs.aggregate(s=models_sum('amount'))['s'] or ZERO,
        })
        return context

    def post(self, request, *args, **kwargs):
        action = request.POST.get('action', 'create')
        if action == 'delete':
            obj = get_object_or_404(OwnerWithdrawal, pk=request.POST.get('pk'))
            obj.delete()
            messages.success(request, 'Owner withdrawal deleted.')
            return redirect('accounting_withdrawals')

        form = OwnerWithdrawalForm(request.POST)
        if form.is_valid():
            withdrawal = form.save(commit=False)
            withdrawal.created_by = request.user
            withdrawal.save()
            messages.success(request, f"Owner withdrawal '{withdrawal.title}' of ${withdrawal.amount} added.")
            return redirect('accounting_withdrawals')
        messages.error(request, 'Please fix the errors in the withdrawal form.')
        return self.render_to_response(self.get_context_data(form=form))


# ==============================================================================
# OPERATING EXPENSES (OUTFLOW)
# ==============================================================================

class OperatingExpenseListCreateView(AccountingBaseMixin, TemplateView):
    template_name = 'accounting/expenses.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        date_from = _parse_date(self.request.GET.get('date_from'))
        date_to = _parse_date(self.request.GET.get('date_to'))
        category = self.request.GET.get('category', '').strip()

        qs = OperatingExpense.objects.select_related('created_by')
        qs = _filter_date_range(qs, 'expense_date', date_from, date_to)
        if category:
            qs = qs.filter(expense_category=category)

        form = kwargs.get('form') or OperatingExpenseForm()
        context.update({
            'title': 'Operating Expenses (Outflow)',
            'active_menu': 'accounting_expenses',
            'expenses': qs,
            'form': form,
            'date_from': date_from,
            'date_to': date_to,
            'selected_category': category,
            'category_choices': OperatingExpense.ExpenseCategory.choices,
            'channel_choices': OperatingExpense._meta.get_field('payment_channel').choices,
            'total_amount': qs.aggregate(s=models_sum('amount'))['s'] or ZERO,
        })
        return context

    def post(self, request, *args, **kwargs):
        action = request.POST.get('action', 'create')
        if action == 'delete':
            obj = get_object_or_404(OperatingExpense, pk=request.POST.get('pk'))
            obj.delete()
            messages.success(request, 'Expense deleted.')
            return redirect('accounting_expenses')

        form = OperatingExpenseForm(request.POST)
        if form.is_valid():
            expense = form.save(commit=False)
            expense.created_by = request.user
            expense.save()
            messages.success(request, f"Expense '{expense.title}' of ${expense.amount} added.")
            return redirect('accounting_expenses')
        messages.error(request, 'Please fix the errors in the expense form.')
        return self.render_to_response(self.get_context_data(form=form))


# ==============================================================================
# DEPOSIT CATEGORIES
# ==============================================================================

class DepositCategoryListCreateView(AccountingBaseMixin, TemplateView):
    template_name = 'accounting/deposit_categories.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        form = kwargs.get('form') or DepositCategoryForm()
        context.update({
            'title': 'Deposit Categories',
            'active_menu': 'accounting_deposit_categories',
            'categories': DepositCategory.objects.all().order_by('name'),
            'form': form,
        })
        return context

    def post(self, request, *args, **kwargs):
        action = request.POST.get('action', 'create')
        if action == 'delete':
            obj = get_object_or_404(DepositCategory, pk=request.POST.get('pk'))
            if obj.deposits.exists():
                messages.error(request, 'This category has deposits and cannot be deleted. You can deactivate it instead.')
            else:
                obj.delete()
                messages.success(request, 'Deposit category deleted.')
            return redirect('accounting_deposit_categories')

        form = DepositCategoryForm(request.POST)
        if form.is_valid():
            category = form.save()
            messages.success(request, f"Deposit category '{category.name}' saved.")
            return redirect('accounting_deposit_categories')
        messages.error(request, 'Please fix the errors in the category form.')
        return self.render_to_response(self.get_context_data(form=form))


# ==============================================================================
# UNIFIED PAYMENT HISTORY / LEDGER
# ==============================================================================

class PaymentHistoryView(AccountingBaseMixin, TemplateView):
    template_name = 'accounting/history.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        date_from = _parse_date(self.request.GET.get('date_from'))
        date_to = _parse_date(self.request.GET.get('date_to'))
        entry_type = self.request.GET.get('type', '').strip()
        rate = get_usd_bdt_rate()

        entries = []

        if entry_type in ('', 'order'):
            for order in _collectable_orders().order_by('-created_at'):
                when = order.paid_at or order.created_at
                entries.append({
                    'date': timezone.localtime(when).date() if timezone.is_aware(when) else when.date(),
                    'type': 'order',
                    'type_label': 'Order Collection',
                    'title': f"Order #{order.order_id} - {order.customer_name}",
                    'reference': order.payment_method,
                    'direction': 'in',
                    'amount': order.total_amount,
                })

        if entry_type in ('', 'deposit'):
            for d in CashDeposit.objects.select_related('category'):
                entries.append({
                    'date': d.deposit_date,
                    'type': 'deposit',
                    'type_label': 'Cash Deposit',
                    'title': f'{d.title} ({d.category.name})',
                    'reference': d.reference_no or d.payment_channel,
                    'direction': 'in',
                    'amount': d.amount,
                })

        if entry_type in ('', 'payout'):
            for w in SellerWithdrawalRequest.objects.filter(
                status=SellerWithdrawalRequest.Status.PAID
            ).select_related('seller', 'store'):
                amount_usd = w.amount if w.currency == 'USD' else (w.amount / rate)
                when = w.processed_at or w.requested_at
                entries.append({
                    'date': timezone.localtime(when).date() if timezone.is_aware(when) else when.date(),
                    'type': 'payout',
                    'type_label': 'Seller Payout',
                    'title': f'Seller payout to {w.store.name if w.store else w.seller.username}',
                    'reference': w.transaction_reference or f'#{w.pk}',
                    'direction': 'out',
                    'amount': amount_usd,
                })

        if entry_type in ('', 'expense'):
            for e in OperatingExpense.objects.all():
                entries.append({
                    'date': e.expense_date,
                    'type': 'expense',
                    'type_label': 'Operating Expense',
                    'title': f'{e.title} ({e.get_expense_category_display()})',
                    'reference': e.reference_no or e.payment_channel,
                    'direction': 'out',
                    'amount': e.amount,
                })

        if entry_type in ('', 'owner_withdrawal'):
            for o in OwnerWithdrawal.objects.all():
                entries.append({
                    'date': o.withdrawal_date,
                    'type': 'owner_withdrawal',
                    'type_label': 'Owner Withdrawal',
                    'title': o.title,
                    'reference': o.reference_no or o.payment_channel,
                    'direction': 'out',
                    'amount': o.amount,
                })

        if date_from:
            entries = [e for e in entries if e['date'] >= date_from]
        if date_to:
            entries = [e for e in entries if e['date'] <= date_to]

        entries.sort(key=lambda e: (e['date'], e['type']), reverse=True)

        total_in = sum((e['amount'] for e in entries if e['direction'] == 'in'), ZERO)
        total_out = sum((e['amount'] for e in entries if e['direction'] == 'out'), ZERO)

        context.update({
            'title': 'All Payment History',
            'active_menu': 'accounting_history',
            'entries': entries,
            'date_from': date_from,
            'date_to': date_to,
            'selected_type': entry_type,
            'type_choices': [
                ('order', 'Order Collections'),
                ('deposit', 'Cash Deposits'),
                ('payout', 'Seller Payouts'),
                ('expense', 'Operating Expenses'),
                ('owner_withdrawal', 'Owner Withdrawals'),
            ],
            'total_in': total_in,
            'total_out': total_out,
            'net_total': total_in - total_out,
        })
        return context


def models_sum(field):
    from django.db.models import Sum
    return Sum(field)
