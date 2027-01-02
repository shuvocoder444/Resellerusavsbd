from django.urls import path

from . import stripe_payments, views

urlpatterns = [
    # Cart & Checkout
    path('cart/', views.cart_view, name='cart'),
    path('cart/add/<int:product_id>/', views.add_to_cart, name='add_to_cart'),
    path('cart/remove/<int:item_id>/', views.remove_from_cart, name='remove_from_cart'),
    path('cart/update/<int:item_id>/', views.update_cart_quantity, name='update_cart_quantity'),
    path('cart/drawer/', views.cart_drawer_api, name='cart_drawer_api'),
    path('checkout/', views.checkout_view, name='checkout'),
    path('stripe/success/', stripe_payments.stripe_success, name='stripe_success'),
    path('stripe/cancel/', stripe_payments.stripe_cancel, name='stripe_cancel'),
    path('stripe/webhook/', stripe_payments.stripe_webhook, name='stripe_webhook'),

    # Coupon AJAX & Cart Summary APIs
    path('api/coupon/apply/', views.apply_coupon_view, name='apply_coupon'),
    path('api/coupon/remove/', views.remove_coupon_view, name='remove_coupon'),
    path('api/cart/summary/', views.cart_summary_api, name='cart_summary_api'),
    path('api/shipping-quote/', views.shipping_quote_api, name='shipping_quote_api'),

    # Location APIs
    path('api/thanas/', views.get_thanas, name='get_thanas'),
    path('api/locations/', views.get_locations_data, name='get_locations_data'),
    path('api/delivery-location/', views.delivery_location, name='delivery_location'),
    path('api/detect-location/', views.detect_visitor_location, name='detect_visitor_location'),

    # Customer Orders
    path('track/', views.PublicOrderTrackingLookupView.as_view(), name='public_order_tracking_lookup'),
    path('track/<uuid:token>/', views.PublicOrderTrackingView.as_view(), name='public_order_tracking'),
    path('orders/', views.CustomerOrderListView.as_view(), name='customer_orders'),
    path('orders/<int:pk>/', views.CustomerOrderDetailView.as_view(), name='customer_order_detail'),
    path('orders/<int:pk>/cancel/', views.CustomerOrderCancelView.as_view(), name='customer_order_cancel'),
    path('orders/<int:pk>/reorder/', views.CustomerOrderReorderView.as_view(), name='customer_order_reorder'),
    path('orders/<int:pk>/return/', views.CustomerOrderReturnView.as_view(), name='customer_order_return'),
    path('orders/<int:pk>/invoice/', views.CustomerOrderInvoiceView.as_view(), name='customer_order_invoice'),

    # Seller & Admin: Coupons & Delivery Settings Dashboard
    path('dashboard/coupons/', views.CouponListView.as_view(), name='coupon_list'),
    path('dashboard/coupons/create/', views.CouponCreateView.as_view(), name='coupon_create'),
    path('dashboard/coupons/<int:pk>/edit/', views.CouponUpdateView.as_view(), name='coupon_update'),
    path('dashboard/coupons/<int:pk>/delete/', views.CouponDeleteView.as_view(), name='coupon_delete'),
    path('dashboard/coupons/<int:pk>/toggle/', views.CouponToggleActiveView.as_view(), name='coupon_toggle_active'),
    path('dashboard/delivery-settings/', views.SellerDeliverySettingsView.as_view(), name='seller_delivery_settings'),
    path('dashboard/admin/delivery-settings/', views.AdminDeliverySettingsView.as_view(), name='admin_delivery_settings'),
    path('dashboard/admin/usa-zone-rates/', views.AdminUSAZoneRatesView.as_view(), name='usa_zone_rates'),
    path('dashboard/admin/unit-converter/', views.AdminUnitConverterView.as_view(), name='admin_unit_converter'),

    # Admin Order Management & Tracking
    path('dashboard/admin/orders/', views.AdminOrderListView.as_view(), name='admin_order_list'),
    path('dashboard/admin/tracking-settings/', views.OrderTrackingDisplaySettingsView.as_view(), name='order_tracking_settings'),
    path('dashboard/admin/orders/<int:pk>/', views.AdminOrderDetailView.as_view(), name='admin_order_detail'),
    path('dashboard/admin/orders/<int:pk>/delete/', views.AdminOrderDeleteView.as_view(), name='admin_order_delete'),
    path('dashboard/admin/orders/<int:pk>/steadfast-pickup/', views.OrderSteadfastPickupRequestView.as_view(), name='order_steadfast_pickup'),
    path('dashboard/admin/steadfast/pickup/', views.SteadfastPickupRequestView.as_view(), name='steadfast_pickup_request'),
    path('dashboard/admin/steadfast/', views.SteadfastDashboardView.as_view(), name='steadfast_dashboard'),
    path('dashboard/admin/steadfast/balance/', views.SteadfastBalanceView.as_view(), name='steadfast_balance'),
    path('dashboard/admin/steadfast/orders/<int:pk>/sync/', views.SteadfastOrderStatusSyncView.as_view(), name='steadfast_order_status_sync'),

    # Vendor Order Management & Tracking
    path('dashboard/vendor/orders/', views.VendorOrdersListView.as_view(), name='vendor_orders'),
    path('dashboard/vendor/orders/<int:pk>/', views.VendorOrderDetailView.as_view(), name='vendor_order_detail'),

    # Per-order multi-leg logistics timeline and customer notices
    path('dashboard/orders/<int:pk>/tracking-events/add/', views.OrderTrackingEventCreateView.as_view(), name='order_tracking_event_add'),

    # Universal Order Status & Tracking Controller
    path('dashboard/orders/<int:pk>/update-status/', views.OrderStatusUpdateView.as_view(), name='update_order_status'),
]
