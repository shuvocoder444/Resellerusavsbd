

from django import forms

from .models import Category, Tag


class TagForm(forms.ModelForm):
    class Meta:
        model = Tag
        fields = ['name']
        widgets = {'name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Tag name'})}


class CategoryForm(forms.ModelForm):
    class Meta:
        model = Category
        fields = [
            'name',
            'category_type',
            'parent',
            'order',
            'banner',
            'icon',
            'cover_image',
            'meta_title',
            'meta_description',
            'meta_keywords',
            'slug',
            'filtering_attributes',
            'menu_group',
            'is_active',
        ]
        widgets = {
            'name': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Category Name'
            }),
            'category_type': forms.RadioSelect(attrs={
                'class': 'form-check-input'
            }),
            'parent': forms.Select(attrs={
                'class': 'form-select select2',
                'data-placeholder': 'প্যারেন্ট ক্যাটাগরি সার্চ করুন (খালি রাখলে Main Category হবে)',
                'data-allow-clear': 'true'
            }),
            'order': forms.NumberInput(attrs={
                'class': 'form-control',
                'placeholder': 'Higher number has high priority'
            }),
            'banner': forms.ClearableFileInput(attrs={
                'class': 'form-control'
            }),
            'icon': forms.ClearableFileInput(attrs={
                'class': 'form-control'
            }),
            'cover_image': forms.ClearableFileInput(attrs={
                'class': 'form-control'
            }),
            'meta_title': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Meta Title'
            }),
            'meta_description': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Meta Description'
            }),
            'meta_keywords': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'keyword1, keyword2'
            }),
            'slug': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Enter a unique slug'
            }),
            'filtering_attributes': forms.SelectMultiple(attrs={
                'class': 'form-select select2',
                'data-placeholder': 'Select attributes'
            }),
            'menu_group': forms.Select(attrs={
                'class': 'form-select'
            }),
            'is_active': forms.CheckboxInput(attrs={
                'class': 'form-check-input'
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        # Slugs must be supplied and unique; category names may be left blank.
        self.fields['slug'].required = True

        # ২. প্যারেন্ট ড্রপডাউনে ট্রি-হায়ারার্কি তৈরি (Parent -> Child নিচে নিচে সাজানো)
        def get_descendant_ids(cat_id):
            descendant_ids = []
            child_ids = Category.objects.filter(parent_id=cat_id).values_list('id', flat=True)
            for child_id in child_ids:
                descendant_ids.append(child_id)
                descendant_ids.extend(get_descendant_ids(child_id))
            return descendant_ids

        def get_category_tree(queryset, parent=None, ancestors=None):
            ancestors = ancestors or []
            result = []
            items = queryset.filter(parent=parent).order_by('order', 'name')
            for item in items:
                category_name = item.name or item.slug
                category_path = ancestors + [category_name]
                label = f'{ancestors[0]} > {category_name}' if ancestors else category_name
                result.append((item.id, label))
                result.extend(get_category_tree(queryset, parent=item, ancestors=category_path))
            return result

        categories = Category.objects.all()

        # এডিট করার সময় নিজের আইডি বা নিজের কোনো সাব-ক্যাটাগরি যেন প্যারেন্ট ড্রপডাউনে না আসে
        if self.instance and self.instance.pk:
            excluded_ids = [self.instance.pk] + get_descendant_ids(self.instance.pk)
            categories = categories.exclude(id__in=excluded_ids)

        # কাস্টম চয়েস লিস্ট অ্যাসাইন করা
        choices = [('', '')] + get_category_tree(categories)
        self.fields['parent'].choices = choices
        self.fields['parent'].required = False

    def clean_parent(self):
        parent = self.cleaned_data.get('parent')
        if parent and self.instance and self.instance.pk:
            if parent.pk == self.instance.pk:
                raise forms.ValidationError("একটি ক্যাটাগরি নিজেই নিজের প্যারেন্ট হতে পারে না।")
            curr = parent
            while curr:
                if curr.pk == self.instance.pk:
                    raise forms.ValidationError("সাব-ক্যাটাগরিকে প্যারেন্ট হিসেবে নির্বাচন করা যাবে না।")
                curr = curr.parent
        return parent

from django import forms
from django.forms import inlineformset_factory

from .models import (
    Brand,
    Collection,
    Color,
    DeliverySettings,
    Product,
    ProductImage,
    ProductReview,
    ProductVariant,
    Size,
    Tag,
    _unicode_slugify,
)


class BrandForm(forms.ModelForm):
    class Meta:
        model = Brand
        fields = ['name', 'logo']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'ব্র্যান্ডের নাম'}),
            'logo': forms.ClearableFileInput(attrs={'class': 'form-control'}),
        }

