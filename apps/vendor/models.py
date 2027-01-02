from django.db import models
from django.utils import timezone
from django.utils.text import slugify

from apps.accounts.models import Account


class VendorStore(models.Model):
    class Country(models.TextChoices):
        BD = 'BD', 'Bangladesh (BD)'
        US = 'US', 'United States (USA)'

    class KYCStatus(models.TextChoices):
        NOT_SUBMITTED = 'NOT_SUBMITTED', 'Not Submitted'
        PENDING = 'PENDING', 'Pending Review'
        VERIFIED = 'VERIFIED', 'Verified'
        REJECTED = 'REJECTED', 'Rejected'

    class PayoutCurrency(models.TextChoices):
        BDT = 'BDT', 'Bangladeshi Taka (BDT)'
        USD = 'USD', 'US Dollar (USD)'

    class PayoutMethod(models.TextChoices):
        BANK = 'bank', 'Bank Transfer (BD)'
        MFS = 'mfs', 'Mobile Banking / MFS (bKash, Nagad, Rocket)'
        ACH = 'ach', 'USA ACH Bank Transfer'
        PAYPAL_STRIPE = 'paypal_stripe', 'PayPal / Stripe'

    owner = models.OneToOneField(
        Account,
        on_delete=models.CASCADE,  # এখানে অবশ্যই on_delete হতে হবে
        related_name='store',
    )
    name = models.CharField(max_length=150)
    slug = models.SlugField(max_length=170, unique=True)
    logo = models.ImageField(upload_to='vendor_stores/logos/', blank=True, null=True, verbose_name="Store Logo")
    banner = models.ImageField(upload_to='vendor_stores/banners/', blank=True, null=True, verbose_name="Store Banner")
    promo_banner_1 = models.ImageField(upload_to='vendor_stores/banners/', blank=True, null=True, verbose_name="Middle Banner 1")
    promo_banner_2 = models.ImageField(upload_to='vendor_stores/banners/', blank=True, null=True, verbose_name="Middle Banner 2")
    country = models.CharField(
        max_length=2,
        choices=Country.choices,
        default=Country.BD,
        db_index=True,
        verbose_name="ভেন্ডরের দেশ (BD / USA)"
    )
    payout_currency = models.CharField(
        max_length=3,
        choices=PayoutCurrency.choices,
        default=PayoutCurrency.BDT,
        verbose_name="পেআউট কারেন্সি"
    )
    preferred_payout_method = models.CharField(
        max_length=20,
        choices=PayoutMethod.choices,
        blank=True,
        default='',
        verbose_name="Preferred Payout Gateway",
    )
    kyc_status = models.CharField(
        max_length=20,
        choices=KYCStatus.choices,
        default=KYCStatus.NOT_SUBMITTED,
        db_index=True,
        verbose_name="KYC ভেরিফিকেশন স্ট্যাটাস"
    )
    kyc_submitted_at = models.DateTimeField(null=True, blank=True)
    kyc_verified_at = models.DateTimeField(null=True, blank=True)
    kyc_verified_by = models.ForeignKey(
        Account,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='verified_vendor_stores',
    )
    kyc_rejection_reason = models.TextField(blank=True)

    # Bangladesh (BD) KYC & Address Fields
    nid_number = models.CharField(max_length=50, blank=True, verbose_name="NID নম্বর")
    nid_front_document = models.FileField(upload_to='vendor_kyc/bd/', blank=True, null=True, verbose_name="NID সামনের অংশ")
    nid_back_document = models.FileField(upload_to='vendor_kyc/bd/', blank=True, null=True, verbose_name="NID পেছনের অংশ")
    trade_license_number = models.CharField(max_length=80, blank=True, verbose_name="ট্রেড লাইসেন্স নম্বর")
    trade_license_document = models.FileField(upload_to='vendor_kyc/bd/', blank=True, null=True, verbose_name="ট্রেড লাইসেন্স ডকুমেন্ট")
    tin_number = models.CharField(max_length=50, blank=True, verbose_name="TIN / BIN নম্বর")
    bd_district = models.CharField(max_length=100, blank=True, verbose_name="জেলা")
    bd_city = models.CharField(max_length=100, blank=True, verbose_name="শহর / থানা")
    bd_address = models.TextField(blank=True, verbose_name="বাংলাদেশ ঠিকানা")

    # USA (US) KYC & Address Fields
    ein_or_ssn_last4 = models.CharField(max_length=30, blank=True, verbose_name="EIN / SSN (Last 4)")
    us_business_license_document = models.FileField(upload_to='vendor_kyc/us/', blank=True, null=True, verbose_name="US Business / LLC Document")
    us_gov_id_document = models.FileField(upload_to='vendor_kyc/us/', blank=True, null=True, verbose_name="US Driver License / Passport")
    us_street_address = models.CharField(max_length=255, blank=True, verbose_name="US Street Address")
    us_city = models.CharField(max_length=100, blank=True, verbose_name="US City")
    us_state = models.CharField(max_length=50, blank=True, verbose_name="US State")
    us_zip_code = models.CharField(max_length=20, blank=True, verbose_name="US ZIP Code")
    ach_routing_number = models.CharField(max_length=50, blank=True, verbose_name="ACH Routing Number")
    ach_account_number = models.CharField(max_length=50, blank=True, verbose_name="ACH Account Number")
    us_payout_email = models.EmailField(blank=True, verbose_name="PayPal / Stripe Payout Email")

    # BD Bank & Mobile Banking Payout Fields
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

    def save(self, *args, **kwargs):
        from apps.products.image_utils import BANNER_MAX, LOGO_MAX, optimize_model_images

        optimize_model_images(self, [
            ('logo', LOGO_MAX),
            ('banner', BANNER_MAX),
            ('promo_banner_1', BANNER_MAX),
            ('promo_banner_2', BANNER_MAX),
        ])
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name

    @property
    def vendor(self):
        return self.owner

    @property
    def vendor_id(self):
        return self.owner_id

    @property
    def kyc_checklist(self):
        if self.country == self.Country.US:
            return [
                ('EIN / SSN (Last 4)', bool(self.ein_or_ssn_last4)),
                ('US Business / LLC Doc', bool(self.us_business_license_document)),
                ('US Gov ID / Passport', bool(self.us_gov_id_document)),
                ('US Street Address', bool(self.us_street_address)),
                ('US City / State / ZIP', bool(self.us_city and self.us_state and self.us_zip_code)),
                ('ACH or PayPal/Stripe Payout', bool((self.ach_routing_number and self.ach_account_number) or self.us_payout_email)),
            ]
        return [
            ('NID Number', bool(self.nid_number)),
            ('NID Front Doc', bool(self.nid_front_document)),
            ('NID Back Doc', bool(self.nid_back_document)),
            ('Trade License Number', bool(self.trade_license_number)),
            ('Trade License Doc', bool(self.trade_license_document)),
            ('BD Address / District', bool(self.bd_address or self.bd_district)),
        ]

    @property
    def kyc_completion_percent(self):
        items = self.kyc_checklist
        if not items:
            return 0
        done = sum(1 for _, ok in items if ok)
        return round((done / len(items)) * 100)

    @property
    def kyc_missing_items(self):
        return [label for label, ok in self.kyc_checklist if not ok]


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
        ('monthly', 'Monthly'),
        ('yearly', 'Yearly'),
        ('lifetime', 'Lifetime'),
        ('custom', 'Custom Days'),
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
    def price_usd(self):
        from apps.products.models import DeliverySettings
        rate = DeliverySettings.get_bdt_per_usd_rate()
        return round(float(self.price or 0) / rate, 2) if rate else 0.0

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
        ('active', 'Active'),
        ('expired', 'Expired'),
        ('suspended', 'Suspended'),
        ('cancelled', 'Cancelled'),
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
    min_withdrawal_usd = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=50.00,
        verbose_name="Minimum Withdrawal (USD)",
    )
    min_withdrawal_bdt = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=1000.00,
        verbose_name="Minimum Withdrawal (BDT)",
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


