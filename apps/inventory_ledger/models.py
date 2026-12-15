from decimal import Decimal
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q, Sum
from django.utils import timezone


class Currency(models.Model):
    """Supported currencies for DeshDoor (BDT & USD)."""

    class Code(models.TextChoices):
        BDT = 'BDT', 'Bangladeshi Taka (BDT)'
        USD = 'USD', 'US Dollar (USD)'

    code = models.CharField(max_length=3, unique=True, choices=Code.choices)
    name = models.CharField(max_length=50)
    symbol = models.CharField(max_length=10)
    is_base = models.BooleanField(default=False, help_text='Primary reporting currency (BDT).')
    decimal_places = models.PositiveSmallIntegerField(default=2)
    is_active = models.BooleanField(default=True)

    class Meta:
        verbose_name = 'Currency'
        verbose_name_plural = 'Currencies'
        ordering = ['code']

    def __str__(self):
        return f"{self.code} ({self.symbol})"


class ExchangeRate(models.Model):
    """Historical and current FX rate snapshots (e.g. 1 USD -> BDT)."""

    from_currency = models.ForeignKey(
        Currency, on_delete=models.PROTECT, related_name='rates_from'
    )
    to_currency = models.ForeignKey(
        Currency, on_delete=models.PROTECT, related_name='rates_to'
    )
    rate = models.DecimalField(max_digits=14, decimal_places=6)
    effective_at = models.DateTimeField(default=timezone.now, db_index=True)
    source = models.CharField(max_length=100, default='manual')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-effective_at', '-id']
        indexes = [
            models.Index(fields=['from_currency', 'to_currency', '-effective_at']),
        ]

    def clean(self):
        if self.from_currency_id == self.to_currency_id:
            raise ValidationError('Source and target currencies must be different.')
        if self.rate <= 0:
            raise ValidationError('Exchange rate must be greater than zero.')

    def __str__(self):
        return f"1 {self.from_currency.code} = {self.rate} {self.to_currency.code}"


class Warehouse(models.Model):
    """Dual-warehouse locations: Bangladesh (BD) and USA (US)."""

    class Code(models.TextChoices):
        BD = 'BD', 'Bangladesh Warehouse'
        US = 'US', 'USA Warehouse'

    code = models.CharField(max_length=10, unique=True, choices=Code.choices)
    name = models.CharField(max_length=120)
    country_code = models.CharField(max_length=2, db_index=True)
    default_currency = models.ForeignKey(
        Currency, on_delete=models.PROTECT, related_name='warehouses'
    )
    address = models.TextField(blank=True)
    city = models.CharField(max_length=100, blank=True)
    state_or_division = models.CharField(max_length=100, blank=True)
    postal_code = models.CharField(max_length=20, blank=True)
    contact_phone = models.CharField(max_length=30, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['code']

    def __str__(self):
        return f"{self.name} ({self.code})"


class WarehouseStock(models.Model):
    """Real-time inventory balance per warehouse, product, and optional variant."""

    warehouse = models.ForeignKey(
        Warehouse, on_delete=models.PROTECT, related_name='stocks'
    )
    product = models.ForeignKey(
        'products.Product', on_delete=models.CASCADE, related_name='warehouse_stocks'
    )
    variant = models.ForeignKey(
        'products.ProductVariant',
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name='warehouse_stocks',
    )
    quantity_on_hand = models.IntegerField(default=0)
    quantity_reserved = models.IntegerField(default=0)
    quantity_in_transit = models.IntegerField(default=0)
    reorder_level = models.IntegerField(default=0)
    average_unit_cost = models.DecimalField(
        max_digits=14, decimal_places=4, default=Decimal('0.0000')
    )
    cost_currency = models.ForeignKey(
        Currency, on_delete=models.PROTECT, related_name='warehouse_stocks'
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['warehouse', 'product', 'variant'],
                condition=Q(variant__isnull=False),
                name='uniq_warehouse_product_variant_stock',
            ),
            models.UniqueConstraint(
                fields=['warehouse', 'product'],
                condition=Q(variant__isnull=True),
                name='uniq_warehouse_product_stock_no_variant',
            ),
        ]
        indexes = [
            models.Index(fields=['warehouse', 'product']),
        ]

    @property
    def quantity_available(self):
        return max(0, self.quantity_on_hand - self.quantity_reserved)

    def __str__(self):
        variant_label = f" [{self.variant}]" if self.variant_id else ""
        return f"{self.warehouse.code} | {self.product}{variant_label}: {self.quantity_on_hand}"


