import uuid

from django.conf import settings
from django.db import models


class Cart(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='carts',
        null=True,
        blank=True,
    )
    session_key = models.CharField(max_length=40, blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        if self.user:
            return f"Cart for {self.user.username}"
        return f"Cart {self.session_key}"

    @property
    def total_price(self):
        return sum(item.total_price for item in self.items.all())


class CartItem(models.Model):
    cart = models.ForeignKey(Cart, on_delete=models.CASCADE, related_name='items')
    product = models.ForeignKey('products.Product', on_delete=models.CASCADE)
    variant = models.ForeignKey('products.ProductVariant', on_delete=models.SET_NULL, null=True, blank=True, related_name='cart_items')
    color_name = models.CharField(max_length=100, blank=True, null=True)
    color_code = models.CharField(max_length=50, blank=True, null=True)
    size_name = models.CharField(max_length=50, blank=True, null=True)
    quantity = models.PositiveIntegerField(default=1)
    custom_measurements = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ['cart', 'product', 'variant', 'size_name', 'custom_measurements']

    def __str__(self):
        desc = f" ({self.color_name}/{self.size_name})" if (self.color_name or self.size_name) else ""
        return f"{self.quantity} x {self.product.title}{desc}"

    @property
    def measurement_rows(self):
        from .measurements import get_measurement_rows
        return get_measurement_rows(self.custom_measurements)

    @property
    def base_unit_price(self):
        """Seller product base price (without BD-to-USA shipping)."""
        from decimal import Decimal
        base = Decimal(str((self.variant.price if (self.variant and self.variant.price) else self.product.price) or 0))
        if getattr(self.product, 'has_custom_measurement', False) and self.custom_measurements:
            tailor_fee = getattr(self.product, 'tailor_price', None)
            if tailor_fee:
                base += Decimal(str(tailor_fee))
        return base

    @property
    def shipping_charge_usd(self):
        if not self.product or getattr(self.product, 'is_free_delivery', False):
            return 0.0
        return float(self.product.shipping_charge_usd or 0.0)

    @property
    def shipping_charge_bdt(self):
        from decimal import Decimal

        from apps.products.models import DeliverySettings
        rate = Decimal(str(DeliverySettings.get_bdt_per_usd_rate()))
        return (Decimal(str(self.shipping_charge_usd)) * rate).quantize(Decimal('0.01'))

    @property
    def unit_price(self):
        """Customer-facing unit price: base price + BD-to-USA shipping merged."""
        from decimal import Decimal
        base = Decimal(str(self.base_unit_price or 0))
        return (base + self.shipping_charge_bdt).quantize(Decimal('0.01'))

    @property
    def total_price(self):
        return self.quantity * self.unit_price

    @property
    def offer_badge_text(self):
        return self.product.offer_badge_text

    @property
    def offer_original_price(self):
        if self.variant and self.variant.old_price:
            return self.variant.old_price
        if self.product.discount_amount:
            return self.product.old_price
        return None

    @property
    def unit_old_price(self):
        old = self.offer_original_price
        if old and old > 0:
            from decimal import Decimal
            return (Decimal(str(old)) + self.shipping_charge_bdt).quantize(Decimal('0.01'))
        return None

    @property
    def unit_discount_amount(self):
        old = self.unit_old_price
        if old and old > self.unit_price:
            return old - self.unit_price
        return 0

    @property
    def total_discount_amount(self):
        return self.quantity * self.unit_discount_amount

    @property
    def unit_price_usd(self):
        from apps.products.models import DeliverySettings
        rate = DeliverySettings.get_bdt_per_usd_rate()
        return round(float(self.unit_price or 0) / rate, 2)

    @property
    def total_price_usd(self):
        from apps.products.models import DeliverySettings
        rate = DeliverySettings.get_bdt_per_usd_rate()
        return round(float(self.total_price or 0) / rate, 2)

    @property
    def unit_old_price_usd(self):
        old = self.unit_old_price
        if old and old > self.unit_price:
            from apps.products.models import DeliverySettings
            rate = DeliverySettings.get_bdt_per_usd_rate()
            return round(float(old) / rate, 2)
        return None

    @property
    def total_discount_amount_usd(self):
        from apps.products.models import DeliverySettings
        rate = DeliverySettings.get_bdt_per_usd_rate()
        return round(float(self.total_discount_amount or 0) / rate, 2)

    @property
    def discount_percent(self):
        old = self.unit_old_price
        if old and old > self.unit_price:
            return int(round(((old - self.unit_price) / old) * 100))
        return 0

    @property
    def display_image_url(self):
        if self.variant:
            img = self.variant.get_image_url
            if img:
                return img
        if self.product and self.product.image:
            return self.product.image.url
        return ""


from django.conf import settings
from django.db import models
from django.utils import timezone


# Kept for the already shipped 0019 migration's serialized default.
def default_order_customer_tracking_stages():
    return [
        'pending', 'processing', 'packaging', 'ready_for_admin', 'confirmed', 'pickup',
        'steadfast_pickup_requested', 'steadfast_picked_up', 'bd_warehouse_received', 'qc_completed',
        'international_manifested', 'international_dispatched', 'international_in_transit',
        'customs_clearance', 'arrived_usa', 'usa_warehouse_received',
        'usa_courier_pickup', 'out_for_delivery', 'delivered',
    ]


class Coupon(models.Model):
    class DiscountType(models.TextChoices):
        PERCENTAGE = 'percentage', 'Percentage (%)'
        FIXED = 'fixed', 'Fixed Amount ($)'

    code = models.CharField(max_length=50, unique=True, verbose_name="কুপন কোড")
    seller = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='coupons',
        verbose_name="সেলার (খালি থাকলে গ্লোবাল/সবার জন্য প্রযোজ্য)"
    )
    discount_type = models.CharField(
        max_length=20,
        choices=DiscountType.choices,
        default=DiscountType.FIXED,
        verbose_name="ডিসকাউন্ট টাইপ"
    )
    discount_value = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        verbose_name="ডিসকাউন্ট মান (৳ অথবা %)"
    )
    min_purchase_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0.00,
        verbose_name="ন্যূনতম ক্রয় মূল্য (৳)"
    )
    max_discount_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        verbose_name="সর্বোচ্চ ডিসকাউন্ট সীমা (৳ - শতাংশের ক্ষেত্রে প্রযোজ্য)"
    )
    start_date = models.DateTimeField(default=timezone.now, verbose_name="শুরুর তারিখ ও সময়")
    end_date = models.DateTimeField(null=True, blank=True, verbose_name="মেয়াদ শেষের তারিখ ও সময়")
    usage_limit = models.PositiveIntegerField(null=True, blank=True, verbose_name="সর্বোচ্চ ব্যবহারের সীমা")
    used_count = models.PositiveIntegerField(default=0, verbose_name="ব্যবহৃত সংখ্যা")
    is_active = models.BooleanField(default=True, verbose_name="সক্রিয়?")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = "Coupon"
        verbose_name_plural = "Coupons"

    def clean(self):
        if self.code:
            self.code = self.code.strip().upper()

    def save(self, *args, **kwargs):
        if self.code:
            self.code = self.code.strip().upper()
        super().save(*args, **kwargs)

    def is_valid(self):
        now = timezone.now()
        if not self.is_active:
            return False, "এই কুপনটি বর্তমানে নিষ্ক্রিয়।"
        if self.start_date and now < self.start_date:
            return False, "এই কুপনের মেয়াদ এখনও শুরু হয়নি।"
        if self.end_date and now > self.end_date:
            return False, "এই কুপনের মেয়াদ শেষ হয়ে গেছে।"
        if self.usage_limit and self.used_count >= self.usage_limit:
            return False, "এই কুপনের ব্যবহারের সীমা শেষ হয়ে গেছে।"
        return True, "কুপন ভ্যালিড।"

    def calculate_discount(self, eligible_amount):
        if eligible_amount < self.min_purchase_amount:
            return 0.00
        if self.discount_type == self.DiscountType.PERCENTAGE:
            discount = (eligible_amount * self.discount_value) / 100
            if self.max_discount_amount and discount > self.max_discount_amount:
                discount = self.max_discount_amount
            return round(discount, 2)
        else:
            return round(min(self.discount_value, eligible_amount), 2)

    def __str__(self):
        seller_label = f" ({self.seller.username})" if self.seller else " (Global)"
        return f"{self.code}{seller_label} - {self.discount_value}{'%' if self.discount_type == 'percentage' else '$'}"


