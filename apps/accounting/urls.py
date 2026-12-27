from django.urls import path

from . import views

urlpatterns = [
    path('accounting/overview/', views.CashOverviewView.as_view(), name='accounting_overview'),
    path('accounting/deposits/', views.CashDepositListCreateView.as_view(), name='accounting_deposits'),
    path('accounting/withdrawals/', views.OwnerWithdrawalListCreateView.as_view(), name='accounting_withdrawals'),
    path('accounting/expenses/', views.OperatingExpenseListCreateView.as_view(), name='accounting_expenses'),
    path('accounting/deposit-categories/', views.DepositCategoryListCreateView.as_view(), name='accounting_deposit_categories'),
    path('accounting/history/', views.PaymentHistoryView.as_view(), name='accounting_history'),

    # Aliases under /dashboard/admin/accounting/
    path('dashboard/admin/accounting/overview/', views.CashOverviewView.as_view(), name='accounting_overview'),
    path('dashboard/admin/accounting/deposits/', views.CashDepositListCreateView.as_view(), name='accounting_deposits'),
    path('dashboard/admin/accounting/withdrawals/', views.OwnerWithdrawalListCreateView.as_view(), name='accounting_withdrawals'),
    path('dashboard/admin/accounting/expenses/', views.OperatingExpenseListCreateView.as_view(), name='accounting_expenses'),
    path('dashboard/admin/accounting/deposit-categories/', views.DepositCategoryListCreateView.as_view(), name='accounting_deposit_categories'),
    path('dashboard/admin/accounting/history/', views.PaymentHistoryView.as_view(), name='accounting_history'),
]