class WarehouseTransfer(models.Model):
    """Cross-border inventory transfer between USA and Bangladesh warehouses."""

    class Status(models.TextChoices):
        DRAFT = 'DRAFT', 'Draft'
        IN_TRANSIT = 'IN_TRANSIT', 'In Transit'
        RECEIVED = 'RECEIVED', 'Received'
        CANCELLED = 'CANCELLED', 'Cancelled'

    reference_no = models.CharField(max_length=40, unique=True)
    source_warehouse = models.ForeignKey(
        Warehouse, on_delete=models.PROTECT, related_name='outgoing_transfers'
    )
    destination_warehouse = models.ForeignKey(
        Warehouse, on_delete=models.PROTECT, related_name='incoming_transfers'
    )
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.DRAFT, db_index=True
    )
    shipping_cost = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal('0.00')
    )
    shipping_currency = models.ForeignKey(
        Currency, on_delete=models.PROTECT, related_name='warehouse_transfers'
    )
    exchange_rate_to_bdt = models.DecimalField(
        max_digits=14, decimal_places=6, default=Decimal('1.000000')
    )
    shipped_at = models.DateTimeField(null=True, blank=True)
    received_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='created_warehouse_transfers',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def clean(self):
        if self.source_warehouse_id == self.destination_warehouse_id:
            raise ValidationError('Source and destination warehouses must be different.')

    def __str__(self):
        return f"{self.reference_no} ({self.source_warehouse.code} -> {self.destination_warehouse.code})"


class WarehouseTransferItem(models.Model):
    """Line items inside a cross-border warehouse transfer."""

    transfer = models.ForeignKey(
        WarehouseTransfer, on_delete=models.CASCADE, related_name='items'
    )
    product = models.ForeignKey('products.Product', on_delete=models.PROTECT)
    variant = models.ForeignKey(
        'products.ProductVariant', null=True, blank=True, on_delete=models.PROTECT
    )
    quantity_sent = models.PositiveIntegerField(default=0)
    quantity_received = models.PositiveIntegerField(default=0)
    unit_cost = models.DecimalField(
        max_digits=14, decimal_places=4, default=Decimal('0.0000')
    )

    def __str__(self):
        return f"{self.transfer.reference_no} | {self.product} x {self.quantity_sent}"


class InboundRequest(models.Model):
    """Vendor's request to send products to the Bangladesh warehouse."""

    class Status(models.TextChoices):
        REQUESTED = 'REQUESTED', 'Requested'
        APPROVED = 'APPROVED', 'Approved'
        IN_TRANSIT = 'IN_TRANSIT', 'In transit'
        RECEIVING = 'RECEIVING', 'Receiving'
        RECEIVED = 'RECEIVED', 'Received'
        REJECTED = 'REJECTED', 'Rejected'

    reference_no = models.CharField(max_length=40, unique=True)
    vendor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='inbound_requests')
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name='inbound_requests')
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.REQUESTED, db_index=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.reference_no


class InboundRequestItem(models.Model):
    request = models.ForeignKey(InboundRequest, on_delete=models.CASCADE, related_name='items')
    product = models.ForeignKey('products.Product', on_delete=models.PROTECT)
    variant = models.ForeignKey('products.ProductVariant', null=True, blank=True, on_delete=models.PROTECT)
    quantity_expected = models.PositiveIntegerField()
    quantity_received = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['request', 'product', 'variant'], name='uniq_inbound_request_product_variant')]