class Order(models.Model):
    class StatusChoice(models.TextChoices):
        PENDING = 'pending', 'Order Placed (Pending)'
        PROCESSING = 'processing', 'Processing (Sent to Seller)'
        PACKAGING = 'packaging', 'Seller Packaging'
        READY_FOR_ADMIN = 'ready_for_admin', 'Ready for Admin Confirmation'
        CONFIRMED = 'confirmed', 'Admin Confirmed'
        PICKUP = 'pickup', 'Pickup'
        SHIPPED = 'shipped', 'Out for Delivery'
        DELIVERED = 'delivered', 'Delivered'
        CANCELLED = 'cancelled', 'Cancelled'
        RETURNED = 'returned', 'Returned'

    class PaymentStatus(models.TextChoices):
        UNPAID = 'unpaid', 'Unpaid'
        PAID = 'paid', 'Paid'
        REFUNDED = 'refunded', 'Refunded'

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='orders',
    )
    public_tracking_token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    order_id = models.CharField(max_length=20, unique=True, blank=True)
    status = models.CharField(max_length=20, choices=StatusChoice.choices, default=StatusChoice.PENDING)

    # ফাইন্যান্সিয়াল ফিল্ডসমূহ
    subtotal = models.DecimalField(max_digits=10, decimal_places=2, default=0.00, verbose_name="পণ্য সাবটোটাল (৳)")
    delivery_charge = models.DecimalField(max_digits=10, decimal_places=2, default=0.00, verbose_name="ডেলিভারি চার্জ (৳)")
    weight_surcharge = models.DecimalField(max_digits=10, decimal_places=2, default=0.00, verbose_name="ওজন/কার্টন অতিরিক্ত চার্জ (৳)")
    total_actual_weight_kg = models.DecimalField(max_digits=10, decimal_places=3, default=0.000, verbose_name="মোট আসল ওজন (kg)")
    total_volumetric_weight_kg = models.DecimalField(max_digits=10, decimal_places=3, default=0.000, verbose_name="মোট ভলিউমেট্রিক ওজন (kg)")
    total_chargeable_weight_kg = models.DecimalField(max_digits=10, decimal_places=3, default=0.000, verbose_name="চার্জেবল ওজন (kg)")
    carton_summary = models.CharField(max_length=255, blank=True, default='', verbose_name="কার্টন ডাইমেনশন সামারি")
    discount_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0.00, verbose_name="ডিসকাউন্ট (৳)")
    total_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0.00, verbose_name="সর্বমোট পরিশোধযোগ্য (৳)")

    # কুপন ফিল্ডসমূহ
    coupon = models.ForeignKey(Coupon, on_delete=models.SET_NULL, null=True, blank=True, related_name='orders', verbose_name="ব্যবহৃত কুপন")
    coupon_code = models.CharField(max_length=50, blank=True, null=True, verbose_name="কুপন কোড")

    # কাস্টমার ও ডেলিভারি তথ্য
    full_name = models.CharField(max_length=200, blank=True, null=True)
    phone_number = models.CharField(max_length=20, blank=True, null=True)
    email = models.EmailField(blank=True, null=True)
    shipping_country = models.CharField(max_length=2, default='US', verbose_name="শিপিং দেশ (US / BD)")
    shipping_zone_type = models.CharField(max_length=30, default='usa_domestic', verbose_name="শিপিং জোন")
    us_state = models.CharField(max_length=50, blank=True, default='', verbose_name="US State")
    us_city = models.CharField(max_length=100, blank=True, default='', verbose_name="US City")
    us_zip_code = models.CharField(max_length=20, blank=True, default='', verbose_name="US ZIP Code")
    district = models.CharField(max_length=100, blank=True, null=True)
    thana = models.CharField(max_length=100, blank=True, null=True)
    shipping_address = models.TextField(blank=True, null=True)
    currency_code = models.CharField(max_length=3, default='USD', verbose_name="অর্ডার কারেন্সি")
    exchange_rate_bdt = models.DecimalField(max_digits=10, decimal_places=2, default=120.00, verbose_name="BDT/USD রেট")
    total_amount_usd = models.DecimalField(max_digits=10, decimal_places=2, default=0.00, verbose_name="মোট পরিশোধযোগ্য ($ USD)")

    # পেমেন্ট তথ্য
    payment_method = models.CharField(max_length=50, default='cash_on_delivery', verbose_name="পেমেন্ট মেথড")
    payment_status = models.CharField(max_length=20, choices=PaymentStatus.choices, default=PaymentStatus.UNPAID, verbose_name="পেমেন্ট স্ট্যাটাস")
    stripe_checkout_session_id = models.CharField(max_length=255, blank=True, default='', verbose_name="Stripe Checkout Session")
    stripe_payment_intent_id = models.CharField(max_length=255, blank=True, default='', verbose_name="Stripe Payment Intent")
    paid_at = models.DateTimeField(blank=True, null=True, verbose_name="পেমেন্টের সময়")

    # ট্র্যাকিং ও কুরিয়ার তথ্য
    courier_name = models.CharField(max_length=100, blank=True, null=True, verbose_name="কুরিয়ার সার্ভিস")
    tracking_number = models.CharField(max_length=100, blank=True, null=True, verbose_name="ট্র্যাকিং কোড")
    steadfast_delivery_status = models.CharField(max_length=80, blank=True, default='')
    courier_status_synced_at = models.DateTimeField(blank=True, null=True)
    estimated_delivery_date = models.DateField(blank=True, null=True, verbose_name="সম্ভাব্য ডেলিভারি তারিখ")

    # বাতিল সংক্রান্ত তথ্য
    cancel_reason = models.CharField(max_length=255, blank=True, null=True, verbose_name="বাতিলের কারণ")
    cancel_note = models.TextField(blank=True, null=True, verbose_name="বাতিলের বিস্তারিত নোট")
    cancelled_at = models.DateTimeField(blank=True, null=True, verbose_name="বাতিলের তারিখ ও সময়")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def save(self, *args, **kwargs):
        if not self.order_id:
            self.order_id = f"ORD-{uuid.uuid4().hex[:12].upper()}"
        super().save(*args, **kwargs)

    @property
    def customer_name(self):
        if self.full_name and self.full_name.strip():
            return self.full_name.strip()
        if self.user:
            return self.user.get_full_name() or self.user.username
        return "Guest Customer"

    @property
    def can_cancel(self):
        return self.status in [self.StatusChoice.PENDING, self.StatusChoice.CONFIRMED]

    @property
    def can_return(self):
        return self.status == self.StatusChoice.DELIVERED

    @property
    def _usd_rate(self):
        rate = float(self.exchange_rate_bdt or 0)
        if rate <= 0:
            from apps.products.models import DeliverySettings
            rate = float(DeliverySettings.get_bdt_per_usd_rate() or 125)
        return rate

    @property
    def display_total_usd(self):
        if self.total_amount_usd and float(self.total_amount_usd) > 0:
            return round(float(self.total_amount_usd), 2)
        return round(float(self.total_amount or 0) / self._usd_rate, 2)

    @property
    def subtotal_usd(self):
        return round(float(self.subtotal or 0) / self._usd_rate, 2)

    @property
    def delivery_charge_usd(self):
        return round(float(self.delivery_charge or 0) / self._usd_rate, 2)

    @property
    def tax_amount_usd(self):
        return round(float(self.tax_amount or 0) / self._usd_rate, 2)

    @property
    def discount_amount_usd(self):
        return round(float(self.discount_amount or 0) / self._usd_rate, 2)

    def __str__(self):
        return self.order_id




