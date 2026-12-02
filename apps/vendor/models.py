from django.db import models
from django.utils import timezone
from django.utils.text import slugify

from apps.accounts.models import Account


class VendorStore(models.Model):
    owner = models.OneToOneField(
        Account,
        on_delete=models.CASCADE,  # এখানে অবশ্যই on_delete হতে হবে
        related_name='store',
    )
    name = models.CharField(max_length=150)
    slug = models.SlugField(max_length=170, unique=True)
    account_holder_name = models.CharField(max_length=150, blank=True)
    bank_name = models.CharField(max_length=150, blank=True)
    bank_account_number = models.CharField(max_length=50, blank=True)
    bank_branch_name = models.CharField(max_length=150, blank=True)
    bank_routing_number = models.CharField(max_length=50, blank=True)
    mobile_banking_provider = models.CharField(max_length=50, blank=True)
    mobile_banking_number = models.CharField(max_length=20, blank=True)
    free_delivery_enabled = models.BooleanField(
        default=False,
        verbose_name="সেলার ফ্রি ডেলিভারি চালু?"
    )
    free_delivery_min_order_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0.00,
        blank=True,
        null=True,
        verbose_name="ফ্রি ডেলিভারির জন্য ন্যূনতম অর্ডার মূল্য (৳)"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Seller Store"
        verbose_name_plural = "Seller Stores"

    def __str__(self):
        return self.name

    @property
    def vendor(self):
        return self.owner

    @property
    def vendor_id(self):
        return self.owner_id


class VendorStoreFollow(models.Model):
    store = models.ForeignKey(
        VendorStore, on_delete=models.CASCADE, related_name='follows'
    )
    user = models.ForeignKey(
        Account, on_delete=models.CASCADE, related_name='followed_stores'
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['store', 'user'], name='unique_store_follower')
        ]
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.user} follows {self.store}"


# ==============================================================================
# 1. SUBSCRIPTION SYSTEM MODELS
# ==============================================================================

class SubscriptionPlan(models.Model):
    BILLING_CYCLE_CHOICES = [
        ('monthly', 'Monthly / মাসিক'),
        ('yearly', 'Yearly / বাৎসরিক'),
        ('lifetime', 'Lifetime / আজীবন'),
        ('custom', 'Custom Days / কাস্টম দিন'),
    ]

    name = models.CharField(max_length=100, verbose_name="প্ল্যানের নাম")
    slug = models.SlugField(max_length=120, unique=True, blank=True)
    badge_text = models.CharField(
        max_length=50, blank=True, null=True,
        verbose_name="ব্যাজ (যেমন: Popular, Best Value, Free)"
    )
    price = models.DecimalField(
        max_digits=10, decimal_places=2, default=0.00,
        verbose_name="প্ল্যান ফি (৳)"
    )
    billing_cycle = models.CharField(
        max_length=20,
        choices=BILLING_CYCLE_CHOICES,
        default='monthly',
        verbose_name="বিলিং চক্র"
    )
    duration_days = models.PositiveIntegerField(
        default=30,
        verbose_name="মেয়াদ (দিন - ০ দিলে আজীবন)"
    )
    product_limit = models.PositiveIntegerField(
        default=20,
        verbose_name="সর্বোচ্চ পণ্য আপলোড সীমা (০ দিলে আনলিমিটেড)"
    )
    commission_rate = models.DecimalField(
        max_digits=5, decimal_places=2, default=10.00,
        verbose_name="প্ল্যান কমিশন রেট (%)"
    )
    description = models.TextField(blank=True, null=True, verbose_name="সংক্ষিপ্ত বিবরণ")
    features = models.TextField(
        blank=True, null=True,
        verbose_name="ফিচারসমূহ (প্রতি লাইনে একটি করে ফিচার লিখুন)"
    )
    is_featured = models.BooleanField(default=False, verbose_name="হাইলাইটেড/পপুলার প্ল্যান?")
    is_active = models.BooleanField(default=True, verbose_name="সক্রিয়?")
    order = models.PositiveIntegerField(default=0, verbose_name="সিরিয়াল/অর্ডারিং")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['order', 'price']
        verbose_name = "Subscription Plan"
        verbose_name_plural = "Subscription Plans"

    def save(self, *args, **kwargs):
        if not self.slug:
            base_slug = slugify(self.name) or "plan"
            slug = base_slug
            counter = 1
            while SubscriptionPlan.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f"{base_slug}-{counter}"
                counter += 1
            self.slug = slug
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} (৳{self.price})"

    @property
    def is_free(self):
        return self.price <= 0

    @property
    def is_unlimited_products(self):
        return self.product_limit == 0

    @property
    def feature_list(self):
        if not self.features:
            return []
        return [f.strip() for f in self.features.splitlines() if f.strip()]