class QualityCheck(models.Model):
    class Result(models.TextChoices):
        PENDING = 'PENDING', 'Pending'
        PASS = 'PASS', 'Passed'
        PARTIAL = 'PARTIAL', 'Partial / damaged'
        FAIL = 'FAIL', 'Failed'

    inbound_item = models.ForeignKey(InboundRequestItem, on_delete=models.CASCADE, related_name='quality_checks')
    quantity_checked = models.PositiveIntegerField()
    quantity_accepted = models.PositiveIntegerField(default=0)
    quantity_damaged = models.PositiveIntegerField(default=0)
    result = models.CharField(max_length=10, choices=Result.choices, default=Result.PENDING)
    damage_note = models.TextField(blank=True)
    checked_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    checked_at = models.DateTimeField(auto_now_add=True)


class CargoBox(models.Model):
    transfer = models.ForeignKey(WarehouseTransfer, on_delete=models.CASCADE, related_name='cargo_boxes')
    box_no = models.CharField(max_length=40)
    weight_kg = models.DecimalField(max_digits=9, decimal_places=3, default=Decimal('0'))
    length_cm = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    width_cm = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    height_cm = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['transfer', 'box_no'], name='uniq_transfer_cargo_box')]


class CargoBoxItem(models.Model):
    box = models.ForeignKey(CargoBox, on_delete=models.CASCADE, related_name='items')
    product = models.ForeignKey('products.Product', on_delete=models.PROTECT)
    variant = models.ForeignKey('products.ProductVariant', null=True, blank=True, on_delete=models.PROTECT)
    quantity = models.PositiveIntegerField()


