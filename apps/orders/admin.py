from django.contrib import admin
from .models import (Cart, CartItem, Coupon, Order, OrderItem, OrderReturn,
                     OrderTrackingEvent, SteadfastConfig, SteadfastPickupRequest)


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = ['product', 'quantity', 'price']


@admin.register(Coupon)
class CouponAdmin(admin.ModelAdmin):
    list_display = ['code', 'seller', 'discount_type', 'discount_value', 'min_purchase_amount', 'used_count', 'usage_limit', 'is_active', 'end_date']
    list_filter = ['discount_type', 'is_active', 'start_date', 'end_date', 'seller']
    search_fields = ['code', 'seller__username', 'seller__email']
    list_editable = ['is_active']


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ['order_id', 'user', 'phone_number', 'status', 'subtotal', 'delivery_charge', 'discount_amount', 'total_amount', 'coupon_code', 'created_at']
    list_filter = ['status', 'created_at']
    list_editable = ['status']
    search_fields = ['order_id', 'phone_number', 'full_name', 'email']
    inlines = [OrderItemInline]


@admin.register(OrderItem)
class OrderItemAdmin(admin.ModelAdmin):
    list_display = ['order', 'product', 'quantity', 'price']
    list_filter = ['order__status']


@admin.register(OrderReturn)
class OrderReturnAdmin(admin.ModelAdmin):
    list_display = ['id', 'order', 'user', 'reason', 'refund_method', 'refund_account', 'status', 'created_at']
    list_filter = ['status', 'reason', 'refund_method', 'created_at']
    list_editable = ['status']
    search_fields = ['order__order_id', 'user__username', 'refund_account', 'details']


@admin.register(SteadfastPickupRequest)
class SteadfastPickupRequestAdmin(admin.ModelAdmin):
    list_display = ['id', 'steadfast_request_id', 'status', 'estimated_quantity', 'contact_number', 'created_by', 'created_at']
    list_filter = ['status', 'created_at']
    search_fields = ['steadfast_request_id', 'address', 'contact_number']
    readonly_fields = [field.name for field in SteadfastPickupRequest._meta.fields]


admin.site.register(Cart)
admin.site.register(CartItem)


@admin.register(SteadfastConfig)
class SteadfastConfigAdmin(admin.ModelAdmin):
    list_display = ['id', 'pickup_address_id', 'police_station_id', 'balance_checked_at', 'updated_at']
    readonly_fields = [field.name for field in SteadfastConfig._meta.fields]


@admin.register(OrderTrackingEvent)
class OrderTrackingEventAdmin(admin.ModelAdmin):
    list_display = ['order', 'stage', 'title', 'location', 'show_to_customer', 'notify_customer', 'email_sent_at', 'created_at']
    list_filter = ['stage', 'show_to_customer', 'notify_customer']
    search_fields = ['order__order_id', 'title', 'message', 'tracking_code']
    readonly_fields = ['created_at', 'email_sent_at', 'notification_error']
