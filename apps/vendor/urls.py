from django.urls import path
from . import views

urlpatterns = [
    # --- Admin: Subscription Plans ---
    path('dashboard/admin/subscriptions/plans/', views.AdminSubscriptionPlanListView.as_view(), name='admin_subscription_plans'),
    path('dashboard/admin/subscriptions/plans/create/', views.AdminSubscriptionPlanCreateView.as_view(), name='admin_subscription_plan_create'),
    path('dashboard/admin/subscriptions/plans/<int:pk>/edit/', views.AdminSubscriptionPlanUpdateView.as_view(), name='admin_subscription_plan_edit'),
    path('dashboard/admin/subscriptions/plans/<int:pk>/delete/', views.AdminSubscriptionPlanDeleteView.as_view(), name='admin_subscription_plan_delete'),

    # --- Admin: Seller Subscriptions ---
    path('dashboard/admin/subscriptions/sellers/', views.AdminSellerSubscriptionListView.as_view(), name='admin_seller_subscriptions'),
    path('dashboard/admin/subscriptions/sellers/assign/', views.AdminSellerSubscriptionAssignView.as_view(), name='admin_seller_subscription_assign'),
    path('dashboard/admin/subscriptions/sellers/<int:seller_id>/assign/', views.AdminSellerSubscriptionAssignView.as_view(), name='admin_seller_subscription_assign_seller'),

    # --- Admin: Commission Settings & Report ---
    path('dashboard/admin/commission/settings/', views.AdminCommissionSettingsView.as_view(), name='admin_commission_settings'),
    path('dashboard/admin/commission/category/<int:pk>/delete/', views.AdminCategoryCommissionDeleteView.as_view(), name='admin_category_commission_delete'),
    path('dashboard/admin/commission/seller-override/<int:pk>/delete/', views.AdminSellerCommissionOverrideDeleteView.as_view(), name='admin_seller_commission_override_delete'),
    path('dashboard/admin/commission/reports/', views.AdminCommissionReportView.as_view(), name='admin_commission_report'),

    # --- Admin: Seller Withdrawal Requests ---
    path('dashboard/admin/withdrawals/', views.AdminWithdrawalListView.as_view(), name='admin_withdrawals'),
    path('vendor/dashboard/admin/withdrawals/', views.AdminWithdrawalListView.as_view(), name='admin_withdrawals'),
    path('dashboard/admin/withdrawals/<int:pk>/action/', views.AdminWithdrawalActionView.as_view(), name='admin_withdrawal_action'),
    path('vendor/dashboard/admin/withdrawals/<int:pk>/action/', views.AdminWithdrawalActionView.as_view(), name='admin_withdrawal_action'),

    # --- Seller / Vendor: Subscription & Earnings ---
    path('dashboard/vendor/subscription/', views.VendorSubscriptionView.as_view(), name='vendor_subscription'),
    path('vendor/dashboard/vendor/subscription/', views.VendorSubscriptionView.as_view(), name='vendor_subscription'),
    path('dashboard/vendor/earnings/', views.VendorEarningsView.as_view(), name='vendor_earnings'),
    path('vendor/dashboard/vendor/earnings/', views.VendorEarningsView.as_view(), name='vendor_earnings'),
]
