from django.urls import path

from apps.orders import views as order_views
from . import views

urlpatterns = [
    path('login/', views.UserLoginView.as_view(), name='login'),
    path('logout/', views.UserLogoutView.as_view(), name='logout'),
    path('password-reset/', views.PasswordResetRequestView.as_view(), name='password_reset'),
    path('password-reset/done/', views.PasswordResetDoneView.as_view(), name='password_reset_done'),
    path('reset/<uidb64>/<token>/', views.PasswordResetConfirmView.as_view(), name='password_reset_confirm'),
    path('register/', views.RegisterView.as_view(), name='register'),
    path('otp/send/', views.send_checkout_otp, name='send_checkout_otp'),
    path('otp/verify/', views.verify_checkout_otp, name='verify_checkout_otp'),
    # path('register/customer/', views.CustomerRegisterView.as_view(), name='register_customer'),
    # path('register/vendor/', views.VendorRegisterView.as_view(), name='register_vendor'),
    path('dashboard-redirect/', views.dashboard_redirect_view, name='dashboard_redirect'),




    path('register/otp/<str:role>/', views.RequestRegistrationOTPView.as_view(), name='request_otp'),
    path('register/verify-otp/', views.VerifyRegistrationOTPView.as_view(), name='verify_otp'),
    path('register/verify-email/', views.VerifyEmailView.as_view(), name='verify_email'),
    path('register/customer/', views.CustomerRegisterView.as_view(), name='register_customer'),
    path('register/vendor/', views.VendorRegisterView.as_view(), name='register_vendor'),
    path('logout/', views.UserLogoutView.as_view(), name='logout'),



    # --- Admin Dashboard & User Management URLs ---
    path('admin/profile/', views.AdminProfileView.as_view(), name='admin_profile'),
    path('dashboard/admin/', views.AdminDashboardView.as_view(), name='admin_dashboard'),
    path('dashboard/admin/vendors/<int:vendor_id>/<str:action>/', views.VendorApprovalView.as_view(), name='vendor_approval'),
    path('dashboard/admin/vendors/kyc/', views.AdminVendorKYCListView.as_view(), name='admin_vendor_kyc'),
    path('dashboard/admin/users/', views.AdminUserListView.as_view(), name='admin_user_list'),
    path('dashboard/admin/vendors/', views.AdminUserListView.as_view(view_mode='vendors'), name='admin_vendor_list'),
    path('dashboard/admin/customers/', views.AdminUserListView.as_view(view_mode='customers'), name='admin_customer_list'),
    path('dashboard/admin/users/create/', views.AdminUserCreateView.as_view(), name='admin_user_create'),
    path('dashboard/admin/users/<int:pk>/details/', views.AdminUserDetailView.as_view(), name='admin_user_detail'),
    path('dashboard/admin/users/<int:pk>/edit/', views.AdminUserEditView.as_view(), name='admin_user_edit'),
    path('dashboard/admin/users/<int:pk>/delete/', views.AdminUserDeleteView.as_view(), name='admin_user_delete'),
    path('vendor/pending/', views.VendorPendingView.as_view(), name='vendor_pending'),
    path('dashboard/vendor/', views.VendorDashboardView.as_view(), name='vendor_dashboard'),
    path('dashboard/customer/', views.CustomerDashboardView.as_view(), name='customer_dashboard'),

    # --- Customer specific URLs ---
    path('customer/orders/', order_views.CustomerOrderListView.as_view(), name='customer_orders'),
    path('customer/orders/<int:pk>/', order_views.CustomerOrderDetailView.as_view(), name='customer_order_detail'),
    path('customer/wishlist/', views.CustomerWishlistView.as_view(), name='customer_wishlist'),
    path('customer/reviews/', views.CustomerReviewsView.as_view(), name='customer_reviews'),
    path('customer/returns/', views.CustomerReturnsView.as_view(), name='customer_returns'),
    path('customer/profile/', views.CustomerProfileView.as_view(), name='customer_profile'),
    path('customer/addresses/', views.CustomerAddressesView.as_view(), name='customer_addresses'),

    # --- Vendor specific URLs ---
    path('vendor/profile/', views.VendorProfileView.as_view(), name='vendor_profile'),
    path('vendor/customers/', views.VendorCustomerListView.as_view(), name='vendor_customers'),
    path('vendor/customers/<int:customer_id>/', views.VendorCustomerDetailView.as_view(), name='vendor_customer_detail'),
    path('vendor/orders/', order_views.VendorOrdersListView.as_view(), name='vendor_orders'),
    path('vendor/orders/<int:pk>/', order_views.VendorOrderDetailView.as_view(), name='vendor_order_detail'),

    # --- Add this if you have a pending approval page ---
    # path('pending-approval/', views.PendingApprovalView.as_view(), name='pending_approval'),
]
