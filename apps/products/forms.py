



from django import forms
from django_ckeditor_5.widgets import CKEditor5Widget

from .models import Category, Tag


class TagForm(forms.ModelForm):
    class Meta:
        model = Tag
        fields = ['name', 'slug', 'meta_title', 'meta_description']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Tag name'}),
            'slug': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Slug (auto-generated if blank)'}),
            'meta_title': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Meta title'}),
            'meta_description': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'Meta description'}),
        }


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
                'data-placeholder': 'Search parent category (leave blank for Main Category)',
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

        if self.instance and self.instance.pk:
            excluded_ids = [self.instance.pk] + get_descendant_ids(self.instance.pk)
            categories = categories.exclude(id__in=excluded_ids)

        choices = [('', '')] + get_category_tree(categories)
        self.fields['parent'].choices = choices
        self.fields['parent'].required = False

    def clean_parent(self):
        parent = self.cleaned_data.get('parent')
        if parent and self.instance and self.instance.pk:
            if parent.pk == self.instance.pk:
                raise forms.ValidationError("à¦à¦•à¦Ÿà¦¿ à¦•à§à¦¯à¦¾à¦Ÿà¦¾à¦—à¦°à¦¿ à¦¨à¦¿à¦œà§‡à¦‡ à¦¨à¦¿à¦œà§‡à¦° à¦ªà§à¦¯à¦¾à¦°à§‡à¦¨à§à¦Ÿ à¦¹à¦¤à§‡ à¦ªà¦¾à¦°à§‡ à¦¨à¦¾à¥¤")
            curr = parent
            while curr:
                if curr.pk == self.instance.pk:
                    raise forms.ValidationError("A subcategory cannot be selected as parent.")
                curr = curr.parent
        return parent

from django import forms
from django.forms import inlineformset_factory

from .models import (
    Brand,
    Collection,
    Color,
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
            'name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Brand name'}),
            'logo': forms.ClearableFileInput(attrs={'class': 'form-control'}),
        }

class CollectionForm(forms.ModelForm):
    class Meta:
        model = Collection
        fields = ['name']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Collection Name'}),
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


def is_usa_seller_account(user):
    """True when the given account is a USA seller (role or store country)."""
    if not user:
        return False
    role = getattr(user, 'role', '') or ''
    store = getattr(user, 'store', None)
    country = (getattr(store, 'country', '') or '') if store else ''
    return str(role).upper() == 'USA_VENDOR' or str(country).upper() == 'US'