class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='items')
    product = models.ForeignKey('products.Product', on_delete=models.SET_NULL, null=True)
    variant = models.ForeignKey('products.ProductVariant', on_delete=models.SET_NULL, null=True, blank=True, related_name='order_items')
    color_name = models.CharField(max_length=100, blank=True, null=True, verbose_name="কালার নাম")
    color_code = models.CharField(max_length=50, blank=True, null=True, verbose_name="কালার কোড")
    size_name = models.CharField(max_length=50, blank=True, null=True, verbose_name="সাইজ")
    variant_sku = models.CharField(max_length=100, blank=True, null=True, verbose_name="ভ্যারিয়েন্ট SKU")
    quantity = models.PositiveIntegerField(default=1)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    offer_badge_text = models.CharField(max_length=100, blank=True)
    offer_original_price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    custom_measurements = models.JSONField(null=True, blank=True)

    def __str__(self):
        desc = f" ({self.color_name}/{self.size_name})" if (self.color_name or self.size_name) else ""
        return f"{self.quantity} x {self.product.title if self.product else 'Deleted Product'}{desc}"

    @property
    def measurement_rows(self):
        from .measurements import get_measurement_rows
        return get_measurement_rows(self.custom_measurements)

    @property
    def total_price(self):
        return self.quantity * self.price

    @property
    def unit_old_price(self):
        if self.offer_original_price:
            return self.offer_original_price
        if self.variant and self.variant.old_price:
            return self.variant.old_price
        if self.product and self.product.old_price and self.product.old_price > self.price:
            return self.product.old_price
        return None

    @property
    def unit_discount_amount(self):
        old = self.unit_old_price
        if old and old > self.price:
            return old - self.price
        return 0

    @property
    def total_discount_amount(self):
        return self.quantity * self.unit_discount_amount

    @property
    def unit_price_usd(self):
        from apps.products.models import DeliverySettings
        rate = DeliverySettings.get_bdt_per_usd_rate()
        return round(float(self.unit_price or 0) / rate, 2)

    @property
    def total_price_usd(self):
        from apps.products.models import DeliverySettings
        rate = DeliverySettings.get_bdt_per_usd_rate()
        return round(float(self.total_price or 0) / rate, 2)

    @property
    def unit_old_price_usd(self):
        old = self.unit_old_price
        if old and old > self.unit_price:
            from apps.products.models import DeliverySettings
            rate = DeliverySettings.get_bdt_per_usd_rate()
            return round(float(old) / rate, 2)
        return None

    @property
    def total_discount_amount_usd(self):
        from apps.products.models import DeliverySettings
        rate = DeliverySettings.get_bdt_per_usd_rate()
        return round(float(self.total_discount_amount or 0) / rate, 2)

    @property
    def discount_percent(self):
        old = self.unit_old_price
        if old and old > self.price:
            return int(round(((old - self.price) / old) * 100))
        return 0

    @property
    def offer_display_name(self):
        return self.offer_badge_text or (
            self.product.offer_badge_text if self.product_id else ''
        )

    @property
    def display_image_url(self):
        if self.variant:
            img = self.variant.get_image_url
            if img:
                return img
        if self.product and self.product.image:
            try:
                return self.product.image.url
            except (ValueError, OSError):
                pass
        return ""