class SellerWithdrawalRequest(models.Model):
    class Currency(models.TextChoices):
        USD = 'USD', 'US Dollar (USD)'
        BDT = 'BDT', 'Bangladeshi Taka (BDT)'

    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        PAID = 'paid', 'Paid'
        REJECTED = 'rejected', 'Rejected'

    seller = models.ForeignKey(
        Account,
        on_delete=models.CASCADE,
        related_name='withdrawal_requests',
        verbose_name="Seller",
    )
    store = models.ForeignKey(
        VendorStore,
        on_delete=models.CASCADE,
        related_name='withdrawal_requests',
        verbose_name="Store",
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2, verbose_name="Amount")
    currency = models.CharField(
        max_length=3,
        choices=Currency.choices,
        default=Currency.BDT,
        verbose_name="Currency",
    )
    payout_method = models.CharField(
        max_length=20,
        choices=VendorStore.PayoutMethod.choices,
        verbose_name="Payout Method",
    )
    payout_details_snapshot = models.JSONField(
        default=dict,
        blank=True,
        verbose_name="Payout Details Snapshot",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
        verbose_name="Status",
    )
    transaction_reference = models.CharField(max_length=255, blank=True, verbose_name="Transaction Reference")
    admin_note = models.TextField(blank=True, verbose_name="Admin Note")
    requested_at = models.DateTimeField(auto_now_add=True, verbose_name="Requested At")
    processed_at = models.DateTimeField(null=True, blank=True, verbose_name="Processed At")
    processed_by = models.ForeignKey(
        Account,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='processed_withdrawals',
        verbose_name="Processed By",
    )

    class Meta:
        ordering = ['-requested_at']
        verbose_name = "Seller Withdrawal Request"
        verbose_name_plural = "Seller Withdrawal Requests"

    def __str__(self):
        return f"Withdrawal #{self.pk} - {self.seller.username} ({self.amount} {self.currency}, {self.status})"

    @property
    def snapshot_items(self):
        labels = {
            'payout_method_label': 'Payout Method',
            'payout_method': 'Payout Method Code',
            'country': 'Country',
            'payout_currency': 'Payout Currency',
            'account_holder_name': 'Account Holder Name',
            'bank_name': 'Bank Name',
            'bank_account_number': 'Bank Account Number',
            'bank_branch_name': 'Branch Name',
            'bank_routing_number': 'Routing Number',
            'mobile_banking_provider': 'MFS Provider',
            'mobile_banking_number': 'MFS Number',
            'ach_routing_number': 'ACH Routing Number',
            'ach_account_number': 'ACH Account Number',
            'us_bank_name': 'US Bank Name',
            'us_payout_email': 'PayPal / Stripe Email',
        }
        rows = []
        for key, value in (self.payout_details_snapshot or {}).items():
            if value in (None, ''):
                continue
            rows.append((labels.get(key, key.replace('_', ' ').title()), value))
        return rows
