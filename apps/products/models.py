import hashlib
import re
import unicodedata
import uuid
from decimal import Decimal
from functools import cached_property

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.urls import reverse
from django.utils.html import strip_tags
from django.utils.text import slugify

from .image_utils import BANNER_MAX, LOGO_MAX, PRODUCT_MAX, optimize_model_images

# 1. Category Model


def _unicode_slugify(value):
    value = unicodedata.normalize("NFKC", str(value)).lower()
    value = "".join(
        character
        for character in value
        if unicodedata.category(character)[0] in {"L", "M", "N"}
        or character in "_-"
        or character.isspace()
    )
    return re.sub(r"[-\s]+", "-", value).strip("-_")


def validate_unicode_product_slug(value):
    if any(
        unicodedata.category(character)[0] not in {"L", "M", "N"}
        and character not in "_-"
        for character in value
    ):
        raise ValidationError(
            "Enter a valid slug consisting of Unicode letters, numbers, marks, underscores, or hyphens."
        )


# যদি অ্যাট্রিবিউট মডেল আলাদা থাকে (যেমন: Fabric, Liter, Color ইত্যাদি)
class Attribute(models.Model):
    name = models.CharField(max_length=100, verbose_name="অ্যাট্রিবিউট নাম")

    def __str__(self):
        return self.name


class Category(models.Model):
    TYPE_CHOICES = (
        ('physical', 'Physical'),
        ('digital', 'Digital'),
    )

    MENU_GROUPS = (
            ('none', 'None / Unassigned'),  # <--- মেনু থেকে সরাতে এটি ব্যবহার হবে
            ('header', 'Header Menu'),
            ('footer_1', 'Footer 1'),
            ('footer_2', 'Footer 2'),
            ('footer_3', 'Footer 3'),
            ('footer_4', 'Footer 4'),
            ('all_categories', 'All Categories Menu'),
        )

    # ১. সাধারণ তথ্য
    name = models.CharField(max_length=255, null=True, blank=True, verbose_name="ক্যাটাগরির নাম")
    category_type = models.CharField(max_length=20, choices=TYPE_CHOICES, default='physical', verbose_name="ক্যাটাগরি টাইপ")
    parent = models.ForeignKey(
        'self',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='subcategories',
        verbose_name="প্যারেন্ট ক্যাটাগরি"
    )
    order = models.PositiveIntegerField(default=0, verbose_name="অর্ডারিং নাম্বার (Ordering Number)")

    # ২. ব্যানার ও ইমেজ ফিল্ডসমূহ
    banner = models.ImageField(upload_to='category/banners/', null=True, blank=True, verbose_name="ব্যানার (Banner)")
    icon = models.FileField(upload_to='category/icons/', null=True, blank=True, verbose_name="আইকন (Icon - SVG/PNG)")
    cover_image = models.ImageField(upload_to='category/covers/', null=True, blank=True, verbose_name="কভার ইমেজ (Cover Image)")

    # ৩. SEO মেটা ফিল্ডসমূহ
    meta_title = models.CharField(max_length=255, blank=True, null=True, verbose_name="মেটা টাইটেল")
    meta_description = models.TextField(blank=True, null=True, verbose_name="মেটা ডেসক্রিপশন")
    meta_keywords = models.CharField(max_length=500, blank=True, null=True, verbose_name="মেটা কীওয়ার্ড (কমা দিয়ে আলাদা করুন)")
    slug = models.SlugField(max_length=255, unique=True, blank=True, verbose_name="স্লাগ")

    # ৪. ফিল্টারিং অ্যাট্রিবিউটস (Multiple Select)
    filtering_attributes = models.ManyToManyField(Attribute, blank=True, related_name='categories', verbose_name="ফিল্টারিং অ্যাট্রিবিউটস")

    # অতিরিক্ত প্রজেক্ট কনফিগারেশন
    menu_group = models.CharField(
            max_length=50,
            choices=MENU_GROUPS,
            default='all_categories',
            null=True,
            blank=True,
            verbose_name="মেনু গ্রুপ"
        )

    is_active = models.BooleanField(default=True, verbose_name="সক্রিয়")
    created_at = models.DateTimeField(auto_now_add=True)

    @classmethod
    def get_descendant_ids_for_ids(cls, seed_ids, include_self=True):
        seed_list = [cid for cid in seed_ids if cid]
        if not seed_list:
            return []
        ids = list(seed_list) if include_self else []
        seen = set(seed_list)
        queue = list(seed_list)
        while queue:
            children = list(cls.objects.filter(parent_id__in=queue, is_active=True).values_list('id', flat=True))
            next_q = [cid for cid in children if cid not in seen]
            ids.extend(next_q)
            seen.update(next_q)
            queue = next_q
        return ids

    @classmethod
    def get_descendant_ids_for_slugs(cls, slugs, include_self=True):
        seed_ids = list(cls.objects.filter(slug__in=list(slugs), is_active=True).values_list('id', flat=True))
        return cls.get_descendant_ids_for_ids(seed_ids, include_self=include_self)

    def get_descendant_ids(self, include_self=True):
        return self.__class__.get_descendant_ids_for_ids([self.pk], include_self=include_self)

    def save(self, *args, **kwargs):
        # স্লাগ ও মেটা টাইটেল অটো জেনারেট
        if not self.slug:
            base_slug = slugify(self.name, allow_unicode=True) if self.name else "category"
            if not base_slug:
                base_slug = slugify(self.name) if self.name else "category"
            if not base_slug:
                base_slug = "category"
            slug = base_slug
            counter = 1
            while Category.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f"{base_slug}-{counter}"
                counter += 1
            self.slug = slug
        else:
            base_slug = slugify(self.slug, allow_unicode=True) or slugify(self.slug) or "category"
            slug = base_slug
            counter = 1
            while Category.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f"{base_slug}-{counter}"
                counter += 1
            self.slug = slug

        if not self.meta_title:
            self.meta_title = self.name or ""

        optimize_model_images(self, [
            ('banner', BANNER_MAX),
            ('cover_image', BANNER_MAX),
        ])
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name

    @property
    def actual_weight_kg(self):
        if self.actual_weight is None:
            return Decimal('0.000')
        factors = {
            'kg': Decimal(1),
            'g': Decimal('0.001'),
            'lb': Decimal('0.453592'),
            'oz': Decimal('0.0283495'),
        }
        unit = getattr(self, 'weight_unit', None) or (self.product.weight_unit if self.product_id else 'kg')
        return (self.actual_weight * factors.get(unit, Decimal(1))).quantize(Decimal('0.001'))

    @property
    def effective_weight_kg(self):
        """Return actual weight in kg, or parse weight from selected ShippingRatePlan."""
        w_kg = self.actual_weight_kg
        if w_kg and w_kg > 0:
            return w_kg
        plan = getattr(self, 'shipping_rate_plan', None)
        if plan:
            import re
            name_str = (plan.name or '').lower()
            matches = re.findall(r'(\d+(?:\.\d+)?)\s*(kg|g|lb|lbs)', name_str)
            if matches:
                val_str, unit = matches[-1]
                val = Decimal(val_str)
                if unit == 'g':
                    return (val * Decimal('0.001')).quantize(Decimal('0.001'))
                if unit in ('lb', 'lbs'):
                    return (val * Decimal('0.453592')).quantize(Decimal('0.001'))
                return val.quantize(Decimal('0.001'))
            if plan.weight_to_kg and plan.weight_to_kg > 0:
                return Decimal(str(plan.weight_to_kg)).quantize(Decimal('0.001'))
        return Decimal('0.000')

    @property
    def weight_lbs(self):
        """Convert product weight from kg to pounds (1 kg = 2.20462 lbs)."""
        kg = self.effective_weight_kg
        if not kg or kg <= 0:
            return Decimal('0.00')
        return (kg * Decimal('2.20462')).quantize(Decimal('0.001'))

    @property
    def volumetric_weight_kg(self):
        if not (self.carton_length and self.carton_width and self.carton_height):
            return Decimal('0.000')
        dim_unit = getattr(self, 'dimension_unit', None) or (self.product.dimension_unit if self.product_id else 'cm')
        factor = Decimal('2.54') if dim_unit == 'in' else Decimal(1)
        l_cm = self.carton_length * factor
        w_cm = self.carton_width * factor
        h_cm = self.carton_height * factor
        return ((l_cm * w_cm * h_cm) / Decimal(5000)).quantize(Decimal('0.001'))

    @property
    def chargeable_weight_kg(self):
        return max(self.actual_weight_kg, self.volumetric_weight_kg)

    @property
    def effective_profit_margin_percent(self):
        """Resolve platform profit margin from product override, seller/category commission, subscription plan, or global commission."""
        if self.profit_margin_percent is not None:
            return self.profit_margin_percent
        from apps.vendor.models import (
            CategoryCommission,
            CommissionSetting,
            SellerCommissionOverride,
            SellerSubscription,
        )
        if self.vendor_id:
            override = SellerCommissionOverride.objects.filter(seller_id=self.vendor_id).first()
            if override:
                return override.commission_value
            sub = SellerSubscription.objects.filter(seller_id=self.vendor_id, status='active').select_related('plan').first()
            if sub and sub.plan:
                return sub.plan.commission_rate
        if self.category_id:
            cat_comm = CategoryCommission.objects.filter(category_id=self.category_id).first()
            if cat_comm:
                return cat_comm.commission_value
        return CommissionSetting.get_solo().default_rate

    def get_absolute_url(self):
        return reverse('category_detail', kwargs={'slug': self.slug})

    class Meta:
        verbose_name = "Category"
        verbose_name_plural = "Categories"
        ordering = ['order', 'name']