class OrderReturn(models.Model):
    class ReturnReason(models.TextChoices):
        DEFECTIVE = 'defective', 'ত্রুটিপূর্ণ / ড্যামেজ প্রোডাক্ট (Defective/Damaged)'
        WRONG_ITEM = 'wrong_item', 'ভুল প্রোডাক্ট ডেলিভারি হয়েছে (Wrong Item)'
        NOT_MATCHING = 'not_matching', 'ছবি বা বর্ণনার সাথে মিল নেই (Not Matching Picture)'
        SIZE_FIT = 'size_fit', 'সাইজ বা ফিটিং এর সমস্যা (Size/Fit Issue)'
        CHANGE_MIND = 'change_mind', 'আর প্রয়োজন নেই / মত পরিবর্তন (Changed Mind)'
        OTHER = 'other', 'অন্যান্য সমস্যা (Other Problem)'

    class ReturnStatus(models.TextChoices):
        PENDING = 'pending', 'অপেক্ষমান (Pending)'
        APPROVED = 'approved', 'অনুমোদিত (Approved)'
        REJECTED = 'rejected', 'বাতিল (Rejected)'
        REFUNDED = 'refunded', 'রিফান্ড সম্পন্ন (Refunded)'

    order = models.ForeignKey(
        Order,
        on_delete=models.CASCADE,
        related_name='returns',
        verbose_name="অর্ডার"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='order_returns',
        verbose_name="কাস্টমার"
    )
    product = models.ForeignKey(
        'products.Product',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name="নির্দিষ্ট পণ্য (ঐচ্ছিক)"
    )
    reason = models.CharField(max_length=50, choices=ReturnReason.choices, verbose_name="রিটার্নের কারণ")
    details = models.TextField(verbose_name="বিস্তারিত বিবরণ")
    refund_method = models.CharField(
        max_length=50,
        default='bKash',
        verbose_name="রিফান্ড মেথড (যেমন: bKash / Nagad / Rocket / Bank)"
    )
    refund_account = models.CharField(max_length=100, blank=True, null=True, verbose_name="রিফান্ড অ্যাকাউন্ট নম্বর")
    status = models.CharField(
        max_length=20,
        choices=ReturnStatus.choices,
        default=ReturnStatus.PENDING,
        verbose_name="রিটার্ন স্ট্যাটাস"
    )
    admin_response = models.TextField(blank=True, null=True, verbose_name="অ্যাডমিন ফিডব্যাক")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = "রিটার্ন ও রিফান্ড অনুরোধ"
        verbose_name_plural = "রিটার্ন ও রিফান্ড অনুরোধসমূহ"

    def __str__(self):
        return f"Return #{self.id} - Order {self.order.order_id} ({self.get_status_display()})"