class SellerSubscription(models.Model):
    STATUS_CHOICES = [
        ('active', 'Active / সক্রিয়'),
        ('expired', 'Expired / মেয়াদোত্তীর্ণ'),
        ('suspended', 'Suspended / স্থগিত'),
        ('cancelled', 'Cancelled / বাতিল'),
    ]

    seller = models.OneToOneField(
        Account,
        on_delete=models.CASCADE,
        related_name='subscription',
        verbose_name="সেলার"
    )
    plan = models.ForeignKey(
        SubscriptionPlan,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='seller_subscriptions',
        verbose_name="সাবস্ক্রিপশন প্ল্যান"
    )
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='active',
        verbose_name="স্ট্যাটাস"
    )
    start_date = models.DateTimeField(default=timezone.now, verbose_name="শুরুর তারিখ")
    end_date = models.DateTimeField(
        blank=True, null=True,
        verbose_name="মেয়াদ শেষের তারিখ (খালি থাকলে আজীবন)"
    )
    custom_product_limit = models.PositiveIntegerField(
        null=True, blank=True,
        verbose_name="কাস্টম প্রোডাক্ট সীমা (প্ল্যানের ডিফল্ট ওভাররাইড)"
    )
    assigned_by = models.ForeignKey(
        Account,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='assigned_seller_subscriptions',
        verbose_name="অনুমোদনকারী অ্যাডমিন"
    )
    admin_notes = models.TextField(blank=True, null=True, verbose_name="অ্যাডমিন নোট")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Seller Subscription"
        verbose_name_plural = "Seller Subscriptions"

    def __str__(self):
        plan_name = self.plan.name if self.plan else "No Plan"
        return f"{self.seller.username} - {plan_name} ({self.get_status_display()})"

    @property
    def is_valid(self):
        if self.status != 'active':
            return False
        if self.end_date and self.end_date < timezone.now():
            return False
        return True

    @property
    def effective_product_limit(self):
        if self.custom_product_limit is not None:
            return self.custom_product_limit
        if self.plan:
            return self.plan.product_limit
        return 0

    @property
    def is_unlimited(self):
        return self.effective_product_limit == 0

    @property
    def days_remaining(self):
        if not self.end_date:
            return None
        now = timezone.now()
        if self.end_date < now:
            return 0
        return (self.end_date - now).days


# ==============================================================================
# 2. COMMISSION SYSTEM MODELS
# ==============================================================================

class CommissionSetting(models.Model):
    COMMISSION_TYPE_CHOICES = [
        ('percentage', 'Percentage / শতকরা (%)'),
        ('fixed', 'Fixed Amount / নির্দিষ্ট পরিমাণ (৳)'),
    ]

    default_type = models.CharField(
        max_length=20,
        choices=COMMISSION_TYPE_CHOICES,
        default='percentage',
        verbose_name="গ্লোবাল ডিফল্ট কমিশন টাইপ"
    )
    default_rate = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=10.00,
        verbose_name="গ্লোবাল ডিফল্ট কমিশন রেট (% বা ৳)"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Global Commission Setting"
        verbose_name_plural = "Global Commission Settings"

    def __str__(self):
        symbol = "%" if self.default_type == 'percentage' else "৳"
        return f"Global Default Commission: {self.default_rate}{symbol}"

    @classmethod
    def get_solo(cls):
        setting, _ = cls.objects.get_or_create(id=1)
        return setting