from django.db import models


# 1. Collection Model
class Collection(models.Model):
    name = models.CharField(max_length=255, verbose_name="কালেকশনের নাম")
    slug = models.SlugField(max_length=255, unique=True, blank=True)

    class Meta:
        verbose_name = "কালেকশন"
        verbose_name_plural = "কালেকশনসমূহ"

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


# 2. Brand Model (নতুন যুক্ত করা হয়েছে)
class Brand(models.Model):
    name = models.CharField(max_length=255, verbose_name="ব্র্যান্ডের নাম")
    slug = models.SlugField(max_length=255, unique=True, blank=True)
    logo = models.ImageField(upload_to='brands/', blank=True, null=True, verbose_name="ব্র্যান্ড লোগো")

    class Meta:
        verbose_name = "ব্র্যান্ড"
        verbose_name_plural = "ব্র্যান্ডসমূহ"
        ordering = ['name']

    def save(self, *args, **kwargs):
        if not self.slug:
            base_slug = slugify(self.name)
            slug = base_slug
            counter = 1
            while Brand.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f"{base_slug}-{counter}"
                counter += 1
            self.slug = slug
        optimize_model_images(self, [('logo', LOGO_MAX)])
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class Size(models.Model):
    name = models.CharField(max_length=100, unique=True, verbose_name="সাইজের নাম")
    order = models.PositiveIntegerField(default=0, verbose_name="ক্রম / Sort Order")

    class Meta:
        verbose_name = "সাইজ"
        verbose_name_plural = "সাইজসমূহ"
        ordering = ["order", "name"]

    def __str__(self):
        return self.name


class Color(models.Model):
    name = models.CharField(max_length=100, unique=True, verbose_name="কালারের নাম")
    hex_code = models.CharField(max_length=50, default="#000000", verbose_name="কালার হেক্স কোড")
    order = models.PositiveIntegerField(default=0, verbose_name="ক্রম / Sort Order")

    class Meta:
        verbose_name = "কালার"
        verbose_name_plural = "কালারসমূহ"
        ordering = ["order", "name"]

    def __str__(self):
        return f"{self.name} ({self.hex_code})"




from django.db import models


class DeliverySettings(models.Model):
    inside_dhaka_charge = models.DecimalField(
        max_digits=8, decimal_places=2, default=60.00,
        verbose_name="ঢাকার ভেতরে ডেলিভারি চার্জ (৳)",
    )
    outside_dhaka_charge = models.DecimalField(
        max_digits=8, decimal_places=2, default=120.00,
        verbose_name="ঢাকার বাইরে ডেলিভারি চার্জ (৳)",
    )
    free_weight_limit_kg = models.DecimalField(
        max_digits=6, decimal_places=2, default=1.00,
        verbose_name="বেস চার্জে ফ্রি ওজন সীমা (kg)",
    )
    extra_per_kg_inside_dhaka = models.DecimalField(
        max_digits=8, decimal_places=2, default=0.00,
        verbose_name="ঢাকার ভেতরে অতিরিক্ত প্রতি kg চার্জ (৳)",
    )
    extra_per_kg_outside_dhaka = models.DecimalField(
        max_digits=8, decimal_places=2, default=0.00,
        verbose_name="ঢাকার বাইরে অতিরিক্ত প্রতি kg চার্জ (৳)",
    )
    bdt_per_usd_rate = models.DecimalField(
        max_digits=10, decimal_places=2, default=120.00,
        verbose_name="১ USD = কত BDT (Exchange Rate)",
    )
    usa_domestic_base_charge_usd = models.DecimalField(
        max_digits=8, decimal_places=2, default=8.00,
        verbose_name="USA Domestic Base Charge ($)",
    )
    usa_domestic_per_kg_usd = models.DecimalField(
        max_digits=8, decimal_places=2, default=2.50,
        verbose_name="USA Domestic Extra Per kg ($)",
    )
    bd_to_usa_base_charge_usd = models.DecimalField(
        max_digits=8, decimal_places=2, default=15.00,
        verbose_name="BD → USA International Base Charge ($)",
    )
    bd_to_usa_per_kg_usd = models.DecimalField(
        max_digits=8, decimal_places=2, default=12.00,
        verbose_name="BD → USA International Extra Per kg ($)",
    )

    class Meta:
        verbose_name = "Delivery Settings"
        verbose_name_plural = "Delivery Settings"

    @classmethod
    def get_bdt_per_usd_rate(cls):
        from django.core.cache import cache
        rate = cache.get('deshdoor_bdt_per_usd_rate')
        if rate is None:
            val = cls.objects.values_list('bdt_per_usd_rate', flat=True).first()
            rate = float(val) if val and float(val) > 0 else 120.0
            cache.set('deshdoor_bdt_per_usd_rate', rate, 60)
        return rate

    def save(self, *args, **kwargs):
        from django.core.cache import cache
        self.pk = 1
        super().save(*args, **kwargs)
        cache.delete('deshdoor_bdt_per_usd_rate')

    def __str__(self):
        return "Global Delivery Charges"