class CollectionForm(forms.ModelForm):
    class Meta:
        model = Collection
        fields = ['name']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'কালেকশনের নাম'}),
        }


class SizeForm(forms.ModelForm):
    class Meta:
        model = Size
        fields = ['name', 'order']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. S, M, L, XL, 38, 42', 'required': True}),
            'order': forms.NumberInput(attrs={'class': 'form-control', 'value': 0, 'min': 0}),
        }


class ColorForm(forms.ModelForm):
    class Meta:
        model = Color
        fields = ['name', 'hex_code', 'order']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. Jet Black, Red, Navy', 'required': True}),
            'hex_code': forms.TextInput(attrs={'class': 'form-control font-monospace text-uppercase', 'placeholder': '#000000', 'value': '#000000'}),
            'order': forms.NumberInput(attrs={'class': 'form-control', 'value': 0, 'min': 0}),
        }

from django import forms
from django.contrib.auth import get_user_model

User = get_user_model()

from django import forms
from django.contrib.auth import get_user_model

User = get_user_model()


class ProductForm(forms.ModelForm):
    tag_entries = forms.ModelMultipleChoiceField(
        queryset=Tag.objects.all(), required=False,
        widget=forms.SelectMultiple(attrs={'class': 'form-select', 'size': '5'}),
        label='Tags',
    )
    slug = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Custom slug (leave empty to auto-generate)',
        }),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        settings = DeliverySettings.objects.filter(pk=1).first()
        inside_charge = settings.inside_dhaka_charge if settings else 60
        outside_charge = settings.outside_dhaka_charge if settings else 120
        if self.instance and self.instance.pk:
            self.initial['tag_entries'] = self.instance.tag_entries.all()

        self.fields['delivery_charge_inside_dhaka'].help_text = (
            f"খালি রাখলে গ্লোবাল চার্জ ৳{inside_charge} প্রযোজ্য হবে।"
        )
        self.fields['delivery_charge_outside_dhaka'].help_text = (
            f"খালি রাখলে গ্লোবাল চার্জ ৳{outside_charge} প্রযোজ্য হবে।"
        )

    @staticmethod
    def _category_label(category):
        if category.parent_id:
            return f'{category.parent.name or category.parent.slug} > {category.name or category.slug}'
        return f'Main Category: {category.name or category.slug}'

    def clean_stock_qty(self):
        return self.cleaned_data.get('stock_qty')

    def clean_slug(self):
        slug = self.cleaned_data.get('slug')
        if not slug:
            return slug
        normalized_slug = _unicode_slugify(slug)
        if not normalized_slug:
            raise forms.ValidationError("Enter a valid product slug.")
        return normalized_slug

    def clean_tags(self):
        tags = self.cleaned_data.get('tags')
        unique_tags = []
        seen_tags = set()
        for tag in (tags or '').split(','):
            tag = tag.strip()
            normalized_tag = tag.casefold()
            if tag and normalized_tag not in seen_tags:
                unique_tags.append(tag)
                seen_tags.add(normalized_tag)
        return ', '.join(unique_tags)

    def _save_m2m(self):
        super()._save_m2m()
        if self.instance.pk:
            self.instance.tags = ', '.join(self.instance.tag_entries.values_list('name', flat=True))[:255]
            self.instance.save(update_fields=['tags'])

    class Meta:
        model = Product
        fields = [
            'vendor', 'title', 'slug', 'sku', 'barcode', 'hs_code',
            'short_description', 'description', 'image',
            'price', 'old_price', 'charge_tax',
            'delivery_charge_inside_dhaka', 'delivery_charge_outside_dhaka',
            'is_free_delivery', 'free_delivery_threshold',
            'cash_on_delivery', 'online_payment',
            'stock_qty', 'product_in_transit',
            'category', 'collection', 'brand',
            'status', 'is_active', 'is_featured', 'tags', 'tag_entries',
            'shipping_type', 'is_global_delivery', 'shipped_from', 'delivery_option',
            'shipping_rate_plan',
            'actual_weight', 'weight_unit',
            'carton_length', 'carton_width', 'carton_height', 'dimension_unit',
            'wattage', 'color_family', 'warranty_period', 'warranty_type',
            'is_fragile', 'is_biodegradable', 'is_frozen', 'expiry_date',
            'product_id_type', 'product_id_number',
            # Banner & Verifications
            'detail_banner', 'bsti_document', 'is_bsti_verified', 'bsti_approval_status', 'is_paimart_verified',
            # SEO Fields
            'meta_title', 'meta_description', 'meta_keywords'
        ]
        widgets = {
            'vendor': forms.Select(attrs={'class': 'form-select'}),
            'title': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Product Title'}),
            'slug': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Custom slug (leave empty to auto-generate)'}),
            'sku': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'SKU'}),
            'barcode': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Barcode'}),
            'hs_code': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': '6-12 digit HS Code',
                'inputmode': 'numeric',
            }),

            'short_description': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'Short summary of the product'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 6, 'placeholder': 'Detailed product description'}),
            'image': forms.ClearableFileInput(attrs={'class': 'form-control'}),
            'detail_banner': forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
            'bsti_document': forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': '.pdf,image/*'}),
            'is_bsti_verified': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'bsti_approval_status': forms.Select(attrs={'class': 'form-select'}),
            'is_paimart_verified': forms.CheckboxInput(attrs={'class': 'form-check-input'}),

            # Price & Tax
            'price': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'Selling Price (৳)', 'step': '0.01'}),
            'old_price': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'Regular / Old Price (৳)', 'step': '0.01'}),
            'charge_tax': forms.CheckboxInput(attrs={'class': 'form-check-input'}),

            # Delivery Charges & Free Delivery
            'delivery_charge_inside_dhaka': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'Inside Dhaka Charge (৳)', 'step': '0.01'}),
            'delivery_charge_outside_dhaka': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'Outside Dhaka Charge (৳)', 'step': '0.01'}),
            'is_free_delivery': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'free_delivery_threshold': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'Min product total for free delivery (৳)', 'step': '0.01'}),

            # Payment Methods
            'cash_on_delivery': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'online_payment': forms.CheckboxInput(attrs={'class': 'form-check-input'}),

            # Stock & Organization
            'stock_qty': forms.NumberInput(attrs={
                'class': 'form-control',
                'placeholder': 'Leave empty for unlimited',
                'min': 0,
            }),
            'shipping_rate_plan': forms.Select(attrs={'class': 'form-select'}),
            'actual_weight': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'e.g. 1.500', 'step': '0.001', 'min': '0'}),
            'weight_unit': forms.Select(attrs={'class': 'form-select'}),
            'carton_length': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'Length', 'step': '0.01', 'min': '0'}),
            'carton_width': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'Width', 'step': '0.01', 'min': '0'}),
            'carton_height': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'Height', 'step': '0.01', 'min': '0'}),
            'dimension_unit': forms.Select(attrs={'class': 'form-select'}),
            'product_in_transit': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'In Transit Quantity'}),
            'category': forms.Select(attrs={'class': 'form-select'}),
            'collection': forms.Select(attrs={'class': 'form-select'}),
            'brand': forms.Select(attrs={'class': 'form-select'}),
            'status': forms.Select(attrs={'class': 'form-select'}),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'is_featured': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'tags': forms.TextInput(attrs={
                'class': 'form-control d-none',
            }),

            # Shipping Details
            'shipping_type': forms.RadioSelect(attrs={'class': 'form-check-input'}),
            'is_global_delivery': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'shipped_from': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Warehouse / Origin location'}),
            'delivery_option': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Delivery notes or courier details'}),

            # Specifications & Attributes
            'wattage': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Wattage (e.g. 65W)'}),
            'color_family': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Color Family (e.g. Black, Silver)'}),
            'warranty_period': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. 1 Year'}),
            'warranty_type': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. Brand Warranty'}),
            'is_fragile': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'is_biodegradable': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'is_frozen': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'expiry_date': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'product_id_type': forms.Select(attrs={'class': 'form-select'}),
            'product_id_number': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Identification Number'}),

            # SEO Widgets
            'meta_title': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Meta Title (Max 60-70 characters)',
                'maxlength': '70'
            }),
            'meta_description': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Meta Description (Max 150-160 characters)',
                'maxlength': '160'
            }),
            'meta_keywords': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Keywords separated by comma (e.g. fashion, men shoes, summer sale)'
            }),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['stock_qty'].required = False
        self.user = user
        is_admin = user and (user.is_superuser or getattr(user, 'role', None) in ['ADMIN', 'admin'])

        # ভেন্ডার নিজে নিজেকে BSTI বা DeshiDoor ভেরিফাই করতে পারবে না (শুধুমাত্র এডমিন পারবে)
        if not is_admin:
            if 'is_bsti_verified' in self.fields:
                self.fields['is_bsti_verified'].disabled = True
            if 'bsti_approval_status' in self.fields:
                self.fields['bsti_approval_status'].disabled = True
            if 'is_paimart_verified' in self.fields:
                self.fields['is_paimart_verified'].disabled = True

        if 'vendor' in self.fields:
            self.fields['vendor'].empty_label = "Select Vendor"

            # ইউজার মডেলের ফিল্ড চেক করে স্বয়ংক্রিয় ফিল্টার
            user_field_names = [f.name for f in User._meta.get_fields()]
            vendor_qs = User.objects.none()

            if 'role' in user_field_names:
                vendor_qs = User.objects.filter(role__in=['vendor', 'VENDOR', 'seller', 'SELLER', 'BD_VENDOR', 'USA_VENDOR'])
            elif 'user_type' in user_field_names:
                vendor_qs = User.objects.filter(user_type__in=['vendor', 'VENDOR', 'seller', 'SELLER'])
            elif 'is_vendor' in user_field_names:
                vendor_qs = User.objects.filter(is_vendor=True)

            # কোনো ফিল্টার ম্যাচ না করলে কাস্টমার বাদে বাকিদের দেখাবে
            if not vendor_qs.exists():
                if 'role' in user_field_names:
                    vendor_qs = User.objects.exclude(role__in=['customer', 'CUSTOMER'])
                elif 'user_type' in user_field_names:
                    vendor_qs = User.objects.exclude(user_type__in=['customer', 'CUSTOMER'])
                else:
                    vendor_qs = User.objects.all()

            self.fields['vendor'].queryset = vendor_qs

            self.fields['vendor'].label_from_instance = (
                lambda obj: f"{obj.get_full_name() or obj.username}" + (f" ({obj.email})" if obj.email else "")
            )

        # ক্যাটাগরি, কালেকশন ও ব্র্যান্ড প্লেসহোল্ডার
        if 'category' in self.fields:
            self.fields['category'].empty_label = "Select Category"
            self.fields['category'].queryset = Category.objects.select_related('parent').all()
            self.fields['category'].label_from_instance = self._category_label
        if 'collection' in self.fields:
            self.fields['collection'].empty_label = "Select Collection (Optional)"
        if 'brand' in self.fields:
            self.fields['brand'].empty_label = "Select Brand (Optional)"



# ৩. গ্যালারি ইমেজ ফর্মসেট
ProductImageFormSet = inlineformset_factory(
    Product,
    ProductImage,
    fields=['image', 'alt_text'],
    extra=4,
    can_delete=True,
    widgets={
        'image': forms.ClearableFileInput(attrs={'class': 'form-control form-control-sm'}),
        'alt_text': forms.TextInput(attrs={'class': 'form-control form-control-sm', 'placeholder': 'Alt Text'}),
    }
)

# ২. ভ্যারিয়েন্ট ফর্মসেট (variant_sku সহ)
ProductVariantFormSet = inlineformset_factory(
    Product,
    ProductVariant,
    fields=['color_name', 'color_code', 'size', 'price', 'old_price', 'stock', 'variant_sku', 'variant_image'],
    extra=3,
    can_delete=True,
    widgets={
        'color_name': forms.TextInput(attrs={'class': 'form-control form-control-sm', 'placeholder': 'কালার নাম (যেমন: Red)'}),
        'color_code': forms.TextInput(attrs={'class': 'form-control form-control-sm', 'placeholder': '#HEX কোড'}),
        'size': forms.Select(attrs={'class': 'form-select form-select-sm'}),
        'price': forms.NumberInput(attrs={'class': 'form-control form-control-sm', 'placeholder': 'মূল্য (৳)', 'step': '0.01'}),
        'old_price': forms.NumberInput(attrs={'class': 'form-control form-control-sm', 'placeholder': 'পূর্বের মূল্য (৳)', 'step': '0.01'}),
        'stock': forms.NumberInput(attrs={'class': 'form-control form-control-sm', 'placeholder': 'স্টক'}),
        'variant_sku': forms.TextInput(attrs={'class': 'form-control form-control-sm', 'placeholder': 'ভ্যারিয়েন্ট SKU'}),
        'variant_image': forms.ClearableFileInput(attrs={'class': 'form-control form-control-sm'}),
    }
)


# ৩. কাস্টমার রিভিউ ও রেটিং ফর্ম
class ProductReviewForm(forms.ModelForm):
    class Meta:
        model = ProductReview
        fields = ['rating', 'comment']
        widgets = {
            'rating': forms.Select(attrs={'class': 'form-select'}),
            'comment': forms.Textarea(attrs={'class': 'form-control', 'rows': 4, 'placeholder': 'প্রোডাক্টটি সম্পর্কে আপনার মতামত লিখুন...'}),
        }


# ৪. ডিল ক্যাম্পেইন ফর্ম (Mega Deals, Flash Sale, ইত্যাদি)
class DealCampaignForm(forms.ModelForm):
    class Meta:
        from .models import DealCampaign
        model = DealCampaign
        fields = [
            'name',
            'slug',
            'campaign_type',
            'product_badge',
            'badge_text',
            'title',
            'subtitle',
            'side_badge_text',
            'banner_image',
            'theme_color',
            'ribbon_title',
            'end_time',
            'featured_products',
            'categories',
            'show_on_homepage',
            'is_active',
            'order',
        ]
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'যেমন: Mega Deals অথবা Flash Sale'}),
            'slug': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'যেমন: mega-deals অথবা flash-sale'}),
            'campaign_type': forms.Select(attrs={'class': 'form-select'}),
            'product_badge': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'যেমন: MEGA SALE অথবা FLASH SALE'}),
            'badge_text': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'যেমন: 9.9 ANNIVERSARY SALE'}),
            'title': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'যেমন: MEGA DEALS অথবা FLASH SALE'}),
            'subtitle': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'যেমন: Mega Discounts, Mega savings'}),
            'side_badge_text': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'যেমন: BEST PRICES'}),
            'banner_image': forms.ClearableFileInput(attrs={'class': 'form-control'}),
            'theme_color': forms.Select(attrs={'class': 'form-select'}),
            'ribbon_title': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'যেমন: Best of Mega Deals অথবা Deals You Will Love'}),
            'end_time': forms.DateTimeInput(attrs={'class': 'form-control', 'type': 'datetime-local'}),
            'featured_products': forms.SelectMultiple(attrs={'class': 'form-select', 'size': '8'}),
            'categories': forms.SelectMultiple(attrs={'class': 'form-select', 'size': '6'}),
            'show_on_homepage': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'order': forms.NumberInput(attrs={'class': 'form-control'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.end_time:
            self.initial['end_time'] = self.instance.end_time.strftime('%Y-%m-%dT%H:%M')
        from .models import Category, Product
        self.fields['featured_products'].queryset = Product.objects.filter(is_active=True, status='published').order_by('-created_at')
        self.fields['categories'].queryset = Category.objects.filter(is_active=True).order_by('order', 'name')
        self.fields['featured_products'].required = False
        self.fields['categories'].required = False