class CategoryCommission(models.Model):
    category = models.OneToOneField(
        'products.Category',
        on_delete=models.CASCADE,
        related_name='commission_setting',
        verbose_name="ক্যাটাগরি"
    )
    commission_type = models.CharField(
        max_length=20,
        choices=CommissionSetting.COMMISSION_TYPE_CHOICES,
        default='percentage',
        verbose_name="কমিশন টাইপ"
    )
    rate = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=10.00,
        verbose_name="কমিশন রেট (% বা ৳)"
    )
    is_active = models.BooleanField(default=True, verbose_name="সক্রিয়?")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Category Commission"
        verbose_name_plural = "Category Commissions"

    def __str__(self):
        symbol = "%" if self.commission_type == 'percentage' else "৳"
        return f"{self.category.name}: {self.rate}{symbol}"


class SellerCommissionOverride(models.Model):
    seller = models.OneToOneField(
        Account,
        on_delete=models.CASCADE,
        related_name='commission_override',
        verbose_name="সেলার"
    )
    commission_type = models.CharField(
        max_length=20,
        choices=CommissionSetting.COMMISSION_TYPE_CHOICES,
        default='percentage',
        verbose_name="কমিশন টাইপ"
    )
    rate = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        verbose_name="কাস্টম কমিশন রেট (% বা ৳)"
    )
    note = models.CharField(max_length=255, blank=True, null=True, verbose_name="নোট / চুক্তি রেফারেন্স")
    is_active = models.BooleanField(default=True, verbose_name="সক্রিয়?")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Seller Commission Override"
        verbose_name_plural = "Seller Commission Overrides"

    def __str__(self):
        symbol = "%" if self.commission_type == 'percentage' else "৳"
        return f"{self.seller.username}: {self.rate}{symbol}"


class SellerOrderCommission(models.Model):
    order = models.ForeignKey(
        'orders.Order',
        on_delete=models.CASCADE,
        related_name='seller_commissions',
        verbose_name="অর্ডার"
    )
    order_item = models.ForeignKey(
        'orders.OrderItem',
        on_delete=models.CASCADE,
        related_name='commission_records',
        verbose_name="অর্ডার আইটেম"
    )
    seller = models.ForeignKey(
        Account,
        on_delete=models.CASCADE,
        related_name='order_commissions',
        verbose_name="সেলার"
    )
    item_price = models.DecimalField(max_digits=10, decimal_places=2, verbose_name="একক মূল্য (৳)")
    quantity = models.PositiveIntegerField(default=1, verbose_name="পরিমাণ")
    total_item_amount = models.DecimalField(max_digits=10, decimal_places=2, verbose_name="মোট পণ্যের মূল্য (৳)")

    commission_source = models.CharField(
        max_length=50,
        choices=[
            ('seller_override', 'সেলার স্পেশাল রেট'),
            ('category', 'ক্যাটাগরি রেট'),
            ('subscription_plan', 'সাবস্ক্রিপশন প্ল্যান রেট'),
            ('global_default', 'গ্লোবাল ডিফল্ট রেট'),
        ],
        default='global_default',
        verbose_name="কমিশন সোর্স"
    )
    commission_type = models.CharField(max_length=20, default='percentage')
    applied_rate = models.DecimalField(max_digits=10, decimal_places=2, verbose_name="প্রযোজ্য কমিশন রেট")
    admin_commission_amount = models.DecimalField(
        max_digits=10, decimal_places=2, default=0.00,
        verbose_name="অ্যাডমিন কমিশন (৳)"
    )
    seller_earning_amount = models.DecimalField(
        max_digits=10, decimal_places=2, default=0.00,
        verbose_name="সেলার নেট আর্নিংস (৳)"
    )
    is_settled = models.BooleanField(default=False, verbose_name="সেলারকে পরিশোধিত?")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = "Seller Order Commission"
        verbose_name_plural = "Seller Order Commissions"

    def __str__(self):
        return f"Order #{self.order.order_id} - {self.seller.username} (Admin: ৳{self.admin_commission_amount}, Seller: ৳{self.seller_earning_amount})"