class ShippingRatePlan(models.Model):
    """Named weight-tier shipping rate plans (e.g. 1kg, 5kg, 10kg, 20kg) selectable per product."""

    class Zone(models.TextChoices):
        BD_TO_USA = 'bd_to_usa', 'BD → USA International ($)'
        USA_DOMESTIC = 'usa_domestic', 'USA Domestic ($)'

    name = models.CharField(max_length=120, verbose_name="রেট প্ল্যানের নাম (যেমন: 5kg Cargo Rate)")
    shipping_zone = models.CharField(
        max_length=20,
        choices=Zone.choices,
        default=Zone.BD_TO_USA,
        db_index=True,
    )
    weight_from_kg = models.DecimalField(
        max_digits=8, decimal_places=3, default=Decimal('0.000'),
        verbose_name="শুরুর ওজন (kg)",
    )
    weight_to_kg = models.DecimalField(
        max_digits=8, decimal_places=3, default=Decimal('1.000'),
        verbose_name="শেষ ওজন (kg)",
    )
    base_charge_usd = models.DecimalField(
        max_digits=8, decimal_places=2, default=Decimal('15.00'),
        verbose_name="বেস চার্জ ($ USD)",
    )
    extra_per_kg_usd = models.DecimalField(
        max_digits=8, decimal_places=2, default=Decimal('10.00'),
        verbose_name="অতিরিক্ত প্রতি kg চার্জ ($ USD)",
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['shipping_zone', 'weight_from_kg', 'weight_to_kg', 'name']
        verbose_name = "Shipping Rate Plan"
        verbose_name_plural = "Shipping Rate Plans"

    def __str__(self):
        rate = DeliverySettings.get_bdt_per_usd_rate()
        bdt_val = round(float(self.base_charge_usd or 0) * rate, 0)
        return f"{self.name} — ${self.base_charge_usd} (৳{bdt_val:.0f})"

    @property
    def weight_from_lbs(self):
        """Range start weight converted from kg to pounds (1 kg = 2.20462 lbs)."""
        return (Decimal(str(self.weight_from_kg or 0)) * Decimal('2.20462')).quantize(Decimal('0.001'))

    @property
    def weight_to_lbs(self):
        """Range end weight converted from kg to pounds (1 kg = 2.20462 lbs)."""
        if not self.weight_to_kg:
            return Decimal('0.000')
        return (Decimal(str(self.weight_to_kg)) * Decimal('2.20462')).quantize(Decimal('0.001'))


class Tag(models.Model):
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=120, unique=True, blank=True)
    meta_title = models.CharField(max_length=255, blank=True, null=True, verbose_name="Meta Title")
    meta_description = models.TextField(blank=True, null=True, verbose_name="Meta Description")

    class Meta:
        ordering = ['name']

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.name, allow_unicode=True) or 'tag'
            slug = base
            suffix = 1
            while Tag.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f'{base}-{suffix}'
                suffix += 1
            self.slug = slug
        else:
            base = slugify(self.slug, allow_unicode=True) or slugify(self.slug) or 'tag'
            slug = base
            suffix = 1
            while Tag.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f'{base}-{suffix}'
                suffix += 1
            self.slug = slug

        if not self.meta_title:
            self.meta_title = self.name or ""

        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class Product(models.Model):
    class StatusChoice(models.TextChoices):
        PUBLISHED = 'published', 'Published'
        PENDING_APPROVAL = 'pending_approval', 'Pending Approval'
        REJECTED = 'rejected', 'Rejected'
        SCHEDULED = 'scheduled', 'Scheduled'
        INACTIVE = 'inactive', 'Inactive'
        DRAFT = 'draft', 'Draft'

    class ProductIDType(models.TextChoices):
        ISBN = 'isbn', 'ISBN'
        UPC = 'upc', 'UPC'
        EAN = 'ean', 'EAN'
        GTIN = 'gtin', 'GTIN'

    class ShippingType(models.TextChoices):
        SELLER = 'seller', 'Fulfilled by Seller'
        COMPANY = 'company', 'Fulfilled by Company'

    vendor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='products',
        verbose_name="সেলার"
    )
    category = models.ForeignKey(
        'Category',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='products',
        verbose_name="ক্যাটাগরি"
    )
    tag_entries = models.ManyToManyField('Tag', blank=True, related_name='products')
    collection = models.ForeignKey(
        'Collection',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='products',
        verbose_name="কালেকশন"
    )
    brand = models.ForeignKey(
        'Brand',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='products',
        verbose_name="ব্র্যান্ড"
    )

    title = models.CharField(max_length=255, verbose_name="প্রোডাক্টের নাম")
    title_bn = models.CharField(
        max_length=255,
        blank=True,
        null=True,
        verbose_name="Product Title (Bangla)",
    )
    slug = models.CharField(
        max_length=255,
        blank=True,
        validators=[validate_unicode_product_slug],
        verbose_name="কাস্টম স্লাগ",
    )
    sku = models.CharField(max_length=100, unique=True, blank=True, null=True, verbose_name="SKU")
    barcode = models.CharField(max_length=100, unique=True, blank=True, null=True, verbose_name="Barcode")
    hs_code = models.CharField(
        max_length=12,
        blank=True,
        validators=[
            RegexValidator(
                regex=r'^[0-9]{6,12}$',
                message="Enter a valid HS Code containing 6 to 12 digits.",
            )
        ],
        verbose_name="HS Code",
        help_text="Enter the verified tariff code for this product and destination country.",
    )

    wattage = models.CharField(max_length=50, blank=True, null=True, verbose_name="ওয়াটেজ (Wattage)")
    color_family = models.CharField(max_length=50, blank=True, null=True, verbose_name="কালার ফ্যামিলি")
    warranty_period = models.CharField(max_length=100, blank=True, null=True, verbose_name="ওয়ারেন্টি সময়কাল")
    warranty_type = models.CharField(max_length=100, blank=True, null=True, verbose_name="ওয়ারেন্টি টাইপ")
    delivery_option = models.CharField(max_length=100, blank=True, null=True, verbose_name="ডেলিভারি অপশন")
    shipped_from = models.CharField(max_length=100, blank=True, null=True, verbose_name="কোথা থেকে শিপ করা হবে")

    short_description = models.TextField(blank=True, null=True, verbose_name="সংক্ষিপ্ত বিবরণ")
    description = models.TextField(verbose_name="বিস্তারিত বিবরণ")

    # বেস প্রাইস
    price = models.DecimalField(max_digits=10, decimal_places=2, verbose_name="বেস প্রাইস (মূল মূল্য)")
    old_price = models.DecimalField(max_digits=10, decimal_places=2, blank=True, null=True, verbose_name="ডিসকাউন্টেড মূল্য")
    charge_tax = models.BooleanField(default=True, verbose_name="চার্জ ট্যাক্স")

    # ডেলিভারি চার্জ ও ফ্রি ডেলিভারি
    delivery_charge_inside_dhaka = models.DecimalField(
        max_digits=8, decimal_places=2, blank=True, null=True,
        verbose_name="ঢাকার ভেতরে ডেলিভারি চার্জ (৳)",
        help_text="খালি রাখলে Global Delivery Settings-এর চার্জ প্রযোজ্য হবে।",
    )
    delivery_charge_outside_dhaka = models.DecimalField(
        max_digits=8, decimal_places=2, blank=True, null=True,
        verbose_name="ঢাকার বাইরে ডেলিভারি চার্জ (৳)",
        help_text="খালি রাখলে Global Delivery Settings-এর চার্জ প্রযোজ্য হবে।",
    )
    is_free_delivery = models.BooleanField(
        default=False,
        verbose_name="ফ্রি ডেলিভারি প্রযোজ্য?"
    )
    shipping_rate_plan = models.ForeignKey(
        ShippingRatePlan,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='products',
        verbose_name="শিপিং রেট প্ল্যান (1kg / 5kg / 10kg / 20kg)",
    )
    free_delivery_threshold = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0.00,
        blank=True,
        null=True,
        verbose_name="প্রোডাক্ট ফ্রি ডেলিভারির ন্যূনতম মূল্য (৳)"
    )

    # পেমেন্ট মেথড
    cash_on_delivery = models.BooleanField(default=True, verbose_name="ক্যাশ অন ডেলিভারি প্রযোজ্য?")
    online_payment = models.BooleanField(default=True, verbose_name="অনলাইন পেমেন্ট প্রযোজ্য?")

    stock_qty = models.PositiveIntegerField(
        blank=True,
        null=True,
        default=None,
        verbose_name="স্টক পরিমাণ (QTY)",
    )
    product_in_transit = models.PositiveIntegerField(default=0, verbose_name="ট্রানজিটে আছে")
    is_in_stock = models.BooleanField(default=True, verbose_name="স্টকে আছে কিনা")

    product_id_type = models.CharField(
        max_length=20,
        choices=ProductIDType.choices,
        default=ProductIDType.ISBN,
        verbose_name="প্রোডাক্ট আইডি টাইপ"
    )
    product_id_number = models.CharField(max_length=100, blank=True, null=True, verbose_name="প্রোডাক্ট আইডি নম্বর")

    shipping_type = models.CharField(
        max_length=20,
        choices=ShippingType.choices,
        default=ShippingType.SELLER,
        verbose_name="শিপিং টাইপ"
    )
    is_global_delivery = models.BooleanField(default=False, verbose_name="গ্লোবাল ডেলিভারি?")

    is_fragile = models.BooleanField(default=False, verbose_name="ভাঙচুর যোগ্য (Fragile)")
    is_biodegradable = models.BooleanField(default=False, verbose_name="জৈব পচনশীল (Biodegradable)")
    is_frozen = models.BooleanField(default=False, verbose_name="ফ্রোজেন প্রোডাক্ট")
    expiry_date = models.DateField(blank=True, null=True, verbose_name="মেয়াদোত্তীর্ণের তারিখ")

    # আসল ওজন ও কার্টনের মাপ (Shipping Weight & Carton Dimensions)
    WEIGHT_UNIT_CHOICES = (
        ('kg', 'kg'),
        ('g', 'g'),
        ('lb', 'lb'),
        ('oz', 'oz'),
    )
    DIMENSION_UNIT_CHOICES = (
        ('cm', 'cm'),
        ('in', 'inch'),
    )
    actual_weight = models.DecimalField(
        max_digits=10, decimal_places=3, blank=True, null=True, verbose_name="আসল ওজন (Actual Weight)"
    )
    weight_unit = models.CharField(
        max_length=5, choices=WEIGHT_UNIT_CHOICES, default='kg', verbose_name="ওজনের একক"
    )
    carton_length = models.DecimalField(
        max_digits=10, decimal_places=2, blank=True, null=True, verbose_name="কার্টনের দৈর্ঘ্য (Length)"
    )
    carton_width = models.DecimalField(
        max_digits=10, decimal_places=2, blank=True, null=True, verbose_name="কার্টনের প্রস্থ (Width)"
    )
    carton_height = models.DecimalField(
        max_digits=10, decimal_places=2, blank=True, null=True, verbose_name="কার্টনের উচ্চতা (Height)"
    )
    dimension_unit = models.CharField(
        max_length=5, choices=DIMENSION_UNIT_CHOICES, default='cm', verbose_name="মাপের একক"
    )

    image = models.ImageField(upload_to='products/', verbose_name="প্রধান ছবি (Thumbnail)")
    detail_banner = models.ImageField(
        upload_to='products/banners/',
        blank=True,
        null=True,
        verbose_name="প্রোডাক্ট পেজ ব্যানার (Pricing-Card এর নিচে)"
    )

    # ভেরিফিকেশন ও অনুমোদন ফিল্ডসমূহ
    bsti_document = models.FileField(
        upload_to='products/bsti_docs/',
        blank=True,
        null=True,
        verbose_name="BSTI অনুমোদন ডকুমেন্ট (PDF/Image)"
    )
    is_bsti_verified = models.BooleanField(
        default=False,
        verbose_name="BSTI ভেরিফাইড?"
    )
    bsti_approval_status = models.CharField(
        max_length=20,
        choices=(
            ('none', 'No Document'),
            ('pending', 'Pending Approval'),
            ('approved', 'Approved'),
            ('rejected', 'Rejected'),
        ),
        default='none',
        verbose_name="BSTI অনুমোদন স্ট্যাটাস"
    )
    is_paimart_verified = models.BooleanField(
        default=False,
        verbose_name="DeshDoor ভেরিফাইড প্রোডাক্ট?"
    )

    status = models.CharField(
        max_length=20,
        choices=StatusChoice.choices,
        default=StatusChoice.PUBLISHED,
        verbose_name="স্ট্যাটাস"
    )
    profit_margin_percent = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
        verbose_name="প্ল্যাটফর্ম প্রফিট মার্জিন (%)"
    )
    approval_note = models.TextField(blank=True, verbose_name="অ্যাডমিন অ্যাপ্রুভাল / রিজেকশন নোট")
    approved_at = models.DateTimeField(null=True, blank=True)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='approved_products',
    )
    is_active = models.BooleanField(default=True, verbose_name="অ্যাক্টিভ আছে?")
    is_featured = models.BooleanField(default=False, verbose_name="ফিচার্ড প্রোডাক্ট?")
    class MeasurementType(models.TextChoices):
        BOTH = 'both', 'Both (Kameez & Salwar)'
        KAMEEZ = 'kameez', 'Kameez Only'
        PANT = 'pant', 'Salwar / Pant Only'

    has_custom_measurement = models.BooleanField(
        default=False,
        verbose_name="Enable Three-Piece Custom Measurement Form",
    )
    custom_measurement_type = models.CharField(
        max_length=20,
        choices=MeasurementType.choices,
        default=MeasurementType.BOTH,
        verbose_name="Measurement Garment Type",
    )
    kameez_image = models.ImageField(
        upload_to='products/measurements/',
        blank=True,
        null=True,
        verbose_name="Kameez Image (Optional)",
    )
    kameez_price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        blank=True,
        null=True,
        verbose_name="Kameez Price (৳ BDT, Optional)",
    )
    pant_image = models.ImageField(
        upload_to='products/measurements/',
        blank=True,
        null=True,
        verbose_name="Salwar / Pant Image (Optional)",
    )
    pant_price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        blank=True,
        null=True,
        verbose_name="Salwar / Pant Price (৳ BDT, Optional)",
    )
    tailor_price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        blank=True,
        null=True,
        verbose_name="Tailor Price (৳ BDT, Optional)",
    )

    tags = models.CharField(max_length=255, blank=True, null=True, verbose_name="ট্যাগস")

    # SEO ফিল্ডসমূহ
    meta_title = models.CharField(
        max_length=70,
        blank=True,
        null=True,
        verbose_name="মেটা টাইটেল (SEO)",
        help_text="প্রস্তাবিত সর্বোচ্চ ৬০-৭০ অক্ষর"
    )
    meta_description = models.CharField(
        max_length=160,
        blank=True,
        null=True,
        verbose_name="মেটা ডেসক্রিপশন (SEO)",
        help_text="প্রস্তাবিত সর্বোচ্চ ১৫০-১৬০ অক্ষর"
    )
    meta_keywords = models.CharField(
        max_length=255,
        blank=True,
        null=True,
        verbose_name="মেটা কিওয়ার্ডস (SEO)",
        help_text="কমা দিয়ে কিওয়ার্ড আলাদা করুন (যেমন: shoes, running shoes, men fashion)"
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "প্রোডাক্ট"
        verbose_name_plural = "প্রোডাক্টসমূহ"
        ordering = ['-created_at']

    @cached_property
    def _delivery_settings(self):
        return DeliverySettings.objects.filter(pk=1).first()

    @property
    def effective_delivery_charge_inside_dhaka(self):
        if self.delivery_charge_inside_dhaka is not None:
            return self.delivery_charge_inside_dhaka
        if self._delivery_settings:
            return self._delivery_settings.inside_dhaka_charge
        return Decimal("60.00")

    @property
    def effective_delivery_charge_outside_dhaka(self):
        if self.delivery_charge_outside_dhaka is not None:
            return self.delivery_charge_outside_dhaka
        if self._delivery_settings:
            return self._delivery_settings.outside_dhaka_charge
        return Decimal("120.00")

    def __str__(self):
        return self.title

    @property
    def has_unlimited_stock(self):
        return self.stock_qty is None

    @property
    def store_slug(self):
        store = getattr(self.vendor, "store", None)
        if store:
            return _unicode_slugify(store.name) or "store"
        return _unicode_slugify(self.vendor.username) or "store"

    @property
    def store_url_slug(self):
        if hasattr(self, '_cached_store_url_slug'):
            return self._cached_store_url_slug

        store_slug = self.store_slug
        if not self.pk:
            self._cached_store_url_slug = store_slug
            return store_slug

        same_slug_pks = list(Product.objects.filter(slug=self.slug).order_by('pk').values_list('pk', flat=True))
        if same_slug_pks and same_slug_pks[0] == self.pk:
            self._cached_store_url_slug = ''
            return ''

        earlier_store_match = Product.objects.filter(
            slug=self.slug,
            pk__lt=self.pk
        ).exclude(
            pk=same_slug_pks[0] if same_slug_pks else None
        ).select_related('vendor', 'vendor__store')

        if any(product.store_slug == store_slug for product in earlier_store_match):
            digest = hashlib.sha256((self.sku or str(self.pk)).encode()).digest()
            suffix = ''.join(chr(ord('a') + byte % 26) for byte in digest[:12])
            res = f'{store_slug}-{suffix}'
        else:
            res = store_slug

        self._cached_store_url_slug = res
        return res

    @property
    def actual_weight_kg(self):
        if self.actual_weight is None:
            return Decimal('0.000')
        factors = {
            'kg': Decimal(1),
            'g': Decimal('0.001'),
            'lb': Decimal('0.453592'),
            'oz': Decimal('0.0283495'),
        }
        unit = getattr(self, 'weight_unit', None) or (self.product.weight_unit if self.product_id else 'kg')
        return (self.actual_weight * factors.get(unit, Decimal(1))).quantize(Decimal('0.001'))

    @property
    def effective_weight_kg(self):
        """Return actual weight in kg, or parse weight from selected ShippingRatePlan."""
        w_kg = self.actual_weight_kg
        if w_kg and w_kg > 0:
            return w_kg
        plan = getattr(self, 'shipping_rate_plan', None)
        if plan:
            import re
            name_str = (plan.name or '').lower()
            matches = re.findall(r'(\d+(?:\.\d+)?)\s*(kg|g|lb|lbs)', name_str)
            if matches:
                val_str, unit = matches[-1]
                val = Decimal(val_str)
                if unit == 'g':
                    return (val * Decimal('0.001')).quantize(Decimal('0.001'))
                if unit in ('lb', 'lbs'):
                    return (val * Decimal('0.453592')).quantize(Decimal('0.001'))
                return val.quantize(Decimal('0.001'))
            if plan.weight_to_kg and plan.weight_to_kg > 0:
                return Decimal(str(plan.weight_to_kg)).quantize(Decimal('0.001'))
        return Decimal('0.000')

    @property
    def weight_lbs(self):
        """Convert product weight from kg to pounds (1 kg = 2.20462 lbs)."""
        kg = self.effective_weight_kg
        if not kg or kg <= 0:
            return Decimal('0.00')
        return (kg * Decimal('2.20462')).quantize(Decimal('0.001'))

    @property
    def volumetric_weight_kg(self):
        if not (self.carton_length and self.carton_width and self.carton_height):
            return Decimal('0.000')
        dim_unit = getattr(self, 'dimension_unit', None) or (self.product.dimension_unit if self.product_id else 'cm')
        factor = Decimal('2.54') if dim_unit == 'in' else Decimal(1)
        l_cm = self.carton_length * factor
        w_cm = self.carton_width * factor
        h_cm = self.carton_height * factor
        return ((l_cm * w_cm * h_cm) / Decimal(5000)).quantize(Decimal('0.001'))

    @property
    def chargeable_weight_kg(self):
        return max(self.actual_weight_kg, self.volumetric_weight_kg)

    @property
    def effective_profit_margin_percent(self):
        """Resolve platform profit margin from product override, seller/category commission, subscription plan, or global commission."""
        if self.profit_margin_percent is not None:
            return self.profit_margin_percent
        from apps.vendor.models import (
            CategoryCommission,
            CommissionSetting,
            SellerCommissionOverride,
            SellerSubscription,
        )
        if self.vendor_id:
            override = SellerCommissionOverride.objects.filter(seller_id=self.vendor_id).first()
            if override:
                return override.commission_value
            sub = SellerSubscription.objects.filter(seller_id=self.vendor_id, status='active').select_related('plan').first()
            if sub and sub.plan:
                return sub.plan.commission_rate
        if self.category_id:
            cat_comm = CategoryCommission.objects.filter(category_id=self.category_id).first()
            if cat_comm:
                return cat_comm.commission_value
        return CommissionSetting.get_solo().default_rate

    def get_absolute_url(self):
        if hasattr(self, '_cached_absolute_url'):
            return self._cached_absolute_url

        if not self.pk or not self.slug:
            url = reverse('product_detail', kwargs={'slug': self.slug or ''})
            self._cached_absolute_url = url
            return url

        same_slug_pks = list(Product.objects.filter(slug=self.slug).order_by('pk').values_list('pk', flat=True)[:2])
        if not same_slug_pks or same_slug_pks[0] == self.pk:
            url = reverse('product_detail', kwargs={'slug': self.slug})
        else:
            url = reverse(
                'product_detail',
                kwargs={'slug': self.slug, 'store_slug': self.store_url_slug},
            )

        self._cached_absolute_url = url
        return url

    @property
    def has_paimart_verification(self):
        if self.is_paimart_verified:
            return True
        if hasattr(self, '_cached_has_paimart_verification'):
            return self._cached_has_paimart_verification
        res = False
        vendor = getattr(self, 'vendor', None)
        if vendor and getattr(vendor, 'is_paimart_verified', False):
            res = True
        self._cached_has_paimart_verification = res
        return res

    @property
    def discount_amount(self):
        if self.old_price and self.old_price > self.price:
            return self.old_price - self.price
        return 0

    @property
    def price_usd(self):
        rate = DeliverySettings.get_bdt_per_usd_rate()
        return round(float(self.price or 0) / rate, 2)

    @property
    def old_price_usd(self):
        if self.old_price and self.old_price > self.price:
            rate = DeliverySettings.get_bdt_per_usd_rate()
            return round(float(self.old_price) / rate, 2)
        return None

    @property
    def discount_amount_usd(self):
        if self.old_price and self.old_price > self.price:
            rate = DeliverySettings.get_bdt_per_usd_rate()
            return round(float(self.discount_amount) / rate, 2)
        return 0.0

    @property
    def shipping_charge_usd(self):
        if self.is_free_delivery:
            return 0.0
        plan = getattr(self, 'shipping_rate_plan', None)
        if plan and plan.is_active:
            return round(float(plan.base_charge_usd or 0), 2)
        return 0.0

    @property
    def total_price_with_shipping_usd(self):
        return round(self.price_usd + self.shipping_charge_usd, 2)

    @property
    def display_price_usd(self):
        """Customer-facing product price: base price + BD-to-USA shipping merged."""
        return self.total_price_with_shipping_usd

    @property
    def kameez_display_price_usd(self):
        rate = DeliverySettings.get_bdt_per_usd_rate()
        base_bdt = float(self.kameez_price) if self.kameez_price is not None else float(self.price or 0)
        return round((base_bdt / rate) + float(self.shipping_charge_usd or 0), 2)

    @property
    def pant_display_price_usd(self):
        rate = DeliverySettings.get_bdt_per_usd_rate()
        base_bdt = float(self.pant_price) if self.pant_price is not None else float(self.price or 0)
        return round((base_bdt / rate) + float(self.shipping_charge_usd or 0), 2)

    @property
    def tailor_price_usd(self):
        if not self.tailor_price:
            return 0.0
        rate = DeliverySettings.get_bdt_per_usd_rate()
        return round(float(self.tailor_price) / rate, 2)

    @property
    def display_price_with_tailor_usd(self):
        return round(float(self.display_price_usd or 0) + float(self.tailor_price_usd or 0), 2)

    @property
    def display_old_price_usd(self):
        old = self.old_price_usd
        if old is None:
            return None
        return round(float(old) + float(self.shipping_charge_usd or 0), 2)

    @property
    def display_discount_amount_usd(self):
        old = self.display_old_price_usd
        if old and old > self.display_price_usd:
            return round(old - self.display_price_usd, 2)
        return 0.0

    @property
    def display_price_bdt(self):
        """Customer-facing BDT price: base price + BD-to-USA shipping merged."""
        rate = DeliverySettings.get_bdt_per_usd_rate()
        return round(float(self.price or 0) + float(self.shipping_charge_usd or 0) * float(rate), 2)

    @property
    def display_old_price_bdt(self):
        if self.old_price and self.old_price > self.price:
            return round(self.display_price_bdt + float(self.old_price - self.price), 2)
        return None

    @property
    def discount_percent(self):
        """Returns the discount percentage as an integer (e.g. 20 for 20% off)."""
        if self.old_price and self.old_price > self.price:
            return int(round(((self.old_price - self.price) / self.old_price) * 100))
        return 0

    @property
    def campaign(self):
        """Returns the active DealCampaign (Flash Sale / Mega Deals) for this product.
        Directly featured products have highest priority over broad category links."""
        if not self.pk:
            return None
        c = self.campaign_features.filter(is_active=True).order_by('order', '-created_at').first()
        if c:
            return c
        if self.category_id:
            return self.category.campaigns.filter(is_active=True).order_by('order', '-created_at').first()
        return None

    @property
    def active_campaign(self):
        return self.campaign

    @property
    def has_active_countdown(self):
        """Returns True only when the campaign has a future end_time date set."""
        from django.utils import timezone
        c = self.campaign
        if c and c.is_active and c.end_time and c.end_time > timezone.now():
            return True
        return False

    @property
    def offer_banner_image(self):
        """Returns the promotional banner image from campaign (or product detail_banner).
        Stays always visible as long as an image exists, regardless of date."""
        c = self.campaign
        if c and c.is_active and c.banner_image:
            return c.banner_image
        if self.detail_banner:
            return self.detail_banner
        return None

    @property
    def sold_percentage(self):
        """Dynamic percentage of items sold for progress indicator"""
        sold = self.total_sold or 0
        stock = self.stock_qty if self.stock_qty is not None else 20
        total = sold + stock
        if total <= 0:
            return 30
        return min(100, max(8, int((sold / total) * 100)))

    @property
    def offer_badge_text(self):
        campaign = self.campaign
        if campaign:
            return campaign.product_badge or campaign.name
        if self.discount_amount:
            return "SPECIAL OFFER"
        return ""

    @property
    def total_reviews(self):
        if not self.pk:
            return 0
        if hasattr(self, 'approved_review_count'):
            return self.approved_review_count
        try:
            if hasattr(self, 'reviews'):
                return self.reviews.filter(is_approved=True).count()
        except Exception:
            pass
        return 0

    @property
    def average_rating(self):
        if self.total_reviews > 0:
            try:
                average = getattr(self, 'approved_average_rating', None)
                if average is None:
                    average = self.reviews.filter(is_approved=True).aggregate(models.Avg('rating'))['rating__avg']
                return round(float(average), 1) if average else 0.0
            except Exception:
                pass
        return 0.0

    @property
    def display_review_count(self):
        return self.total_reviews

    @property
    def total_sold(self):
        """Dynamic total sold count from OrderItem"""
        if not self.pk:
            return 0
        try:
            from apps.orders.models import OrderItem
            res = OrderItem.objects.filter(
                product=self
            ).exclude(order__status='cancelled').aggregate(total=models.Sum('quantity'))['total']
            return res or 0
        except Exception:
            return 0

    def save(self, *args, **kwargs):
        target_slug = self.slug if self.slug else self.title
        base_slug = _unicode_slugify(target_slug) or (
            f"product-{self.pk or uuid.uuid4().hex[:8]}"
        )
        self.slug = base_slug

        # SKU তৈরি
        if not self.sku:
            self.sku = f"SKU-{uuid.uuid4().hex[:8].upper()}"
        if not self.barcode:
            self.barcode = self.sku

        # স্টক স্ট্যাটাস আপডেট
        self.is_in_stock = self.stock_qty is None or self.stock_qty > 0

        # SEO অটো-ফিল (খালি থাকলে স্বয়ংক্রিয়ভাবে তৈরি হবে)
        if not self.meta_title:
            self.meta_title = (self.title or "")[:70]

        if not self.meta_description:
            source_desc = self.short_description or self.description or ""
            clean_desc = " ".join(strip_tags(source_desc).split())
            self.meta_description = clean_desc[:160]

        if not self.meta_keywords and self.tags:
            self.meta_keywords = self.tags[:255]
        if not self.tags and self.meta_keywords:
            self.tags = self.meta_keywords[:255]

        optimize_model_images(self, [
            ('image', PRODUCT_MAX),
            ('detail_banner', BANNER_MAX),
            ('kameez_image', PRODUCT_MAX),
            ('pant_image', PRODUCT_MAX),
        ])
        super().save(*args, **kwargs)

    def get_related_products(self, limit=10):
        """Returns related products based on shared meta_keywords/tags, category, or brand"""
        if not self.pk:
            return Product.objects.none()

        from django.db.models import Case, IntegerField, Q, Value, When

        base_qs = Product.objects.filter(
            is_active=True,
            status='published'
        ).exclude(pk=self.pk).select_related('category', 'brand', 'vendor')

        # Collect search keywords from meta_keywords and tags
        keywords = []
        if self.meta_keywords:
            keywords.extend([k.strip().lower() for k in self.meta_keywords.split(',') if k.strip()])
        if self.tags:
            keywords.extend([t.strip().lower() for t in self.tags.split(',') if t.strip()])
        keywords = list(dict.fromkeys([k for k in keywords if len(k) >= 2]))

        keyword_queries = Q()
        for kw in keywords[:10]:
            keyword_queries |= Q(meta_keywords__icontains=kw) | Q(tags__icontains=kw) | Q(title__icontains=kw)

        conditions = []
        if keywords and keyword_queries:
            conditions.append(When(keyword_queries, then=Value(3)))
        if self.category_id:
            conditions.append(When(category_id=self.category_id, then=Value(2)))
        if self.brand_id:
            conditions.append(When(brand_id=self.brand_id, then=Value(1)))

        if conditions:
            filter_q = Q()
            if keywords and keyword_queries:
                filter_q |= keyword_queries
            if self.category_id:
                filter_q |= Q(category_id=self.category_id)
            if self.brand_id:
                filter_q |= Q(brand_id=self.brand_id)

            related_qs = base_qs.filter(filter_q).annotate(
                relevance=Case(*conditions, default=Value(0), output_field=IntegerField())
            ).order_by('-relevance', '-created_at')
        else:
            related_qs = base_qs.order_by('-created_at')

        products = list(related_qs[:limit])

        # Fallback if fewer than limit
        if len(products) < limit:
            existing_ids = [p.pk for p in products] + [self.pk]
            fallback_qs = base_qs.exclude(pk__in=existing_ids)
            if self.category_id:
                cat_fallback = list(fallback_qs.filter(category_id=self.category_id)[:limit - len(products)])
                products.extend(cat_fallback)
                existing_ids.extend([p.pk for p in cat_fallback])
            if len(products) < limit:
                more_fallback = list(fallback_qs.exclude(pk__in=existing_ids)[:limit - len(products)])
                products.extend(more_fallback)

        return products[:limit]


class Wishlist(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='wishlist_items',
    )
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name='wishlist_items',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(fields=['user', 'product'], name='unique_user_wishlist_product'),
        ]

    def __str__(self):
        return f"{self.user} - {self.product}"


