from django.contrib import admin
from .models import (
    VendorStore,
    SubscriptionPlan,
    SellerSubscription,
    CommissionSetting,
    CategoryCommission,
    SellerCommissionOverride,
    SellerOrderCommission,
    SellerWithdrawalRequest,
)


@admin.register(VendorStore)
class VendorStoreAdmin(admin.ModelAdmin):
    list_display = ('name', 'owner', 'free_delivery_enabled', 'created_at')
    search_fields = ('name', 'owner__username', 'owner__phone_number')
    prepopulated_fields = {'slug': ('name',)}


@admin.register(SubscriptionPlan)
class SubscriptionPlanAdmin(admin.ModelAdmin):
    list_display = ('name', 'price', 'billing_cycle', 'duration_days', 'product_limit', 'commission_rate', 'is_active', 'order')
    list_filter = ('billing_cycle', 'is_active', 'is_featured')
    search_fields = ('name',)
    prepopulated_fields = {'slug': ('name',)}


@admin.register(SellerSubscription)
class SellerSubscriptionAdmin(admin.ModelAdmin):
    list_display = ('seller', 'plan', 'status', 'start_date', 'end_date', 'effective_product_limit')
    list_filter = ('status', 'plan')
    search_fields = ('seller__username', 'seller__email', 'seller__phone_number')


@admin.register(CommissionSetting)
class CommissionSettingAdmin(admin.ModelAdmin):
    list_display = ('default_type', 'default_rate', 'min_withdrawal_usd', 'min_withdrawal_bdt', 'updated_at')


@admin.register(CategoryCommission)
class CategoryCommissionAdmin(admin.ModelAdmin):
    list_display = ('category', 'commission_type', 'rate', 'is_active')
    list_filter = ('commission_type', 'is_active')


@admin.register(SellerCommissionOverride)
class SellerCommissionOverrideAdmin(admin.ModelAdmin):
    list_display = ('seller', 'commission_type', 'rate', 'is_active')
    list_filter = ('commission_type', 'is_active')
    search_fields = ('seller__username',)


@admin.register(SellerOrderCommission)
class SellerOrderCommissionAdmin(admin.ModelAdmin):
    list_display = ('order', 'seller', 'total_item_amount', 'applied_rate', 'admin_commission_amount', 'seller_earning_amount', 'is_settled', 'created_at')
    list_filter = ('commission_source', 'is_settled', 'created_at')
    search_fields = ('order__order_id', 'seller__username')


@admin.register(SellerWithdrawalRequest)
class SellerWithdrawalRequestAdmin(admin.ModelAdmin):
    list_display = ('id', 'seller', 'amount', 'currency', 'payout_method', 'status', 'transaction_reference', 'requested_at', 'processed_at')
    list_filter = ('status', 'payout_method', 'currency')
    search_fields = ('seller__username', 'transaction_reference')
