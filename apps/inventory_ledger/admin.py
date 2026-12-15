from django.contrib import admin
from .models import (
    Currency,
    CargoBox,
    CargoBoxItem,
    ExchangeRate,
    JournalEntry,
    JournalLine,
    InboundRequest,
    InboundRequestItem,
    QualityCheck,
    LedgerAccount,
    StockMovement,
    Warehouse,
    WarehouseStock,
    WarehouseTransfer,
    WarehouseTransferItem,
    TransferTrackingEvent,
)


@admin.register(Currency)
class CurrencyAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'symbol', 'is_base', 'decimal_places', 'is_active')
    list_filter = ('is_base', 'is_active')


@admin.register(ExchangeRate)
class ExchangeRateAdmin(admin.ModelAdmin):
    list_display = ('from_currency', 'to_currency', 'rate', 'effective_at', 'source')
    list_filter = ('from_currency', 'to_currency', 'source')


@admin.register(Warehouse)
class WarehouseAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'country_code', 'default_currency', 'city', 'is_active')
    list_filter = ('country_code', 'is_active')


@admin.register(WarehouseStock)
class WarehouseStockAdmin(admin.ModelAdmin):
    list_display = (
        'warehouse', 'product', 'variant', 'quantity_on_hand',
        'quantity_reserved', 'quantity_in_transit', 'average_unit_cost', 'cost_currency', 'updated_at',
    )
    list_filter = ('warehouse', 'cost_currency')
    search_fields = ('product__title', 'product__sku')


class WarehouseTransferItemInline(admin.TabularInline):
    model = WarehouseTransferItem
    extra = 0


@admin.register(WarehouseTransfer)
class WarehouseTransferAdmin(admin.ModelAdmin):
    list_display = ('reference_no', 'source_warehouse', 'destination_warehouse', 'status', 'shipping_cost', 'shipping_currency', 'created_at')
    list_filter = ('status', 'source_warehouse', 'destination_warehouse')
    inlines = [WarehouseTransferItemInline]


@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'warehouse', 'product', 'movement_type', 'quantity_delta', 'balance_after', 'unit_cost', 'currency')
    list_filter = ('warehouse', 'movement_type', 'currency')
    search_fields = ('product__title', 'note')


class InboundRequestItemInline(admin.TabularInline):
    model = InboundRequestItem
    extra = 0


@admin.register(InboundRequest)
class InboundRequestAdmin(admin.ModelAdmin):
    list_display = ('reference_no', 'vendor', 'warehouse', 'status', 'created_at')
    list_filter = ('status', 'warehouse')
    search_fields = ('reference_no', 'vendor__username', 'items__product__title')
    inlines = [InboundRequestItemInline]


@admin.register(QualityCheck)
class QualityCheckAdmin(admin.ModelAdmin):
    list_display = ('inbound_item', 'quantity_checked', 'quantity_accepted', 'quantity_damaged', 'result', 'checked_by', 'checked_at')
    list_filter = ('result',)
    readonly_fields = ('checked_by', 'checked_at')


class CargoBoxItemInline(admin.TabularInline):
    model = CargoBoxItem
    extra = 0


@admin.register(CargoBox)
class CargoBoxAdmin(admin.ModelAdmin):
    list_display = ('box_no', 'transfer', 'weight_kg', 'length_cm', 'width_cm', 'height_cm')
    inlines = [CargoBoxItemInline]


@admin.register(TransferTrackingEvent)
class TransferTrackingEventAdmin(admin.ModelAdmin):
    list_display = ('transfer', 'status', 'location', 'event_at', 'created_by')
    list_filter = ('status',)
    readonly_fields = ('created_by',)


@admin.register(LedgerAccount)
class LedgerAccountAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'account_type', 'currency', 'warehouse', 'current_balance', 'is_active')
    list_filter = ('account_type', 'currency', 'warehouse', 'is_active')
    search_fields = ('code', 'name')


class JournalLineInline(admin.TabularInline):
    model = JournalLine
    extra = 0


@admin.register(JournalEntry)
class JournalEntryAdmin(admin.ModelAdmin):
    list_display = ('entry_no', 'entry_date', 'transaction_currency', 'exchange_rate_to_bdt', 'status', 'description')
    list_filter = ('status', 'transaction_currency')
    search_fields = ('entry_no', 'description')
    inlines = [JournalLineInline]