def is_bd_seller_account(user):
    """True when the given account is a BD seller (role or store country)."""
    if not user:
        return False
    role = str(getattr(user, 'role', '') or '').upper()
    store = getattr(user, 'store', None)
    country = str((getattr(store, 'country', '') or '') if store else '').upper()
    return role in ('BD_VENDOR', 'SELLER', 'VENDOR') or country == 'BD'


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

    @staticmethod
    def _category_label(category):
        if category.parent_id:
            return f'{category.parent.name or category.parent.slug} > {category.name or category.slug}'
        return f'Main Category: {category.name or category.slug}'

    def clean_stock_qty(self):
        return self.cleaned_data.get('stock_qty')

    def clean_product_in_transit(self):
        val = self.cleaned_data.get('product_in_transit')
        return 0 if val is None else val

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
            'vendor', 'title', 'title_bn', 'slug', 'sku', 'barcode', 'hs_code',
            'short_description', 'description', 'image',
            'price', 'old_price', 'charge_tax',
            'cash_on_delivery', 'online_payment',
            'stock_qty', 'product_in_transit',
            'category', 'collection', 'brand',
            'status', 'is_active', 'is_featured',
            'has_custom_measurement', 'custom_measurement_type', 'tailor_price',
            'tags', 'tag_entries',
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
            'title': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Product Title (English)'}),
            'title_bn': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Product Title in Bangla (Optional)'}),
            'slug': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Custom slug (leave empty to auto-generate)'}),
            'sku': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'SKU'}),
            'barcode': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Barcode'}),
            'hs_code': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': '6-12 digit HS Code',
                'inputmode': 'numeric',
            }),

            'short_description': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'Short summary of the product'}),
            'description': CKEditor5Widget(attrs={'class': 'django_ckeditor_5'}, config_name='extends'),
            'image': forms.ClearableFileInput(attrs={'class': 'form-control'}),
            'detail_banner': forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
            'bsti_document': forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': '.pdf,image/*'}),
            'is_bsti_verified': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'bsti_approval_status': forms.Select(attrs={'class': 'form-select'}),
            'is_paimart_verified': forms.CheckboxInput(attrs={'class': 'form-check-input'}),

            # Price & Tax
            'price': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'Selling Price (৳)', 'step': '0.01'}),
            'old_price': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'Regular / Old Price (৳)', 'step': '0.01'}),
            'charge_tax': forms.HiddenInput(),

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
            'has_custom_measurement': forms.CheckboxInput(attrs={'class': 'form-check-input', 'role': 'switch'}),
            'custom_measurement_type': forms.Select(attrs={'class': 'form-select'}),
            'tailor_price': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': '0', 'placeholder': 'e.g. 500.00 (Optional BDT ৳)'}),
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
        if 'product_in_transit' in self.fields:
            self.fields['product_in_transit'].required = False
            self.fields['product_in_transit'].label = 'In Transit Stock'
        for optional_ship_field in ('actual_weight', 'weight_unit', 'dimension_unit', 'carton_length', 'carton_width', 'carton_height'):
            if optional_ship_field in self.fields:
                self.fields[optional_ship_field].required = False
        if 'description' in self.fields:
            self.fields['description'].widget.attrs.pop('required', None)
        if 'price' in self.fields:
            # Optional when the product has variants: the view fills it from the cheapest variant price.
            self.fields['price'].required = False
        if 'status' in self.fields:
            self.fields['status'].choices = [
                ('published', 'Published'),
                ('draft', 'Draft'),
            ]
        if 'charge_tax' in self.fields and not (self.instance and self.instance.pk):
            self.initial.setdefault('charge_tax', True)
        is_admin = user and (user.is_superuser or getattr(user, 'role', None) in ['SUPER_ADMIN', 'ADMIN', 'admin'])

        # Determine which seller this product belongs to (selected vendor for admin, self for sellers).
        target_seller = None
        if is_admin:
            target_vendor_id = None
            if self.is_bound:
                target_vendor_id = self.data.get('vendor')
            if not target_vendor_id and self.instance and self.instance.pk:
                target_vendor_id = self.instance.vendor_id
            if target_vendor_id:
                target_seller = User.objects.filter(pk=target_vendor_id).first()
        else:
            target_seller = user
        seller_is_usa = is_usa_seller_account(target_seller) if target_seller else False
        seller_is_bd = is_bd_seller_account(target_seller) if target_seller else False
        self.seller_is_usa = seller_is_usa

        if 'shipping_rate_plan' in self.fields:
            from .models import ShippingRatePlan
            if seller_is_usa:
                # USA sellers use USA Zone Shipping Rates (NY Warehouse -> Customer State), so no plan is required.
                self.fields['shipping_rate_plan'].required = False
                self.fields['shipping_rate_plan'].widget.attrs.pop('required', None)
                self.fields['shipping_rate_plan'].empty_label = "No Shipping Rate Plan (USA Zone Rates)"
            else:
                self.fields['shipping_rate_plan'].required = True
                self.fields['shipping_rate_plan'].widget.attrs['required'] = 'required'
                self.fields['shipping_rate_plan'].empty_label = "Select Shipping Rate Plan *"
            active_qs = ShippingRatePlan.objects.filter(is_active=True)
            if seller_is_usa:
                active_qs = active_qs.filter(shipping_zone=ShippingRatePlan.Zone.USA_DOMESTIC)
            elif seller_is_bd:
                active_qs = active_qs.filter(shipping_zone=ShippingRatePlan.Zone.BD_TO_USA)
            if self.instance and self.instance.pk and self.instance.shipping_rate_plan_id:
                active_qs = active_qs | ShippingRatePlan.objects.filter(pk=self.instance.shipping_rate_plan_id)
            self.fields['shipping_rate_plan'].queryset = active_qs.distinct()
        if self.instance and self.instance.pk:
            self.initial['tag_entries'] = self.instance.tag_entries.all()
        self.user = user

        if not is_admin:
            if 'is_bsti_verified' in self.fields:
                self.fields['is_bsti_verified'].disabled = True
            if 'bsti_approval_status' in self.fields:
                self.fields['bsti_approval_status'].disabled = True
            if 'is_paimart_verified' in self.fields:
                self.fields['is_paimart_verified'].disabled = True

        if 'vendor' in self.fields:
            self.fields['vendor'].empty_label = "Select Vendor"

            user_field_names = [f.name for f in User._meta.get_fields()]
            vendor_qs = User.objects.none()

            if 'role' in user_field_names:
                vendor_qs = User.objects.filter(role__in=['vendor', 'VENDOR', 'seller', 'SELLER', 'BD_VENDOR', 'USA_VENDOR'])
            elif 'user_type' in user_field_names:
                vendor_qs = User.objects.filter(user_type__in=['vendor', 'VENDOR', 'seller', 'SELLER'])
            elif 'is_vendor' in user_field_names:
                vendor_qs = User.objects.filter(is_vendor=True)

            if not vendor_qs.exists():
                if 'role' in user_field_names:
                    vendor_qs = User.objects.exclude(role__in=['customer', 'CUSTOMER'])
                elif 'user_type' in user_field_names:
                    vendor_qs = User.objects.exclude(user_type__in=['customer', 'CUSTOMER'])
                else:
                    vendor_qs = User.objects.all()

            if self.instance and self.instance.pk and self.instance.vendor_id:
                vendor_qs = (vendor_qs | User.objects.filter(pk=self.instance.vendor_id)).distinct()

            self.fields['vendor'].queryset = vendor_qs

            self.fields['vendor'].label_from_instance = (
                lambda obj: f"{obj.get_full_name() or obj.username}" + (f" ({obj.email})" if obj.email else "")
            )

        if 'category' in self.fields:
            self.fields['category'].empty_label = "Select Category"
            self.fields['category'].queryset = Category.objects.select_related('parent').all()
            self.fields['category'].label_from_instance = self._category_label
        if 'collection' in self.fields:
            self.fields['collection'].empty_label = "Select Collection (Optional)"
        if 'brand' in self.fields:
            self.fields['brand'].empty_label = "Select Brand (Optional)"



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

ProductVariantFormSet = inlineformset_factory(
    Product,
    ProductVariant,
    fields=['color_name', 'color_code', 'size', 'price', 'old_price', 'stock', 'variant_sku', 'variant_image'],
    extra=3,
    can_delete=True,
    widgets={
        'color_name': forms.TextInput(attrs={'class': 'form-control form-control-sm', 'placeholder': 'Color Name (e.g. Red)'}),
        'color_code': forms.TextInput(attrs={'class': 'form-control form-control-sm', 'placeholder': '#HEX Code'}),
        'size': forms.Select(attrs={'class': 'form-select form-select-sm'}),
        'price': forms.NumberInput(attrs={'class': 'form-control form-control-sm', 'placeholder': 'à¦®à§‚à¦²à§à¦¯ (৳)', 'step': '0.01'}),
        'old_price': forms.NumberInput(attrs={'class': 'form-control form-control-sm', 'placeholder': 'à¦ªà§‚à¦°à§à¦¬à§‡à¦° à¦®à§‚à¦²à§à¦¯ (৳)', 'step': '0.01'}),
        'stock': forms.NumberInput(attrs={'class': 'form-control form-control-sm', 'placeholder': 'à¦¸à§à¦Ÿà¦•'}),
        'variant_sku': forms.TextInput(attrs={'class': 'form-control form-control-sm', 'placeholder': 'à¦­à§à¦¯à¦¾à¦°à¦¿à§Ÿà§‡à¦¨à§à¦Ÿ SKU'}),
        'variant_image': forms.ClearableFileInput(attrs={'class': 'form-control form-control-sm'}),
    }
)


class ProductReviewForm(forms.ModelForm):
    class Meta:
        model = ProductReview
        fields = ['rating', 'comment']
        widgets = {
            'rating': forms.Select(attrs={'class': 'form-select'}),
            'comment': forms.Textarea(attrs={'class': 'form-control', 'rows': 4, 'placeholder': 'à¦ªà§à¦°à§‹à¦¡à¦¾à¦•à§à¦Ÿà¦Ÿà¦¿ à¦¸à¦®à§à¦ªà¦°à§à¦•à§‡ à¦†à¦ªà¦¨à¦¾à¦° à¦®à¦¤à¦¾à¦®à¦¤ à¦²à¦¿à¦–à§à¦¨...'}),
        }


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
            'name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. Mega Deals or Flash Sale'}),
            'slug': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. mega-deals or flash-sale'}),
            'campaign_type': forms.Select(attrs={'class': 'form-select'}),
            'product_badge': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. MEGA SALE or FLASH SALE'}),
            'badge_text': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. 9.9 ANNIVERSARY SALE'}),
            'title': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. MEGA DEALS or FLASH SALE'}),
            'subtitle': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. Mega Discounts, Mega savings'}),
            'side_badge_text': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. BEST PRICES'}),
            'banner_image': forms.ClearableFileInput(attrs={'class': 'form-control'}),
            'theme_color': forms.Select(attrs={'class': 'form-select'}),
            'ribbon_title': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. Best of Mega Deals or Deals You Will Love'}),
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
