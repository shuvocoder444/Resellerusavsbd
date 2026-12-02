from django.contrib import admin

# Register your models here.
from django.contrib.auth.admin import UserAdmin

from apps.vendor.models import VendorStore

from .models import Account


@admin.register(Account)
class CustomUserAdmin(UserAdmin):
    list_display = ('username', 'email', 'role', 'vendor_status', 'is_paimart_verified', 'phone_number', 'is_staff', 'is_superuser', 'is_active')
    list_filter = ('role', 'vendor_status', 'is_paimart_verified', 'is_staff', 'is_superuser', 'is_active')
    search_fields = ('username', 'email', 'phone_number')
    ordering = ('-id',)

    # Custom fieldsets to show role in admin user edit page
    fieldsets = UserAdmin.fieldsets + (
        ('Extra Info & Role', {'fields': ('role', 'phone_number', 'vendor_status', 'is_paimart_verified')}),
    )
    add_fieldsets = UserAdmin.add_fieldsets + (
        ('Extra Info & Role', {'fields': ('role', 'phone_number', 'vendor_status', 'is_paimart_verified')}),
    )

    def save_model(self, request, obj, form, change):
        if obj.role == Account.Role.SUPER_ADMIN:
            obj.is_superuser = True
            obj.is_staff = True
        elif obj.role == Account.Role.ADMIN:
            obj.is_staff = True
            if not change:
                obj.is_superuser = False
        super().save_model(request, obj, form, change)


from .models import Account, CustomerAddress, PhoneOTP


@admin.register(CustomerAddress)
class CustomerAddressAdmin(admin.ModelAdmin):
    list_display = ('full_name', 'user', 'phone_number', 'district', 'thana', 'address_type', 'is_default_shipping', 'is_default_billing', 'created_at')
    list_filter = ('district', 'address_type', 'is_default_shipping', 'is_default_billing')
    search_fields = ('full_name', 'phone_number', 'district', 'thana', 'address', 'user__username')


@admin.register(PhoneOTP)
class PhoneOTPAdmin(admin.ModelAdmin):
    list_display = ('phone', 'otp', 'is_verified', 'created_at')
    search_fields = ('phone', 'otp')