class TransferTrackingEvent(models.Model):
    transfer = models.ForeignKey(WarehouseTransfer, on_delete=models.CASCADE, related_name='tracking_events')
    status = models.CharField(max_length=80)
    location = models.CharField(max_length=160, blank=True)
    notes = models.TextField(blank=True)
    event_at = models.DateTimeField(default=timezone.now, db_index=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ['-event_at', '-id']


class StockMovement(models.Model):
    """Immutable inventory movement log for BD & USA warehouses."""

    class MovementType(models.TextChoices):
        IN = 'IN', 'Stock In'
        OUT = 'OUT', 'Stock Out'
        TRANSFER_OUT = 'TRANSFER_OUT', 'Transfer Out'
        TRANSFER_IN = 'TRANSFER_IN', 'Transfer In'
        RESERVE = 'RESERVE', 'Order Reserve'
        RELEASE = 'RELEASE', 'Order Release'
        ADJUSTMENT = 'ADJUSTMENT', 'Manual Adjustment'

    warehouse = models.ForeignKey(
        Warehouse, on_delete=models.PROTECT, related_name='movements'
    )
    product = models.ForeignKey(
        'products.Product', on_delete=models.PROTECT, related_name='stock_movements'
    )
    variant = models.ForeignKey(
        'products.ProductVariant', null=True, blank=True, on_delete=models.PROTECT
    )
    movement_type = models.CharField(
        max_length=20, choices=MovementType.choices, db_index=True
    )
    quantity_delta = models.IntegerField(help_text='Positive for stock in, negative for stock out.')
    balance_after = models.IntegerField(default=0)
    unit_cost = models.DecimalField(
        max_digits=14, decimal_places=4, default=Decimal('0.0000')
    )
    currency = models.ForeignKey(Currency, on_delete=models.PROTECT)
    reference_order = models.ForeignKey(
        'orders.Order', null=True, blank=True, on_delete=models.SET_NULL
    )
    reference_transfer = models.ForeignKey(
        WarehouseTransfer, null=True, blank=True, on_delete=models.SET_NULL
    )
    note = models.CharField(max_length=255, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at', '-id']
        indexes = [
            models.Index(fields=['warehouse', 'product', '-created_at']),
        ]

    def __str__(self):
        return f"{self.warehouse.code} | {self.movement_type} ({self.quantity_delta})"


class LedgerAccount(models.Model):
    """Multi-currency chart of accounts (BDT & USD) with running balance."""

    class AccountType(models.TextChoices):
        ASSET = 'ASSET', 'Asset'
        LIABILITY = 'LIABILITY', 'Liability'
        EQUITY = 'EQUITY', 'Equity'
        REVENUE = 'REVENUE', 'Revenue'
        EXPENSE = 'EXPENSE', 'Expense'

    code = models.CharField(max_length=30, unique=True)
    name = models.CharField(max_length=120)
    account_type = models.CharField(
        max_length=15, choices=AccountType.choices, db_index=True
    )
    currency = models.ForeignKey(
        Currency, on_delete=models.PROTECT, related_name='ledger_accounts'
    )
    warehouse = models.ForeignKey(
        Warehouse,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='ledger_accounts',
    )
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='ledger_accounts',
    )
    current_balance = models.DecimalField(
        max_digits=18, decimal_places=2, default=Decimal('0.00')
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['code']

    def __str__(self):
        return f"{self.code} - {self.name} ({self.currency.code})"


class JournalEntry(models.Model):
    """Double-entry multi-currency journal header with FX snapshot."""

    class Status(models.TextChoices):
        DRAFT = 'DRAFT', 'Draft'
        POSTED = 'POSTED', 'Posted'
        VOID = 'VOID', 'Void'

    entry_no = models.CharField(max_length=40, unique=True)
    entry_date = models.DateTimeField(default=timezone.now, db_index=True)
    description = models.CharField(max_length=255)
    transaction_currency = models.ForeignKey(
        Currency, on_delete=models.PROTECT, related_name='journal_entries'
    )
    exchange_rate_to_bdt = models.DecimalField(
        max_digits=14, decimal_places=6, default=Decimal('1.000000')
    )
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.DRAFT, db_index=True
    )
    reference_order = models.ForeignKey(
        'orders.Order', null=True, blank=True, on_delete=models.SET_NULL
    )
    reference_transfer = models.ForeignKey(
        WarehouseTransfer, null=True, blank=True, on_delete=models.SET_NULL
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Journal Entry'
        verbose_name_plural = 'Journal Entries'
        ordering = ['-entry_date', '-id']

    def validate_balanced(self):
        """Ensure total debits equal total credits in base BDT."""
        totals = self.lines.aggregate(
            debit=Sum('base_amount_bdt', filter=Q(entry_type=JournalLine.EntryType.DEBIT)),
            credit=Sum('base_amount_bdt', filter=Q(entry_type=JournalLine.EntryType.CREDIT)),
        )
        debit = totals['debit'] or Decimal('0.00')
        credit = totals['credit'] or Decimal('0.00')
        if debit != credit:
            raise ValidationError(
                f"Journal entry {self.entry_no} is unbalanced: debit={debit} BDT, credit={credit} BDT."
            )

    def __str__(self):
        return f"{self.entry_no} ({self.transaction_currency.code}) - {self.status}"


class JournalLine(models.Model):
    """Double-entry debit/credit line with native currency & BDT base amount."""

    class EntryType(models.TextChoices):
        DEBIT = 'DEBIT', 'Debit'
        CREDIT = 'CREDIT', 'Credit'

    journal_entry = models.ForeignKey(
        JournalEntry, on_delete=models.CASCADE, related_name='lines'
    )
    account = models.ForeignKey(
        LedgerAccount, on_delete=models.PROTECT, related_name='journal_lines'
    )
    entry_type = models.CharField(max_length=6, choices=EntryType.choices)
    amount = models.DecimalField(max_digits=18, decimal_places=2)
    base_amount_bdt = models.DecimalField(max_digits=18, decimal_places=2)
    memo = models.CharField(max_length=255, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=['account', 'entry_type']),
        ]

    def clean(self):
        if self.amount is not None and self.amount <= 0:
            raise ValidationError('Line amount must be greater than zero.')
        if self.base_amount_bdt is not None and self.base_amount_bdt <= 0:
            raise ValidationError('Base BDT amount must be greater than zero.')

    def __str__(self):
        return f"{self.journal_entry.entry_no} | {self.entry_type} {self.amount} -> {self.account.code}"
