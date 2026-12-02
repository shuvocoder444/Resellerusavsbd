from django.contrib import admin
from .models import Cart, CartItem, Coupon, Order, OrderItem, OrderReturn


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


admin.site.register(Cart)
admin.site.register(CartItem)
