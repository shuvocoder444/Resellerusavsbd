from django.contrib import admin
from django.utils.html import format_html

from .models import Category, Color, DeliverySettings, Product, ProductImage, ProductVariant, Size


@admin.register(Size)
class SizeAdmin(admin.ModelAdmin):
    list_display = ('name', 'order')
    search_fields = ('name',)
    ordering = ('order', 'name')


@admin.register(Color)
class ColorAdmin(admin.ModelAdmin):
    list_display = ('name', 'hex_code', 'order')
    search_fields = ('name', 'hex_code')
    ordering = ('order', 'name')


@admin.register(DeliverySettings)
class DeliverySettingsAdmin(admin.ModelAdmin):
    list_display = ('inside_dhaka_charge', 'outside_dhaka_charge')

    def has_add_permission(self, request):
        return not DeliverySettings.objects.filter(pk=1).exists()

    def has_delete_permission(self, request, obj=None):
        return False

    def get_queryset(self, request):
        return super().get_queryset(request).filter(pk=1)


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'parent', 'is_active', 'created_at')
    list_filter = ('is_active', 'parent', 'created_at')
    search_fields = ('name', 'slug')
    prepopulated_fields = {'slug': ('name',)}
    list_per_page = 20


class ProductImageInline(admin.TabularInline):
    model = ProductImage
    extra = 1


class ProductVariantInline(admin.TabularInline):
    model = ProductVariant
    extra = 1


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = (
        'title', 'vendor', 'price', 'is_bsti_verified',
        'bsti_approval_status', 'is_paimart_verified',
        'view_bsti_document', 'status', 'is_active'
    )
    list_filter = (
        'is_bsti_verified', 'bsti_approval_status',
        'is_paimart_verified', 'status', 'is_active', 'category'
    )
    search_fields = ('title', 'sku', 'barcode', 'vendor__username', 'vendor__email')
    list_editable = ('is_bsti_verified', 'is_paimart_verified', 'bsti_approval_status')
    inlines = [ProductImageInline, ProductVariantInline]

    fieldsets = (
        ('Basic Information', {
            'fields': ('vendor', 'title', 'slug', 'category', 'collection', 'brand', 'sku', 'barcode', 'hs_code', 'image')
        }),
        ('Verification & Compliance (BSTI & DeshiDoor)', {
            'fields': (
                'is_bsti_verified', 'bsti_approval_status', 'bsti_document',
                'is_paimart_verified'
            ),
            'description': 'Review vendor BSTI certification documents and approve verification badges.'
        }),
        ('Product Banner (Single Page)', {
            'fields': ('detail_banner',),
            'description': 'Banner displayed directly below the pricing section on the product detail page.'
        }),
        ('Pricing & Inventory', {
            'fields': ('price', 'old_price', 'charge_tax', 'stock_qty', 'product_in_transit', 'is_in_stock')
        }),
        ('Shipping & Delivery', {
            'fields': (
                'shipping_type', 'delivery_charge_inside_dhaka', 'delivery_charge_outside_dhaka',
                'cash_on_delivery', 'online_payment', 'shipped_from', 'delivery_option',
                'actual_weight', 'weight_unit', 'carton_length', 'carton_width',
                'carton_height', 'dimension_unit'
            ),
            'description': 'প্রোডাক্টের আলাদা চার্জ দিতে চাইলে সংখ্যা লিখুন। গ্লোবাল চার্জ ব্যবহার করতে ফাঁকা রাখুন।'
        }),
        ('Descriptions & SEO', {
            'fields': ('short_description', 'description', 'meta_title', 'meta_description', 'meta_keywords')
        }),
        ('Status & Visibility', {
            'fields': ('status', 'is_active', 'is_featured')
        }),
    )

    def view_bsti_document(self, obj):
        if obj.bsti_document:
            return format_html('<a href="{}" target="_blank" class="button">View Doc</a>', obj.bsti_document.url)
        return "No Doc"
    view_bsti_document.short_description = "BSTI Doc"

    actions = ['approve_bsti_verification', 'approve_paimart_verification']

    @admin.action(description="Approve BSTI Verification for selected products")
    def approve_bsti_verification(self, request, queryset):
        queryset.update(is_bsti_verified=True, bsti_approval_status='approved')
        self.message_user(request, "Selected products have been BSTI approved.")

    @admin.action(description="Approve DeshiDoor Verification for selected products")
    def approve_paimart_verification(self, request, queryset):
        queryset.update(is_paimart_verified=True)
        self.message_user(request, "Selected products have been DeshiDoor verified.")