class SteadfastPickupRequest(models.Model):
    class Status(models.TextChoices):
        SENDING = 'sending', 'Sending'
        ACCEPTED = 'accepted', 'Accepted by Steadfast'
        FAILED = 'failed', 'Failed'
        UNKNOWN = 'unknown', 'Outcome unknown; check Steadfast panel'

    status = models.CharField(max_length=12, choices=Status.choices, default=Status.SENDING, db_index=True)
    order = models.ForeignKey('Order', null=True, blank=True, on_delete=models.SET_NULL, related_name='steadfast_pickup_requests')
    steadfast_request_id = models.CharField(max_length=40, blank=True)
    address_id = models.PositiveIntegerField(null=True, blank=True)
    police_station_id = models.PositiveIntegerField()
    address = models.CharField(max_length=255)
    contact_number = models.CharField(max_length=20)
    estimated_quantity = models.PositiveIntegerField(default=1)
    note = models.CharField(max_length=500, blank=True)
    response_data = models.JSONField(default=dict, blank=True)
    error_message = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"Steadfast pickup #{self.steadfast_request_id or self.pk} ({self.status})"


class SteadfastConfig(models.Model):
    api_key_encrypted = models.TextField(blank=True, editable=False)
    secret_key_encrypted = models.TextField(blank=True, editable=False)
    pickup_address_id = models.PositiveIntegerField(null=True, blank=True)
    police_station_id = models.PositiveIntegerField(null=True, blank=True)
    pickup_address = models.CharField(max_length=255, blank=True)
    pickup_contact_number = models.CharField(max_length=20, blank=True)
    last_balance = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    balance_checked_at = models.DateTimeField(null=True, blank=True)
    balance_error = models.TextField(blank=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Steadfast configuration'

    @classmethod
    def get_solo(cls):
        return cls.objects.get_or_create(pk=1)[0]

    @property
    def credentials_configured(self):
        return bool(self.api_key_encrypted and self.secret_key_encrypted)

    def set_credentials(self, api_key='', secret_key=''):
        from apps.setting.secrets import encrypt_secret
        if api_key:
            self.api_key_encrypted = encrypt_secret(api_key)
        if secret_key:
            self.secret_key_encrypted = encrypt_secret(secret_key)

    def get_api_key(self):
        if not self.api_key_encrypted:
            return ''
        from apps.setting.secrets import decrypt_secret
        return decrypt_secret(self.api_key_encrypted)

    def get_secret_key(self):
        if not self.secret_key_encrypted:
            return ''
        from apps.setting.secrets import decrypt_secret
        return decrypt_secret(self.secret_key_encrypted)


class OrderTrackingEvent(models.Model):
    class Stage(models.TextChoices):
        ORDER_STATUS = 'order_status', 'Order status update'
        BD_VENDOR_PREPARING = 'bd_vendor_preparing', 'BD vendor preparing'
        BD_VENDOR_PACKED = 'bd_vendor_packed', 'BD vendor packed'
        USA_VENDOR_PREPARING = 'usa_vendor_preparing', 'USA vendor preparing'
        BD_WAREHOUSE_RECEIVED = 'bd_warehouse_received', 'Received at BD warehouse'
        QC_COMPLETED = 'qc_completed', 'Quality check completed'
        QC_DAMAGED = 'qc_damaged', 'Damaged units recorded at QC'
        INTERNATIONAL_MANIFESTED = 'international_manifested', 'International manifest created'
        INTERNATIONAL_DISPATCHED = 'international_dispatched', 'Departed Bangladesh'
        INTERNATIONAL_IN_TRANSIT = 'international_in_transit', 'International transit'
        CUSTOMS_CLEARANCE = 'customs_clearance', 'Customs clearance'
        ARRIVED_USA = 'arrived_usa', 'Arrived in USA'
        USA_WAREHOUSE_RECEIVED = 'usa_warehouse_received', 'Received at USA warehouse'
        USA_VENDOR_PACKED = 'usa_vendor_packed', 'USA vendor packed'
        STEADFAST_PICKUP_REQUESTED = 'steadfast_pickup_requested', 'Manual pickup requested'
        STEADFAST_PICKED_UP = 'steadfast_picked_up', 'Steadfast rider picked up parcel'
        USA_COURIER_PICKUP = 'usa_courier_pickup', 'USA courier pickup'
        OUT_FOR_DELIVERY = 'out_for_delivery', 'Out for delivery'
        DELIVERED = 'delivered', 'Delivered to customer'
        COURIER_STATUS = 'courier_status', 'Courier status update'
        CUSTOM = 'custom', 'Other tracking update'

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='tracking_events')
    stage = models.CharField(max_length=40, choices=Stage.choices, db_index=True)
    title = models.CharField(max_length=140)
    message = models.TextField()
    location = models.CharField(max_length=180, blank=True)
    tracking_code = models.CharField(max_length=120, blank=True)
    show_to_customer = models.BooleanField(default=True)
    notify_customer = models.BooleanField(default=True)
    email_sent_at = models.DateTimeField(null=True, blank=True)
    notification_error = models.CharField(max_length=255, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['created_at', 'id']

    def __str__(self):
        return f"{self.order.order_id}: {self.title}"


def default_visible_order_tracking_statuses():
    return [
        Order.StatusChoice.PENDING,
        Order.StatusChoice.PROCESSING,
        Order.StatusChoice.PACKAGING,
        Order.StatusChoice.READY_FOR_ADMIN,
        Order.StatusChoice.CONFIRMED,
        Order.StatusChoice.PICKUP,
        Order.StatusChoice.DELIVERED,
    ]


def default_visible_tracking_event_stages():
    return [value for value, _ in OrderTrackingEvent.Stage.choices]


class OrderTrackingSettings(models.Model):
    visible_order_statuses = models.JSONField(default=default_visible_order_tracking_statuses)
    visible_event_stages = models.JSONField(default=default_visible_tracking_event_stages)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Customer order tracking display settings'

    @classmethod
    def get_solo(cls):
        return cls.objects.get_or_create(pk=1)[0]