# 4. Product Gallery Image Model
class ProductImage(models.Model):
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name='gallery_images',
        verbose_name="প্রোডাক্ট"
    )
    image = models.ImageField(upload_to='products/gallery/', verbose_name="গ্যালারি ছবি")
    alt_text = models.CharField(max_length=255, blank=True, null=True, verbose_name="Alt Text")
    created_at = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        optimize_model_images(self, [('image', PRODUCT_MAX)])
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.product.title} - Gallery Image"


# 5. Product Variant Model
class ProductVariant(models.Model):
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="variants",
        verbose_name="প্রোডাক্ট"
    )
    color_name = models.CharField(max_length=100, blank=True, null=True, verbose_name="কালার নাম")
    color_code = models.CharField(max_length=50, blank=True, null=True, verbose_name="কালার কোড")
    size = models.ForeignKey(
        Size,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="product_variants",
        verbose_name="সাইজ",
    )
    sizes = models.ManyToManyField(
        Size,
        blank=True,
        related_name="variants_multi",
        verbose_name="সাইজসমূহ",
    )

    price = models.DecimalField(max_digits=10, decimal_places=2, verbose_name="ভ্যারিয়েন্ট মূল্য (৳)")
    old_price = models.DecimalField(max_digits=10, decimal_places=2, blank=True, null=True, verbose_name="পূর্বের মূল্য (৳)")
    stock = models.PositiveIntegerField(
        blank=True,
        null=True,
        default=None,
        verbose_name="স্টক পরিমাণ",
    )
    variant_sku = models.CharField(max_length=100, blank=True, null=True, verbose_name="ভ্যারিয়েন্ট SKU")
    actual_weight = models.DecimalField(
        max_digits=10, decimal_places=3, blank=True, null=True, verbose_name="ভ্যারিয়েন্ট ওজন"
    )
    carton_length = models.DecimalField(
        max_digits=10, decimal_places=2, blank=True, null=True, verbose_name="কার্টন দৈর্ঘ্য"
    )
    carton_width = models.DecimalField(
        max_digits=10, decimal_places=2, blank=True, null=True, verbose_name="কার্টন প্রস্থ"
    )
    carton_height = models.DecimalField(
        max_digits=10, decimal_places=2, blank=True, null=True, verbose_name="কার্টন উচ্চতা"
    )
    variant_image = models.ImageField(upload_to='products/variants/', blank=True, null=True, verbose_name="ভ্যারিয়েন্ট নির্দিষ্ট ছবি")
    gallery_image = models.ForeignKey(
        'ProductImage',
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="variant_associations",
        verbose_name="গ্যালারি ইমেজ"
    )

    def save(self, *args, **kwargs):
        optimize_model_images(self, [('variant_image', PRODUCT_MAX)])
        super().save(*args, **kwargs)

    @property
    def actual_weight_kg(self):
        if self.actual_weight is None:
            return Decimal('0.000')
        factors = {
            'kg': Decimal(1),
            'g': Decimal('0.001'),
            'lb': Decimal('0.453592'),
            'oz': Decimal('0.0283495'),
        }
        unit = getattr(self, 'weight_unit', None) or (self.product.weight_unit if self.product_id else 'kg')
        return (self.actual_weight * factors.get(unit, Decimal(1))).quantize(Decimal('0.001'))

    @property
    def effective_weight_kg(self):
        """Return actual weight in kg, or parse weight from selected ShippingRatePlan."""
        w_kg = self.actual_weight_kg
        if w_kg and w_kg > 0:
            return w_kg
        plan = getattr(self, 'shipping_rate_plan', None)
        if plan:
            import re
            name_str = (plan.name or '').lower()
            matches = re.findall(r'(\d+(?:\.\d+)?)\s*(kg|g|lb|lbs)', name_str)
            if matches:
                val_str, unit = matches[-1]
                val = Decimal(val_str)
                if unit == 'g':
                    return (val * Decimal('0.001')).quantize(Decimal('0.001'))
                if unit in ('lb', 'lbs'):
                    return (val * Decimal('0.453592')).quantize(Decimal('0.001'))
                return val.quantize(Decimal('0.001'))
            if plan.weight_to_kg and plan.weight_to_kg > 0:
                return Decimal(str(plan.weight_to_kg)).quantize(Decimal('0.001'))
        return Decimal('0.000')

    @property
    def weight_lbs(self):
        """Convert product weight from kg to pounds (1 kg = 2.20462 lbs)."""
        kg = self.effective_weight_kg
        if not kg or kg <= 0:
            return Decimal('0.00')
        return (kg * Decimal('2.20462')).quantize(Decimal('0.001'))

    @property
    def volumetric_weight_kg(self):
        if not (self.carton_length and self.carton_width and self.carton_height):
            return Decimal('0.000')
        dim_unit = getattr(self, 'dimension_unit', None) or (self.product.dimension_unit if self.product_id else 'cm')
        factor = Decimal('2.54') if dim_unit == 'in' else Decimal(1)
        l_cm = self.carton_length * factor
        w_cm = self.carton_width * factor
        h_cm = self.carton_height * factor
        return ((l_cm * w_cm * h_cm) / Decimal(5000)).quantize(Decimal('0.001'))

    @property
    def chargeable_weight_kg(self):
        return max(self.actual_weight_kg, self.volumetric_weight_kg)

    @property
    def effective_profit_margin_percent(self):
        """Resolve platform profit margin from product override, seller/category commission, subscription plan, or global commission."""
        if self.profit_margin_percent is not None:
            return self.profit_margin_percent
        from apps.vendor.models import (
            CategoryCommission,
            CommissionSetting,
            SellerCommissionOverride,
            SellerSubscription,
        )
        if self.vendor_id:
            override = SellerCommissionOverride.objects.filter(seller_id=self.vendor_id).first()
            if override:
                return override.commission_value
            sub = SellerSubscription.objects.filter(seller_id=self.vendor_id, status='active').select_related('plan').first()
            if sub and sub.plan:
                return sub.plan.commission_rate
        if self.category_id:
            cat_comm = CategoryCommission.objects.filter(category_id=self.category_id).first()
            if cat_comm:
                return cat_comm.commission_value
        return CommissionSetting.get_solo().default_rate

    @property
    def effective_price(self):
        return self.price if self.price is not None else (self.product.price if self.product else 0)

    @property
    def effective_old_price(self):
        if self.old_price:
            return self.old_price
        if self.product and self.product.old_price:
            return self.product.old_price
        return None

    @property
    def discount_amount(self):
        old = self.effective_old_price
        price = self.effective_price
        if old and price and old > price:
            return old - price
        return 0

    @property
    def price_usd(self):
        rate = DeliverySettings.get_bdt_per_usd_rate()
        return round(float(self.effective_price or 0) / rate, 2)

    @property
    def old_price_usd(self):
        old = self.effective_old_price
        price = self.effective_price
        if old and price and old > price:
            rate = DeliverySettings.get_bdt_per_usd_rate()
            return round(float(old) / rate, 2)
        return None

    @property
    def discount_percent(self):
        old = self.effective_old_price
        price = self.effective_price
        if old and price and old > price:
            return int(round(((old - price) / old) * 100))
        return 0

    @property
    def display_price_usd(self):
        product = self.product
        shipping = float(product.shipping_charge_usd or 0) if product else 0.0
        return round(float(self.price_usd or 0) + shipping, 2)

    @property
    def get_image_url(self):
        if self.variant_image:
            try:
                return self.variant_image.url
            except Exception:
                pass
        if self.gallery_image and self.gallery_image.image:
            try:
                return self.gallery_image.image.url
            except Exception:
                pass
        if self.product and self.product.image:
            try:
                return self.product.image.url
            except Exception:
                pass
        return ""

    def get_sizes_list(self):
        m_sizes = list(self.sizes.all())
        if m_sizes:
            return m_sizes
        if self.size:
            return [self.size]
        return []

    @property
    def selected_size_ids(self):
        m_ids = list(self.sizes.values_list('id', flat=True))
        if m_ids:
            return m_ids
        if self.size_id:
            return [self.size_id]
        return []

    def get_sizes_display(self):
        s_list = self.get_sizes_list()
        return ", ".join(s.name for s in s_list) if s_list else ""

    def __str__(self):
        details = []
        if self.color_name:
            details.append(str(self.color_name))
        sizes_display = self.get_sizes_display()
        if sizes_display:
            details.append(sizes_display)
        variant_desc = " / ".join(details) if details else "Default Variant"
        prod_title = self.product.title if self.product_id and self.product else "Product"
        return f"{prod_title} [{variant_desc}] - ৳{self.price}"


# 6. Product Review Model
class ProductReview(models.Model):
    class Rating(models.IntegerChoices):
        ONE = 1, '★☆☆☆☆ (1 Star)'
        TWO = 2, '★★☆☆☆ (2 Star)'
        THREE = 3, '★★★☆☆ (3 Star)'
        FOUR = 4, '★★★★☆ (4 Star)'
        FIVE = 5, '★★★★★ (5 Star)'

    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name='reviews',
        verbose_name="প্রোডাক্ট"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='reviews',
        verbose_name="কাস্টমার"
    )
    rating = models.PositiveSmallIntegerField(choices=Rating.choices, default=Rating.FIVE, verbose_name="রেটিং")
    comment = models.TextField(verbose_name="মতামত/রিভিউ")
    is_approved = models.BooleanField(default=True, verbose_name="অনুমোদিত?")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "প্রোডাক্ট রিভিউ"
        verbose_name_plural = "প্রোডাক্ট রিভিউসমূহ"
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.product.title} - {self.user} ({self.rating} Star)"


# 7. Deal Campaign Model (Mega Deals, Flash Sale, etc.)
class DealCampaign(models.Model):
    class CampaignType(models.TextChoices):
        MEGA_DEALS = 'mega_deals', 'Mega Deals'
        FLASH_SALE = 'flash_sale', 'Flash Sale'
        GENERAL = 'general', 'General Campaign'

    class ThemeColor(models.TextChoices):
        PURPLE = 'purple', 'Royal Purple / Mega Deals'
        CRIMSON = 'crimson', 'Crimson Red / Flash Sale'
        EMERALD = 'emerald', 'Emerald Green'
        NAVY = 'navy', 'Midnight Navy'
        ORANGE = 'orange', 'Sunset Orange'

    name = models.CharField(max_length=200, verbose_name="ক্যাম্পেইনের নাম", help_text="যেমন: Mega Deals অথবা Flash Sale")
    slug = models.SlugField(max_length=220, unique=True, blank=True, verbose_name="ইউআরএল স্লাগ")
    campaign_type = models.CharField(
        max_length=50,
        choices=CampaignType.choices,
        default=CampaignType.MEGA_DEALS,
        verbose_name="ক্যাম্পেইনের ধরন"
    )
    badge_text = models.CharField(
        max_length=100,
        default="9.9 ANNIVERSARY SALE",
        blank=True,
        verbose_name="টপ ব্যাজ টেক্সট",
        help_text="যেমন: 9.9 ANNIVERSARY SALE অথবা LIMITED TIME"
    )
    title = models.CharField(
        max_length=200,
        default="MEGA DEALS",
        verbose_name="ব্যানার প্রধান টাইটেল",
        help_text="যেমন: MEGA DEALS অথবা FLASH SALE"
    )
    subtitle = models.CharField(
        max_length=300,
        default="Mega Discounts, Mega savings",
        blank=True,
        verbose_name="ব্যানার সাব-টাইটেল"
    )
    side_badge_text = models.CharField(
        max_length=100,
        default="BEST PRICES",
        blank=True,
        verbose_name="সাইড ব্যাজ টেক্সট"
    )
    product_badge = models.CharField(
        max_length=100,
        default="MEGA SALE",
        blank=True,
        verbose_name="প্রোডাক্ট সেল ব্যাজ (কার্ডে দেখাবে)",
        help_text="যেমন: MEGA SALE, FLASH SALE, HOT DEAL বা স্পেশাল অফার"
    )
    banner_image = models.ImageField(
        upload_to='campaigns/banners/',
        blank=True,
        null=True,
        verbose_name="কাস্টম ব্যানার ছবি (ঐচ্ছিক)"
    )
    theme_color = models.CharField(
        max_length=50,
        choices=ThemeColor.choices,
        default=ThemeColor.PURPLE,
        verbose_name="থিম কালার"
    )
    ribbon_title = models.CharField(
        max_length=200,
        default="Best of Mega Deals",
        verbose_name="প্রথম সেকশন রিবন টাইটেল",
        help_text="যেমন: Best of Mega Deals অথবা Deals You Will Love"
    )
    end_time = models.DateTimeField(
        blank=True,
        null=True,
        verbose_name="কাউন্টডাউন শেষ হওয়ার তারিখ ও সময়"
    )
    featured_products = models.ManyToManyField(
        Product,
        blank=True,
        related_name='campaign_features',
        verbose_name="ফিচার্ড / বেস্ট ডিল প্রোডাক্টস"
    )
    categories = models.ManyToManyField(
        Category,
        blank=True,
        related_name='campaigns',
        verbose_name="ক্যাটাগরি সেকশনসমূহ"
    )
    show_on_homepage = models.BooleanField(
        default=True,
        verbose_name="হোমপেজে শো করবে কি না?"
    )
    is_active = models.BooleanField(
        default=True,
        verbose_name="সক্রিয় আছে কি?"
    )
    order = models.PositiveIntegerField(
        default=0,
        verbose_name="সিরিয়াল / অগ্রাধিকার"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "ডিল ক্যাম্পেইন"
        verbose_name_plural = "ডিল ক্যাম্পেইনসমূহ"
        ordering = ['order', '-created_at']

    def save(self, *args, **kwargs):
        if not self.slug:
            base_slug = slugify(self.name)
            slug = base_slug
            counter = 1
            while DealCampaign.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f"{base_slug}-{counter}"
                counter += 1
            self.slug = slug
        optimize_model_images(self, [('banner_image', BANNER_MAX)])
        super().save(*args, **kwargs)

    @property
    def actual_weight_kg(self):
        if self.actual_weight is None:
            return Decimal('0.000')
        factors = {
            'kg': Decimal(1),
            'g': Decimal('0.001'),
            'lb': Decimal('0.453592'),
            'oz': Decimal('0.0283495'),
        }
        unit = getattr(self, 'weight_unit', None) or (self.product.weight_unit if self.product_id else 'kg')
        return (self.actual_weight * factors.get(unit, Decimal(1))).quantize(Decimal('0.001'))

    @property
    def effective_weight_kg(self):
        """Return actual weight in kg, or parse weight from selected ShippingRatePlan."""
        w_kg = self.actual_weight_kg
        if w_kg and w_kg > 0:
            return w_kg
        plan = getattr(self, 'shipping_rate_plan', None)
        if plan:
            import re
            name_str = (plan.name or '').lower()
            matches = re.findall(r'(\d+(?:\.\d+)?)\s*(kg|g|lb|lbs)', name_str)
            if matches:
                val_str, unit = matches[-1]
                val = Decimal(val_str)
                if unit == 'g':
                    return (val * Decimal('0.001')).quantize(Decimal('0.001'))
                if unit in ('lb', 'lbs'):
                    return (val * Decimal('0.453592')).quantize(Decimal('0.001'))
                return val.quantize(Decimal('0.001'))
            if plan.weight_to_kg and plan.weight_to_kg > 0:
                return Decimal(str(plan.weight_to_kg)).quantize(Decimal('0.001'))
        return Decimal('0.000')

    @property
    def weight_lbs(self):
        """Convert product weight from kg to pounds (1 kg = 2.20462 lbs)."""
        kg = self.effective_weight_kg
        if not kg or kg <= 0:
            return Decimal('0.00')
        return (kg * Decimal('2.20462')).quantize(Decimal('0.001'))

    @property
    def volumetric_weight_kg(self):
        if not (self.carton_length and self.carton_width and self.carton_height):
            return Decimal('0.000')
        dim_unit = getattr(self, 'dimension_unit', None) or (self.product.dimension_unit if self.product_id else 'cm')
        factor = Decimal('2.54') if dim_unit == 'in' else Decimal(1)
        l_cm = self.carton_length * factor
        w_cm = self.carton_width * factor
        h_cm = self.carton_height * factor
        return ((l_cm * w_cm * h_cm) / Decimal(5000)).quantize(Decimal('0.001'))

    @property
    def chargeable_weight_kg(self):
        return max(self.actual_weight_kg, self.volumetric_weight_kg)

    @property
    def effective_profit_margin_percent(self):
        """Resolve platform profit margin from product override, seller/category commission, subscription plan, or global commission."""
        if self.profit_margin_percent is not None:
            return self.profit_margin_percent
        from apps.vendor.models import (
            CategoryCommission,
            CommissionSetting,
            SellerCommissionOverride,
            SellerSubscription,
        )
        if self.vendor_id:
            override = SellerCommissionOverride.objects.filter(seller_id=self.vendor_id).first()
            if override:
                return override.commission_value
            sub = SellerSubscription.objects.filter(seller_id=self.vendor_id, status='active').select_related('plan').first()
            if sub and sub.plan:
                return sub.plan.commission_rate
        if self.category_id:
            cat_comm = CategoryCommission.objects.filter(category_id=self.category_id).first()
            if cat_comm:
                return cat_comm.commission_value
        return CommissionSetting.get_solo().default_rate

    def get_absolute_url(self):
        from django.urls import reverse
        return reverse('deal_campaign_detail', kwargs={'slug': self.slug})

    def __str__(self):
        return f"{self.name} ({self.get_campaign_type_display()})"
