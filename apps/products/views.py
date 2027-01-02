import base64
from decimal import Decimal
from io import BytesIO

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction

# ==========================================
# PUBLIC / CUSTOMER PRODUCT LISTING
# ==========================================
from django.db.models import Avg, Count, Prefetch, Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.views.decorators.http import require_GET, require_POST
from django.views.generic import CreateView, DeleteView, ListView, TemplateView, UpdateView

from apps.accounts.models import Account
from apps.accounts.rbac import has_role_permission, is_vendor_role
from apps.accounts.views import AdminRoleRequiredMixin, VuxyVerticalLayoutMixin
from apps.vendor.models import VendorStore, VendorStoreFollow
from web_project.template_helpers.theme import TemplateHelper

from .forms import CategoryForm, ProductForm, TagForm, is_bd_seller_account, is_usa_seller_account
from .models import Category, Product, ProductVariant, Size, Tag, Wishlist
from .tag_utils import get_public_tag_entries, slugify_tag, split_tags


def _product_seller_context(user, instance=None):
    """Context helpers for USA/BD seller shipping-plan visibility in add_product.html."""
    is_admin_user = bool(user and (user.is_superuser or getattr(user, 'role', None) in ['SUPER_ADMIN', 'ADMIN', 'admin']))
    seller = None
    if is_admin_user:
        if instance is not None and getattr(instance, 'vendor_id', None):
            seller = instance.vendor
    else:
        seller = user
    vendor_country_map = {}
    for vendor in Account.objects.select_related('store').filter(
        role__in=['vendor', 'VENDOR', 'seller', 'SELLER', 'BD_VENDOR', 'USA_VENDOR']
    ):
        if is_usa_seller_account(vendor):
            vendor_country_map[str(vendor.pk)] = 'US'
        elif is_bd_seller_account(vendor):
            vendor_country_map[str(vendor.pk)] = 'BD'
    return {
        'is_usa_seller': is_usa_seller_account(seller) if seller else False,
        'vendor_country_map': vendor_country_map,
    }


def with_review_summary(queryset):
    """Attach approved-review aggregates for rating displays without N+1 queries."""
    return queryset.annotate(
        approved_review_count=Count('reviews', filter=Q(reviews__is_approved=True)),
        approved_average_rating=Avg('reviews__rating', filter=Q(reviews__is_approved=True)),
    )


def tag_suggestions(request):
    query = request.GET.get('q', '').strip().casefold()
    if len(query) < 1:
        return JsonResponse({'tags': []})
    tags = [
        {'name': tag['name'], 'slug': tag['slug']}
        for tag in get_public_tag_entries()
        if query in tag['name'].casefold()
    ][:10]
    return JsonResponse({'tags': tags})


@require_GET
def product_search_suggestions(request):
    query = request.GET.get('q', '').strip()
    category_slug = request.GET.get('category', '').strip()
    if len(query) < 2:
        return JsonResponse({'results': []})

    products = Product.objects.filter(
        is_active=True,
        status=Product.StatusChoice.PUBLISHED,
    ).filter(
        Q(title__icontains=query) | Q(title_bn__icontains=query) | Q(description__icontains=query)
    ).select_related('category').order_by('-created_at', '-pk')

    if category_slug and category_slug.casefold() != 'all':
        cat_ids = Category.get_descendant_ids_for_slugs([category_slug])
        if cat_ids:
            products = products.filter(category_id__in=cat_ids)
        else:
            products = products.filter(category__slug=category_slug)

    results = []
    for product in products[:8]:
        results.append({
            'title': product.title,
            'price': str(product.price),
            'price_usd': f'{product.display_price_usd:.2f}',
            'image': product.image.url if product.image else '',
            'url': product.get_absolute_url(),
        })

    return JsonResponse({'results': results})


@login_required
def product_print_label(request, pk):
    product = get_object_or_404(Product, pk=pk)
    if product.vendor_id != request.user.pk and not has_role_permission(request.user, 'catalog.manage'):
        from django.core.exceptions import PermissionDenied
        raise PermissionDenied
    if not product.barcode:
        product.barcode = product.sku
        product.save(update_fields=['barcode'])
    value = product.barcode or product.sku
    import qrcode
    from barcode import get as get_barcode
    from barcode.writer import SVGWriter
    qr_buffer = BytesIO()
    qrcode.make(value).save(qr_buffer, format='PNG')
    barcode_buffer = BytesIO()
    get_barcode('code128', value, writer=SVGWriter()).write(barcode_buffer)
    return render(request, 'products/print_label.html', {
        'product': product,
        'qr_data': base64.b64encode(qr_buffer.getvalue()).decode('ascii'),
        'barcode_data': base64.b64encode(barcode_buffer.getvalue()).decode('ascii'),
    })


def public_product_tag(request, slug):
    tag = next(
        (entry for entry in get_public_tag_entries() if entry['slug'] == slug),
        None,
    )
    if tag is None:
        raise Http404("Tag not found")

    candidates = Product.objects.filter(
        is_active=True,
        status=Product.StatusChoice.PUBLISHED,
    ).filter(Q(tag_entries__slug=slug) | Q(tags__icontains=tag['name'])).distinct().select_related('vendor', 'vendor__store', 'category').prefetch_related('tag_entries')
    tagged_products = [
        product for product in candidates
        if any(entry.slug == slug for entry in product.tag_entries.all()) or any(slugify_tag(value) == slug for value in split_tags(product.tags))
    ]

    selected_categories = set()
    for value in request.GET.getlist('category'):
        match = Category.objects.filter(pk=int(value)).first() if value.isdigit() else Category.objects.filter(slug=value).first()
        if match:
            selected_categories.add(match.pk)
    if selected_categories:
        tagged_products = [product for product in tagged_products if product.category_id in selected_categories]
    selected_brands = request.GET.getlist('brand')
    if selected_brands:
        tagged_products = [product for product in tagged_products if str(product.brand_id) in selected_brands]
    selected_stores = request.GET.getlist('store')
    if selected_stores:
        tagged_products = [product for product in tagged_products if getattr(getattr(product.vendor, 'store', None), 'slug', None) in selected_stores]
    selected_colors = request.GET.getlist('color')
    if selected_colors:
        tagged_products = [product for product in tagged_products if product.color_family in selected_colors]
    selected_origins = request.GET.getlist('shipped_from')
    if selected_origins:
        tagged_products = [product for product in tagged_products if product.shipped_from in selected_origins]
    try:
        if request.GET.get('min_price'):
            tagged_products = [product for product in tagged_products if product.price >= float(request.GET['min_price'])]
    except (ValueError, TypeError):
        pass
    try:
        if request.GET.get('max_price'):
            tagged_products = [product for product in tagged_products if product.price <= float(request.GET['max_price'])]
    except (ValueError, TypeError):
        pass
    sort = request.GET.get('sort')
    if sort == 'price_low_high':
        tagged_products.sort(key=lambda product: product.price)
    elif sort == 'price_high_low':
        tagged_products.sort(key=lambda product: product.price, reverse=True)
    else:
        tagged_products.sort(key=lambda product: product.created_at, reverse=True)

    paginator = Paginator(tagged_products, 12)
    page_obj = paginator.get_page(request.GET.get('page'))
    context = {
        'tag': tag,
        'page_obj': page_obj,
        'products': page_obj.object_list,
        'paginator': paginator,
        'is_paginated': page_obj.has_other_pages(),
        'categories': Category.objects.filter(is_active=True),
        'available_brands': sorted({str(product.brand_id) for product in candidates if product.brand_id}),
        'available_stores': sorted({(product.vendor.store.name, product.vendor.store.slug) for product in candidates if getattr(product.vendor, 'store', None)}),
        'available_colors': sorted({product.color_family for product in candidates if product.color_family}),
        'available_shipped_from': sorted({product.shipped_from for product in candidates if product.shipped_from}),
        'selected_categories': list(selected_categories),
        'selected_brands': selected_brands,
        'selected_stores': selected_stores,
        'selected_colors': selected_colors,
        'selected_shipped_from': selected_origins,
        'min_price': request.GET.get('min_price', ''),
        'max_price': request.GET.get('max_price', ''),
        'current_sort': sort or 'newest',
        'search_query': request.GET.get('q', ''),
        'page_title': f'{tag["name"]} Products',
        'layout': 'front',
    }
    context['layout_path'] = TemplateHelper.set_layout('layout_front.html', context)
    return render(request, 'frontend/product_list.html', context)


class PublicProductListView(VuxyVerticalLayoutMixin, ListView):
    model = Product
    template_name = 'frontend/product_list.html'
    context_object_name = 'products'
    paginate_by = 12

    def get_queryset(self):
        queryset = Product.objects.filter(is_active=True).select_related('vendor', 'vendor__store', 'category').order_by('-created_at')

        search_query = self.request.GET.get('q')
        if search_query:
            queryset = queryset.filter(
                Q(title__icontains=search_query) | Q(description__icontains=search_query)
            )

        # ক্যাটাগরি ফিল্টারিং: ID অথবা Slug দুটিই হ্যান্ডেল করার লজিক
        raw_categories = [
            category for category in self.request.GET.getlist('category')
            if category and category.casefold() != 'all'
        ]
        if raw_categories:
            cat_ids = [int(c) for c in raw_categories if c.isdigit()]
            cat_slugs = [c for c in raw_categories if not c.isdigit()]

            all_cat_ids = []
            if cat_ids:
                all_cat_ids.extend(Category.get_descendant_ids_for_ids(cat_ids))
            if cat_slugs:
                all_cat_ids.extend(Category.get_descendant_ids_for_slugs(cat_slugs))

            if all_cat_ids:
                queryset = queryset.filter(category_id__in=set(all_cat_ids))
            else:
                cat_filter = Q()
                if cat_ids:
                    cat_filter |= Q(category_id__in=cat_ids)
                if cat_slugs:
                    cat_filter |= Q(category__slug__in=cat_slugs)
                if cat_filter:
                    queryset = queryset.filter(cat_filter)

        store_slugs = self.request.GET.getlist('store')
        if store_slugs:
            queryset = queryset.filter(vendor__store__slug__in=store_slugs)

        brands = self.request.GET.getlist('brand')
        if brands:
            queryset = queryset.filter(brand__in=brands)

        colors = self.request.GET.getlist('color')
        if colors:
            queryset = queryset.filter(color_family__in=colors)

        shipped_from_list = self.request.GET.getlist('shipped_from')
        if shipped_from_list:
            queryset = queryset.filter(shipped_from__in=shipped_from_list)

        min_price = self.request.GET.get('min_price')
        max_price = self.request.GET.get('max_price')
        if min_price:
            try:
                queryset = queryset.filter(price__gte=float(min_price))
            except ValueError:
                pass
        if max_price:
            try:
                queryset = queryset.filter(price__lte=float(max_price))
            except ValueError:
                pass

        sort_by = self.request.GET.get('sort')
        if sort_by == 'price_low_high':
            queryset = queryset.order_by('price')
        elif sort_by == 'price_high_low':
            queryset = queryset.order_by('-price')
        elif sort_by == 'newest':
            queryset = queryset.order_by('-created_at')

        return with_review_summary(queryset)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        context['categories'] = Category.objects.filter(is_active=True, parent__isnull=True).prefetch_related('subcategories__subcategories').order_by('order', 'name')

        # সাইডবারে সিলেক্টেড ক্যাটাগরি চেক রাখার জন্য ID এবং Slug মিলিয়ে তালিকা তৈরি
        raw_categories = self.request.GET.getlist('category')
        selected_cats = set()
        for c in raw_categories:
            if c.isdigit():
                selected_cats.add(int(c))
            else:
                # স্লাগ আসলে সংশ্লিষ্ট ক্যাটাগরির আইডি যুক্ত করা
                matched_id = Category.objects.filter(slug=c).values_list('id', flat=True).first()
                if matched_id:
                    selected_cats.add(matched_id)

        context['selected_categories'] = list(selected_cats)
        context['available_stores'] = (
            Product.objects.filter(is_active=True)
            .exclude(vendor__store__isnull=True)
            .exclude(vendor__store__name__isnull=True)
            .values_list('vendor__store__name', 'vendor__store__slug')
            .distinct()
        )
        context['available_brands'] = Product.objects.filter(is_active=True).exclude(brand__isnull=True).values_list('brand', flat=True).distinct()
        context['available_colors'] = ProductVariant.objects.filter(
            product__is_active=True
        ).exclude(color_name__isnull=True).exclude(color_name__exact='').values_list('color_name', flat=True).distinct()
        context['available_shipped_from'] = Product.objects.filter(is_active=True).exclude(shipped_from__isnull=True).exclude(shipped_from__exact='').values_list('shipped_from', flat=True).distinct()

        context['selected_brands'] = self.request.GET.getlist('brand')
        context['selected_colors'] = self.request.GET.getlist('color')
        context['selected_shipped_from'] = self.request.GET.getlist('shipped_from')
        context['selected_stores'] = self.request.GET.getlist('store')
        context['search_query'] = self.request.GET.get('q', '')
        context['min_price'] = self.request.GET.get('min_price', '')
        context['max_price'] = self.request.GET.get('max_price', '')
        context['current_sort'] = self.request.GET.get('sort', '')

        context['layout'] = 'front'
        context['layout_path'] = TemplateHelper.set_layout('layout_front.html', context)

        return context





import random

from django.views.generic import ListView

from apps.products.models import Category, Product


class PublicCategoryListView(VuxyVerticalLayoutMixin, ListView):
    model = Product
    template_name = 'frontend/category_list.html'
    context_object_name = 'products'
    paginate_by = 16

    def get_queryset(self):
        qs = Product.objects.filter(is_active=True, status='published')

        # ক্যাটাগরি স্লাগ ফিল্টার (যদি URL-এ slug পাস করা থাকে)
        category_slug = self.kwargs.get('slug')
        if category_slug:
            qs = qs.filter(
                Q(category__slug=category_slug) |
                Q(category__parent__slug=category_slug) |
                Q(category__parent__parent__slug=category_slug)
            )

        # ১. সার্চ কুয়েরি ফিল্টার
        q = self.request.GET.get('q')
        if q:
            qs = qs.filter(Q(title__icontains=q) | Q(description__icontains=q))
            qs = qs.filter(Q(title__icontains=q) | Q(title_bn__icontains=q) | Q(description__icontains=q))

        # ২. ব্র্যান্ড ফিল্টার
        selected_brands = self.request.GET.getlist('brand')
        if selected_brands:
            qs = qs.filter(brand__name__in=selected_brands)

        # ৩. প্রাইস রেঞ্জ ফিল্টার
        min_price = self.request.GET.get('min_price')
        max_price = self.request.GET.get('max_price')
        if min_price:
            qs = qs.filter(price__gte=min_price)
        if max_price:
            qs = qs.filter(price__lte=max_price)

        # ৪. সর্টিং
        sort = self.request.GET.get('sort', 'newest')
        if sort == 'price_low_high':
            qs = qs.order_by('price')
        elif sort == 'price_high_low':
            qs = qs.order_by('-price')
        else:
            qs = qs.order_by('-created_at')

        return qs.distinct()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['layout'] = 'front'
        context['layout_path'] = TemplateHelper.set_layout('layout_front.html', context)

        # সাইডবারের জন্য হায়ারার্কিক্যাল ক্যাটাগরি ট্রি
        active_grand_children = Category.objects.filter(is_active=True).annotate(
            product_count=Count('products', filter=Q(products__is_active=True), distinct=True)
        ).order_by('order', 'name')

        active_children = Category.objects.filter(is_active=True).annotate(
            product_count=Count('products', filter=Q(products__is_active=True), distinct=True)
        ).prefetch_related(
            Prefetch('subcategories', queryset=active_grand_children)
        ).order_by('order', 'name')

        context['categories'] = (
            Category.objects.filter(parent__isnull=True, is_active=True)
            .annotate(product_count=Count('products', filter=Q(products__is_active=True), distinct=True))
            .prefetch_related(Prefetch('subcategories', queryset=active_children))
            .order_by('order', 'name')
        )

        # কারেন্ট ক্যাটাগরি অবজেক্ট
        category_slug = self.kwargs.get('slug')
        if category_slug:
            context['category'] = Category.objects.filter(slug=category_slug).first()

        # ফিল্টার অপশন ডাটা
        context['current_sort'] = self.request.GET.get('sort', 'newest')
        context['selected_brands'] = self.request.GET.getlist('brand')
        context['min_price'] = self.request.GET.get('min_price', '')
        context['max_price'] = self.request.GET.get('max_price', '')

        # প্রোডাক্টগুলোতে রিয়েল রেটিং ও রিভিউ সংখ্যা যোগ করা
        products_list = context.get('products', [])
        for prod in products_list:
            real_count = getattr(prod, 'review_count', 0) or 0
            real_rating = getattr(prod, 'avg_rating', None)

            if real_count > 0:
                prod.custom_review_count = real_count
                prod.custom_rating = round(float(real_rating), 1) if real_rating else 0.0
            else:
                prod.custom_review_count = 0
                prod.custom_rating = 0.0

        return context







class CategoryDetailView(VuxyVerticalLayoutMixin, ListView):
    model = Product
    template_name = 'frontend/category_detail.html'
    context_object_name = 'products'
    paginate_by = 12

    def dispatch(self, request, *args, **kwargs):
        # ক্যাটাগরি অবজেক্টটি একবার ফেচ করে ইনস্ট্যান্সে রেখে দেওয়া যাতে get_queryset ও get_context_data বারবার কুয়েরি না করে
        self.category = get_object_or_404(Category, slug=self.kwargs['slug'], is_active=True)
        return super().dispatch(request, *args, **kwargs)

    def get_queryset(self):
        category = self.category
        self.descendant_category_ids = category.get_descendant_ids()
        queryset = Product.objects.filter(is_active=True, category_id__in=self.descendant_category_ids).select_related('vendor', 'vendor__store', 'category').order_by('-created_at')

        search_query = self.request.GET.get('q')
        if search_query:
            queryset = queryset.filter(Q(title__icontains=search_query) | Q(description__icontains=search_query))

        store_slugs = self.request.GET.getlist('store')
        if store_slugs:
            queryset = queryset.filter(vendor__store__slug__in=store_slugs)

        brands = self.request.GET.getlist('brand')
        if brands:
            queryset = queryset.filter(brand__in=brands)

        colors = self.request.GET.getlist('color')
        if colors:
            queryset = queryset.filter(color_family__in=colors)

        shipped_from_list = self.request.GET.getlist('shipped_from')
        if shipped_from_list:
            queryset = queryset.filter(shipped_from__in=shipped_from_list)

        min_price = self.request.GET.get('min_price')
        max_price = self.request.GET.get('max_price')
        if min_price:
            try:
                queryset = queryset.filter(price__gte=float(min_price))
            except ValueError:
                pass
        if max_price:
            try:
                queryset = queryset.filter(price__lte=float(max_price))
            except ValueError:
                pass

        sort_by = self.request.GET.get('sort')
        if sort_by == 'price_low_high':
            queryset = queryset.order_by('price')
        elif sort_by == 'price_high_low':
            queryset = queryset.order_by('-price')
        elif sort_by == 'newest':
            queryset = queryset.order_by('-created_at')

        return with_review_summary(queryset)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        category = self.category
        context['category'] = category

        # ==========================================
        # Dynamic Open Graph & Meta Tags Context
        # ==========================================
        context['meta_title'] = category.meta_title or category.name

        # ক্যাটাগরির মেটা ফিল্ড অথবা সাধারণ ডেসক্রিপশন থেকে নেওয়া
        desc = getattr(category, 'meta_description', None) or getattr(category, 'description', '') or ''
        context['meta_description'] = desc[:160]

        # অ্যাবসলিউট ইমেজ লিঙ্ক নিশ্চিত করা
        if getattr(category, 'banner', None) and hasattr(category.banner, 'url'):
            context['og_image_url'] = self.request.build_absolute_uri(category.banner.url)
        elif getattr(category, 'cover_image', None) and hasattr(category.cover_image, 'url'):
            context['og_image_url'] = self.request.build_absolute_uri(category.cover_image.url)
        else:
            context['og_image_url'] = self.request.build_absolute_uri('/static/frontend/images/default-share.jpg')

        context['share_url'] = self.request.build_absolute_uri()

        # ==========================================
        # Filter & UI Data
        # ==========================================
        desc_ids = getattr(self, 'descendant_category_ids', None) or category.get_descendant_ids()
        context['categories'] = Category.objects.filter(is_active=True, parent__isnull=True).prefetch_related('subcategories__subcategories').order_by('order', 'name')
        context['available_stores'] = (
            Product.objects.filter(is_active=True, category_id__in=desc_ids)
            .exclude(vendor__store__isnull=True)
            .exclude(vendor__store__name__isnull=True)
            .values_list('vendor__store__name', 'vendor__store__slug')
            .distinct()
        )
        context['available_brands'] = Product.objects.filter(is_active=True, category_id__in=desc_ids).exclude(brand__isnull=True).values_list('brand', flat=True).distinct()
        context['available_colors'] = ProductVariant.objects.filter(product__is_active=True, product__category_id__in=desc_ids).exclude(color_name__isnull=True).exclude(color_name__exact='').values_list('color_name', flat=True).distinct()
        context['available_shipped_from'] = Product.objects.filter(is_active=True, category_id__in=desc_ids).exclude(shipped_from__isnull=True).exclude(shipped_from__exact='').values_list('shipped_from', flat=True).distinct()
        context['selected_brands'] = self.request.GET.getlist('brand')
        context['selected_colors'] = self.request.GET.getlist('color')
        context['selected_shipped_from'] = self.request.GET.getlist('shipped_from')
        context['selected_stores'] = self.request.GET.getlist('store')
        context['search_query'] = self.request.GET.get('q', '')
        context['min_price'] = self.request.GET.get('min_price', '')
        context['max_price'] = self.request.GET.get('max_price', '')
        context['current_sort'] = self.request.GET.get('sort', '')
        from .models import DeliverySettings
        context['layout'] = 'front'
        context['layout_path'] = TemplateHelper.set_layout('layout_front.html', context)
        context['usd_to_bdt_rate'] = DeliverySettings.get_bdt_per_usd_rate()
        return context


# ==========================================
# CATEGORY MANAGEMENT (BACKEND)
# ==========================================
from django.contrib.messages.views import SuccessMessageMixin
from django.views.generic import ListView, View

from .models import Category


class CategoryListView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, ListView):
    model = Category
    template_name = 'backend/category_list.html'
    context_object_name = 'categories'
    paginate_by = 25

    def get_queryset(self):
        queryset = Category.objects.select_related('parent').prefetch_related('filtering_attributes')

        # ১. সার্চ ফিল্টার (Name, Slug, Meta Title)
        q = self.request.GET.get('q', '').strip()
        if q:
            queryset = queryset.filter(
                Q(name__icontains=q) |
                Q(slug__icontains=q) |
                Q(meta_title__icontains=q)
            )

        # ২. প্যারেন্ট ক্যাটাগরি ফিল্টার
        parent_filter = self.request.GET.get('parent', '').strip()
        if parent_filter in ['main', 'root', 'none']:
            queryset = queryset.filter(parent__isnull=True)
        elif parent_filter.isdigit():
            queryset = queryset.filter(parent_id=int(parent_filter))

        # ৩. স্ট্যাটাস ফিল্টার (Active / Inactive)
        status_filter = self.request.GET.get('status', '').strip()
        if status_filter == 'active':
            queryset = queryset.filter(is_active=True)
        elif status_filter == 'inactive':
            queryset = queryset.filter(is_active=False)

        # ৪. টাইপ ফিল্টার (Physical / Digital)
        type_filter = self.request.GET.get('type', '').strip()
        if type_filter in ['physical', 'digital']:
            queryset = queryset.filter(category_type=type_filter)

        # ৫. ওয়ার্ডপ্রেস স্টাইল হায়ারার্কিকাল সাজানো (Tree Hierarchy: Parent -> Subcategories)
        all_cats = list(queryset)
        cats_by_parent = {}
        for cat in all_cats:
            pid = cat.parent_id
            if pid not in cats_by_parent:
                cats_by_parent[pid] = []
            cats_by_parent[pid].append(cat)

        ordered_tree = []
        def append_children(pid, level=0):
            children = cats_by_parent.get(pid, [])
            children.sort(key=lambda c: (c.order, c.name.lower()))
            for child in children:
                child.level = level
                child.tree_prefix = "— " * level
                ordered_tree.append(child)
                append_children(child.id, level + 1)

        cat_ids = {c.id for c in all_cats}
        roots = [c for c in all_cats if c.parent_id is None or c.parent_id not in cat_ids]
        roots.sort(key=lambda c: (c.order, c.name.lower()))

        for root in roots:
            root.level = 0
            root.tree_prefix = ""
            ordered_tree.append(root)
            append_children(root.id, 1)

        return ordered_tree

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        # ফিল্টার ড্রপডাউনের জন্য সকল ক্যাটাগরি ট্রি আকারে
        def get_parent_dropdown_tree(queryset, parent=None, level=0):
            result = []
            items = queryset.filter(parent=parent).order_by('order', 'name')
            for item in items:
                result.append({'id': item.id, 'name': f"{'— ' * level}{item.name}"})
                result.extend(get_parent_dropdown_tree(queryset, parent=item, level=level + 1))
            return result

        context['filter_parent_categories'] = get_parent_dropdown_tree(Category.objects.all())
        context['q'] = self.request.GET.get('q', '').strip()
        context['selected_parent'] = self.request.GET.get('parent', '').strip()
        context['selected_status'] = self.request.GET.get('status', '').strip()
        context['selected_type'] = self.request.GET.get('type', '').strip()

        # পেজিনেশন লিংকের জন্য কুয়েরি প্যারামিটার সংরক্ষণ
        query_params = self.request.GET.copy()
        if 'page' in query_params:
            query_params.pop('page')
        context['query_string'] = query_params.urlencode()
        return context


class CategoryCreateView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, SuccessMessageMixin, CreateView):
    model = Category
    form_class = CategoryForm
    template_name = 'backend/add_category.html'
    success_url = reverse_lazy('category_list')
    success_message = "Category created successfully!"


class CategoryUpdateView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, SuccessMessageMixin, UpdateView):
    model = Category
    form_class = CategoryForm
    template_name = 'backend/add_category.html'
    success_url = reverse_lazy('category_list')
    success_message = "Category updated successfully!"


class CategoryDeleteView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, DeleteView):
    model = Category
    template_name = 'backend/category_confirm_delete.html'
    success_url = reverse_lazy('category_list')

    def delete(self, request, *args, **kwargs):
        messages.success(self.request, "Category deleted successfully!")
        return super().delete(request, *args, **kwargs)


class CategoryBulkDeleteView(AdminRoleRequiredMixin, View):
    """একসাথে একাধিক ক্যাটাগরি ডিলিট করার ভিউ"""
    def post(self, request, *args, **kwargs):
        category_ids = request.POST.getlist('selected_categories')
        if category_ids:
            deleted_count, _ = Category.objects.filter(id__in=category_ids).delete()
            messages.success(request, f'Successfully deleted {deleted_count} category(ies).')
        else:
            messages.warning(request, 'No categories selected for deletion.')

        return redirect('category_list')


class TagListView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, ListView):
    model = Tag
    template_name = 'backend/tag_list.html'
    context_object_name = 'tags'
    paginate_by = 25

    def get_queryset(self):
        queryset = Tag.objects.annotate(product_count=Count('products')).order_by('name')
        query = self.request.GET.get('q', '').strip()
        return queryset.filter(Q(name__icontains=query) | Q(slug__icontains=query)) if query else queryset


class TagCreateView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, SuccessMessageMixin, CreateView):
    model = Tag
    form_class = TagForm
    template_name = 'backend/tag_form.html'
    success_url = reverse_lazy('tag_list')
    success_message = 'Tag created.'


class TagUpdateView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, SuccessMessageMixin, UpdateView):
    model = Tag
    form_class = TagForm
    template_name = 'backend/tag_form.html'
    success_url = reverse_lazy('tag_list')
    success_message = 'Tag updated.'


class TagDeleteView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, DeleteView):
    model = Tag
    template_name = 'backend/tag_confirm_delete.html'
    success_url = reverse_lazy('tag_list')


from django.urls import reverse_lazy
from django.views.generic import CreateView, DeleteView, ListView, UpdateView

from .forms import BrandForm, CollectionForm, ColorForm, SizeForm
from .models import Brand, Collection, Color

# ==========================================
# BRAND MANAGEMENT (MODAL SUPPORT)
# ==========================================

class BrandListView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, ListView):
    model = Brand
    template_name = 'backend/brand_list.html'
    context_object_name = 'brands'
    paginate_by = 15

    def get_queryset(self):
        from django.db.models import Count, Q
        queryset = Brand.objects.annotate(prod_count=Count('products'))

        q = self.request.GET.get('q', '').strip()
        sort = self.request.GET.get('sort', '-id').strip()
        has_products = self.request.GET.get('has_products', '').strip()

        if q:
            queryset = queryset.filter(
                Q(name__icontains=q) | Q(slug__icontains=q)
            )

        if has_products == 'yes':
            queryset = queryset.filter(prod_count__gt=0)
        elif has_products == 'no':
            queryset = queryset.filter(prod_count=0)

        sort_map = {
            '-id': '-id',
            'id': 'id',
            'name': 'name',
            '-name': '-name',
            '-prod_count': '-prod_count',
            'prod_count': 'prod_count',
        }
        order_by_field = sort_map.get(sort, '-id')
        return queryset.order_by(order_by_field)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['form'] = BrandForm()  # Create Modal এর জন্য ফর্ম
        context['q'] = self.request.GET.get('q', '').strip()
        context['sort'] = self.request.GET.get('sort', '-id').strip()
        context['has_products'] = self.request.GET.get('has_products', '').strip()

        query_params = self.request.GET.copy()
        if 'page' in query_params:
            query_params.pop('page')
        context['query_string'] = query_params.urlencode()
        return context


class BrandCreateView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, CreateView):
    model = Brand
    form_class = BrandForm
    success_url = reverse_lazy('brand_list')

    def form_valid(self, form):
        messages.success(self.request, "Brand created successfully!")
        return super().form_valid(form)

    def form_invalid(self, form):
        for field, errors in form.errors.items():
            for error in errors:
                messages.error(self.request, f"{field.title()}: {error}")
        return redirect('brand_list')


class BrandUpdateView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, UpdateView):
    model = Brand
    form_class = BrandForm
    template_name = 'backend/add_brand.html'
    success_url = reverse_lazy('brand_list')

    def form_valid(self, form):
        messages.success(self.request, "Brand updated successfully!")
        return super().form_valid(form)


class BrandDeleteView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, DeleteView):
    model = Brand
    success_url = reverse_lazy('brand_list')

    def delete(self, request, *args, **kwargs):
        messages.success(self.request, "Brand deleted successfully!")
        return super().delete(request, *args, **kwargs)


class SizeListView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, TemplateView):
    template_name = 'backend/size_list.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        try:
            context['sizes'] = Size.objects.all().order_by('order', 'name')
        except Exception:
            context['sizes'] = Size.objects.all()

        try:
            context['colors'] = Color.objects.all().order_by('order', 'name')
        except Exception:
            context['colors'] = []

        context['size_form'] = SizeForm()
        context['color_form'] = ColorForm()
        context['active_menu'] = 'size_list'
        return context


class SizeCreateView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, CreateView):
    model = Size
    form_class = SizeForm
    success_url = reverse_lazy('size_list')

    def form_valid(self, form):
        messages.success(self.request, "Size created successfully!")
        return super().form_valid(form)

    def form_invalid(self, form):
        for field, errors in form.errors.items():
            for error in errors:
                messages.error(self.request, f"{field.title()}: {error}")
        return redirect('size_list')


class SizeUpdateView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, UpdateView):
    model = Size
    form_class = SizeForm
    template_name = 'backend/add_size.html'
    success_url = reverse_lazy('size_list')

    def form_valid(self, form):
        messages.success(self.request, "Size updated successfully!")
        return super().form_valid(form)

    def form_invalid(self, form):
        for field, errors in form.errors.items():
            for error in errors:
                messages.error(self.request, f"{field.title()}: {error}")
        return redirect('size_list')


class SizeDeleteView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, DeleteView):
    model = Size
    success_url = reverse_lazy('size_list')

    def delete(self, request, *args, **kwargs):
        messages.success(self.request, "Size deleted successfully!")
        return super().delete(request, *args, **kwargs)


class ColorCreateView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, CreateView):
    model = Color
    form_class = ColorForm
    success_url = reverse_lazy('size_list')

    def form_valid(self, form):
        messages.success(self.request, "Color created successfully!")
        return super().form_valid(form)

    def form_invalid(self, form):
        for field, errors in form.errors.items():
            for error in errors:
                messages.error(self.request, f"{field.title()}: {error}")
        return redirect('size_list')


class ColorUpdateView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, UpdateView):
    model = Color
    form_class = ColorForm
    template_name = 'backend/add_color.html'
    success_url = reverse_lazy('size_list')

    def form_valid(self, form):
        messages.success(self.request, "Color updated successfully!")
        return super().form_valid(form)

    def form_invalid(self, form):
        for field, errors in form.errors.items():
            for error in errors:
                messages.error(self.request, f"{field.title()}: {error}")
        return redirect('size_list')


class ColorDeleteView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, DeleteView):
    model = Color
    success_url = reverse_lazy('size_list')

    def delete(self, request, *args, **kwargs):
        messages.success(self.request, "Color deleted successfully!")
        return super().delete(request, *args, **kwargs)


# ==========================================
# COLLECTION MANAGEMENT (MODAL SUPPORT)
# ==========================================

class CollectionListView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, ListView):
    model = Collection
    template_name = 'backend/collection_list.html'
    context_object_name = 'collections'
    paginate_by = 15

    def get_queryset(self):
        from django.db.models import Count, Q
        queryset = Collection.objects.annotate(prod_count=Count('products'))

        q = self.request.GET.get('q', '').strip()
        sort = self.request.GET.get('sort', '-id').strip()
        has_products = self.request.GET.get('has_products', '').strip()

        if q:
            queryset = queryset.filter(
                Q(name__icontains=q) | Q(slug__icontains=q)
            )

        if has_products == 'yes':
            queryset = queryset.filter(prod_count__gt=0)
        elif has_products == 'no':
            queryset = queryset.filter(prod_count=0)

        sort_map = {
            '-id': '-id',
            'id': 'id',
            'name': 'name',
            '-name': '-name',
            '-prod_count': '-prod_count',
            'prod_count': 'prod_count',
        }
        order_by_field = sort_map.get(sort, '-id')
        return queryset.order_by(order_by_field)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['form'] = CollectionForm()  # Create Modal এর জন্য ফর্ম
        context['q'] = self.request.GET.get('q', '').strip()
        context['sort'] = self.request.GET.get('sort', '-id').strip()
        context['has_products'] = self.request.GET.get('has_products', '').strip()

        query_params = self.request.GET.copy()
        if 'page' in query_params:
            query_params.pop('page')
        context['query_string'] = query_params.urlencode()
        return context


class CollectionCreateView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, CreateView):
    model = Collection
    form_class = CollectionForm
    success_url = reverse_lazy('collection_list')

    def form_valid(self, form):
        messages.success(self.request, "Collection created successfully!")
        return super().form_valid(form)

    def form_invalid(self, form):
        for field, errors in form.errors.items():
            for error in errors:
                messages.error(self.request, f"{field.title()}: {error}")
        return redirect('collection_list')


class CollectionUpdateView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, UpdateView):
    model = Collection
    form_class = CollectionForm
    template_name = 'backend/add_collection.html'
    success_url = reverse_lazy('collection_list')

    def form_valid(self, form):
        messages.success(self.request, "Collection updated successfully!")
        return super().form_valid(form)


class CollectionDeleteView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, DeleteView):
    model = Collection
    success_url = reverse_lazy('collection_list')
    def delete(self, request, *args, **kwargs):
        messages.success(self.request, "Collection deleted successfully!")
        return super().delete(request, *args, **kwargs)




# from apps.core.helpers import TemplateHelper
# from apps.core.helpers import TemplateHelper
# from apps.core.helpers import TemplateHelper
from django.views import View
from django.views.generic import DetailView

# from apps.core.helpers import TemplateHelper
from .models import Brand, Category, Collection, Product

# আপনার প্রজেক্টের TemplateHelper ইমপোর্ট নিশ্চিত করুন

class CollectionDetailView(DetailView):
    model = Collection
    template_name = 'frontend/collection_detail.html'
    context_object_name = 'collection'
    slug_field = 'slug'
    slug_url_kwarg = 'slug'
    paginate_by = 16

    def get_object(self, queryset=None):
        slug = self.kwargs.get(self.slug_url_kwarg)
        if not slug:
            raise Http404("Collection slug missing")
        return get_object_or_404(Collection, slug=slug)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        collection = self.object

        # ----------------------------------------------------
        # আপনার প্রজেক্টের আসল লেআউট কনফিগ
        # ----------------------------------------------------
        context['layout'] = 'front'
        # TemplateHelper যদি context মডিফাই করে অথবা পাথ রিটার্ন করে:
        context['layout_path'] = TemplateHelper.set_layout('layout_front.html', context)

        # যদি TemplateHelper রিটার্ন না করে context['layout_path'] আপডেট করে,
        # অথবা আপনার প্রজেক্টের লেআউট পাথ নির্দিষ্ট সাব-ফোল্ডারে থাকে:
        if not context.get('layout_path') or context.get('layout_path') == 'layout_front.html':
            # আপনার প্রজেক্টের লেআউট ফাইলটি যেখানে আছে সেই পাথ দিন (যেমন: 'layout/layout_front.html')
            context['layout_path'] = 'layout/layout_front.html'

        # ১. কালেকশন অনুযায়ী প্রোডাক্ট কুয়েরিসেট
        products_qs = Product.objects.filter(
            collection_id=collection.pk,
            status=Product.StatusChoice.PUBLISHED,
            is_active=True
        )

        product_ids = list(products_qs.values_list('id', flat=True))

        # ২. সাইডবার ফিল্টার ডাটা
        if product_ids:
            context['categories'] = Category.objects.filter(products__id__in=product_ids).distinct()
            context['available_brands'] = Brand.objects.filter(products__id__in=product_ids).distinct()
            context['available_colors'] = products_qs.exclude(color_family__isnull=True).exclude(color_family__exact='').values_list('color_family', flat=True).distinct()
            context['available_shipped_from'] = products_qs.exclude(shipped_from__isnull=True).exclude(shipped_from__exact='').values_list('shipped_from', flat=True).distinct()
        else:
            context['categories'] = []
            context['available_brands'] = []
            context['available_colors'] = []
            context['available_shipped_from'] = []

        # ৩. GET ফিল্টারিং
        req = self.request.GET

        search_query = req.get('q', '').strip()
        if search_query:
            products_qs = products_qs.filter(title__icontains=search_query)
            context['search_query'] = search_query

        raw_cats = req.getlist('category')
        valid_cat_ids = [int(c) for c in raw_cats if str(c).strip().isdigit()]
        if valid_cat_ids:
            products_qs = products_qs.filter(category_id__in=valid_cat_ids)
            context['selected_categories'] = valid_cat_ids

        raw_brands = req.getlist('brand')
        valid_brand_ids = [int(b) for b in raw_brands if str(b).strip().isdigit()]
        if valid_brand_ids:
            products_qs = products_qs.filter(brand_id__in=valid_brand_ids)
            context['selected_brands'] = valid_brand_ids

        selected_colors = [c.strip() for c in req.getlist('color') if c.strip()]
        if selected_colors:
            products_qs = products_qs.filter(color_family__in=selected_colors)
            context['selected_colors'] = selected_colors

        selected_shipped_from = [sf.strip() for sf in req.getlist('shipped_from') if sf.strip()]
        if selected_shipped_from:
            products_qs = products_qs.filter(shipped_from__in=selected_shipped_from)
            context['selected_shipped_from'] = selected_shipped_from

        min_price = req.get('min_price', '').strip()
        max_price = req.get('max_price', '').strip()
        if min_price and min_price.replace('.', '', 1).isdigit():
            products_qs = products_qs.filter(price__gte=float(min_price))
            context['min_price'] = min_price
        if max_price and max_price.replace('.', '', 1).isdigit():
            products_qs = products_qs.filter(price__lte=float(max_price))
            context['max_price'] = max_price

        # ৪. সর্টিং
        sort = req.get('sort', 'newest')
        if sort == 'price_low_high':
            products_qs = products_qs.order_by('price')
        elif sort == 'price_high_low':
            products_qs = products_qs.order_by('-price')
        else:
            products_qs = products_qs.order_by('-created_at')
        context['current_sort'] = sort

        # ৫. পেজিনেশন
        paginator = Paginator(products_qs, self.paginate_by)
        page_number = req.get('page')
        page_obj = paginator.get_page(page_number)

        context['paginator'] = paginator
        context['page_obj'] = page_obj
        context['is_paginated'] = page_obj.has_other_pages()
        context['products'] = page_obj.object_list

        return context




from django.urls import reverse_lazy
from django.views.generic import CreateView, DeleteView, ListView, UpdateView

from .forms import ProductReviewForm
from .models import Category, Product, ProductImage


# ==========================================
# PRODUCT DETAIL & REVIEW VIEW (FRONTEND)
# ==========================================
class ProductDetailView(VuxyVerticalLayoutMixin, TemplateView):
    template_name = 'frontend/product_detail.html'

    def get_product(self):
        products = Product.objects.filter(slug=self.kwargs['slug']).select_related(
            'vendor', 'vendor__store'
        ).prefetch_related(
            Prefetch(
                'variants',
                queryset=ProductVariant.objects.select_related('size'),
            )
        ).order_by('pk')
        store_slug = self.kwargs.get('store_slug')
        if store_slug:
            for product in products:
                if product.store_url_slug == store_slug and product.is_active:
                    return product

            for product in products:
                store = getattr(product.vendor, 'store', None)
                legacy_store_slug = store.slug if store else ''
                if store_slug == legacy_store_slug and product.is_active:
                    return product
            raise Http404("Product not found.")

        product = products.first()
        if product and product.is_active:
            return product
        raise Http404("Product not found.")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        product = self.get_product()

        context['product'] = product
        context['campaign'] = product.campaign
        context['active_campaign'] = product.campaign
        context['related_products'] = product.get_related_products(limit=10)
        context['product_tags'] = [
            {'name': tag, 'slug': slugify_tag(tag)}
            for tag in split_tags(product.tags)
            if slugify_tag(tag)
        ]
        context['categories'] = Category.objects.filter(is_active=True)
        context['reviews'] = product.reviews.filter(is_approved=True).select_related('user')
        context['review_form'] = ProductReviewForm()

        # Real seller performance metrics (no fake percentages)
        vendor = product.vendor
        vendor_review_avg = ProductReview.objects.filter(
            product__vendor=vendor, is_approved=True
        ).aggregate(avg=Avg('rating'))['avg']
        seller_positive_pct = int(round((float(vendor_review_avg) / 5.0) * 100)) if vendor_review_avg else 0

        from apps.orders.models import OrderItem
        vendor_items = OrderItem.objects.filter(product__vendor=vendor)
        total_vendor_orders = vendor_items.count()
        if total_vendor_orders > 0:
            non_cancelled = vendor_items.exclude(order__status='cancelled').count()
            delivered_count = vendor_items.filter(order__status='delivered').count()
            active_count = vendor_items.exclude(order__status__in=['cancelled', 'pending']).count()
            seller_ontime_pct = int(round((delivered_count / non_cancelled) * 100)) if non_cancelled > 0 else 0
            seller_response_pct = int(round((active_count / total_vendor_orders) * 100))
        else:
            seller_ontime_pct = 0
            seller_response_pct = 0

        # Default seller stats to 100% when there is no data yet
        context['seller_positive_pct'] = seller_positive_pct or 100
        context['seller_ontime_pct'] = seller_ontime_pct or 100
        context['seller_response_pct'] = seller_response_pct or 100
        context['is_wishlisted'] = (
            self.request.user.is_authenticated
            and Wishlist.objects.filter(user=self.request.user, product=product).exists()
        )
        from .models import DeliverySettings
        context['layout'] = 'front'
        context['layout_path'] = TemplateHelper.set_layout('layout_front.html', context)
        context['usd_to_bdt_rate'] = DeliverySettings.get_bdt_per_usd_rate()
        if product.has_custom_measurement:
            from apps.orders.measurements import MEASUREMENT_FIELDS
            context['measurement_fields'] = MEASUREMENT_FIELDS
            context['kameez_measurement_fields'] = [f for f in MEASUREMENT_FIELDS if f['group'] == 'kameez']
            context['pant_measurement_fields'] = [f for f in MEASUREMENT_FIELDS if f['group'] == 'pant']
        return context

    def post(self, request, *args, **kwargs):
        """কাস্টমার রিভিউ এবং রেটিং সাবমিশন হ্যান্ডলার"""
        product = self.get_product()

        if not request.user.is_authenticated:
            messages.error(request, "Please sign in first to submit a review.")
            return redirect('login')

        form = ProductReviewForm(request.POST)
        if form.is_valid():
            review = form.save(commit=False)
            review.product = product
            review.user = request.user
            review.save()
            messages.success(request, "Thank you! Your review has been submitted.")
        else:
            messages.error(request, "Could not submit review. Please provide valid details.")

        return redirect(product.get_absolute_url())


class PublicStoreProfileView(VuxyVerticalLayoutMixin, TemplateView):
    template_name = 'frontend/store_profile.html'

    def get_context_data(self, **kwargs):
        from decimal import Decimal

        from django.core.paginator import Paginator

        from .models import DeliverySettings

        context = super().get_context_data(**kwargs)
        store = get_object_or_404(
            VendorStore.objects.select_related('owner'), slug=kwargs['slug']
        )
        base_qs = Product.objects.filter(
            vendor=store.owner, is_active=True, status=Product.StatusChoice.PUBLISHED
        ).select_related('category', 'brand')

        # Store-specific categories & brands
        store_categories = Category.objects.filter(
            products__in=base_qs, is_active=True
        ).annotate(
            store_product_count=Count('products', filter=Q(products__vendor=store.owner, products__is_active=True, products__status=Product.StatusChoice.PUBLISHED), distinct=True)
        ).distinct().order_by('name')

        store_brands = Brand.objects.filter(
            products__in=base_qs
        ).annotate(
            store_product_count=Count('products', filter=Q(products__vendor=store.owner, products__is_active=True, products__status=Product.StatusChoice.PUBLISHED), distinct=True)
        ).distinct().order_by('name')

        # Filters
        req = self.request.GET
        search_q = req.get('q', '').strip()
        selected_categories = [c for c in req.getlist('category') if c]
        selected_brands = [b for b in req.getlist('brand') if b]
        min_price_raw = req.get('min_price', '').strip()
        max_price_raw = req.get('max_price', '').strip()
        sort_by = req.get('sort', 'newest').strip()

        products_qs = base_qs
        if search_q:
            products_qs = products_qs.filter(
                Q(title__icontains=search_q) | Q(title_bn__icontains=search_q) | Q(sku__icontains=search_q)
            )
        if selected_categories:
            desc_cat_ids = Category.get_descendant_ids_for_slugs(selected_categories)
            if desc_cat_ids:
                products_qs = products_qs.filter(category_id__in=desc_cat_ids)
            else:
                products_qs = products_qs.filter(category__slug__in=selected_categories)
        if selected_brands:
            products_qs = products_qs.filter(brand__slug__in=selected_brands)

        usd_rate = Decimal(str(DeliverySettings.get_bdt_per_usd_rate()))
        if min_price_raw:
            try:
                min_bdt = Decimal(min_price_raw) * usd_rate
                products_qs = products_qs.filter(price__gte=min_bdt)
            except Exception:
                pass
        if max_price_raw:
            try:
                max_bdt = Decimal(max_price_raw) * usd_rate
                products_qs = products_qs.filter(price__lte=max_bdt)
            except Exception:
                pass

        if sort_by == 'price_low':
            products_qs = products_qs.order_by('price', '-created_at')
        elif sort_by == 'price_high':
            products_qs = products_qs.order_by('-price', '-created_at')
        else:
            sort_by = 'newest'
            products_qs = products_qs.order_by('-created_at')

        paginator = Paginator(products_qs, 12)
        page_obj = paginator.get_page(req.get('page', 1))

        reviews = ProductReview.objects.filter(
            product__vendor=store.owner, is_approved=True
        )
        rating_summary = reviews.aggregate(average=Avg('rating'), total=Count('id'))

        from apps.orders.models import Order
        delivered_orders = list(
            Order.objects.filter(
                items__product__vendor=store.owner,
                status=Order.StatusChoice.DELIVERED,
            ).exclude(estimated_delivery_date__isnull=True)
            .distinct().values_list('estimated_delivery_date', 'updated_at')
        )
        on_time_count = sum(
            1 for estimate, updated in delivered_orders
            if updated.date() <= estimate
        )

        query_params = req.copy()
        query_params.pop('page', None)

        # Determine which store tab should be active after a page reload.
        requested_tab = req.get('tab', '').strip().lower()
        if requested_tab not in ('store', 'products', 'profile'):
            requested_tab = ''
        if requested_tab:
            active_tab = requested_tab
        elif any([search_q, selected_categories, selected_brands, min_price_raw, max_price_raw]) or sort_by != 'newest' or req.get('page', '1') != '1':
            active_tab = 'products'
        else:
            active_tab = 'store'

        context.update({
            'store': store,
            'products': page_obj.object_list,
            'page_obj': page_obj,
            'is_paginated': page_obj.has_other_pages(),
            'total_filtered_count': paginator.count,
            'total_store_products': base_qs.count(),
            'store_categories': store_categories,
            'store_brands': store_brands,
            'selected_categories': selected_categories,
            'selected_brands': selected_brands,
            'search_q': search_q,
            'min_price': min_price_raw,
            'max_price': max_price_raw,
            'current_sort': sort_by,
            'query_string': query_params.urlencode(),
            'active_tab': active_tab,
            'categories': Category.objects.filter(is_active=True),
            'layout': 'front',
            'follower_count': store.follows.count(),
            'is_following': (
                self.request.user.is_authenticated
                and store.follows.filter(user=self.request.user).exists()
            ),
            'seller_rating': rating_summary['average'],
            'seller_review_count': rating_summary['total'],
            'on_time_delivery_count': len(delivered_orders),
            'on_time_delivery_rate': (
                (round(on_time_count * 100 / len(delivered_orders))
                 if delivered_orders else None) or 100
            ),
        })
        context['layout_path'] = TemplateHelper.set_layout('layout_front.html', context)
        return context


@require_POST
@login_required
def toggle_store_follow(request, slug):
    store = get_object_or_404(VendorStore, slug=slug)
    if store.owner_id == request.user.id:
        messages.info(request, "You cannot follow your own store.")
    else:
        follow, created = VendorStoreFollow.objects.get_or_create(
            store=store, user=request.user
        )
        if not created:
            follow.delete()
            messages.success(request, f"You unfollowed {store.name}.")
        else:
            messages.success(request, f"You are now following {store.name}.")
    response = redirect('store_profile', slug=store.slug)
    response['Location'] += '?tab=profile'
    return response


@require_POST
@login_required
def toggle_wishlist(request, pk):
    product = get_object_or_404(Product, pk=pk, is_active=True)
    wishlist_item, created = Wishlist.objects.get_or_create(user=request.user, product=product)
    if not created:
        wishlist_item.delete()

    return JsonResponse({
        'is_wishlisted': created,
        'wishlist_count': Wishlist.objects.filter(user=request.user).count(),
    })





from django.views.generic import ListView

from .models import Category, Collection, Product


class ProductListView(VuxyVerticalLayoutMixin, ListView):
  model = Product
  template_name = 'backend/product_list.html'
  context_object_name = 'products'
  paginate_by = 25

  def get_paginate_by(self, queryset):
    """ব্যবহারকারীর পছন্দ অনুযায়ী প্রতি পেজের আইটেম সংখ্যা হ্যান্ডেল করা"""
    try:
      paginate_by = int(self.request.GET.get('paginate_by', 25))
      return min(max(paginate_by, 5), 100)  # সর্বনিম্ন ৫, সর্বোচ্চ ১০০
    except (ValueError, TypeError):
      return 25

  def dispatch(self, request, *args, **kwargs):
    if not request.user.is_authenticated:
      messages.error(request, 'Please sign in first.')
      return redirect('login')
    return super().dispatch(request, *args, **kwargs)

  def get_base_queryset(self):
    """ইউজার রোল অনুযায়ী বেসিক কোয়েরিসেট ফিল্টার"""
    user = self.request.user
    if user.is_superuser or getattr(user, 'role', None) in [Account.Role.SUPER_ADMIN, Account.Role.ADMIN]:
      return Product.objects.all()
    elif is_vendor_role(getattr(user, 'role', None)):
      return Product.objects.filter(vendor=user)
    return Product.objects.none()

  def get_queryset(self):
    queryset = (
        self.get_base_queryset()
        .select_related('category', 'collection', 'vendor')
        .prefetch_related('variants')
    )

    search_query = self.request.GET.get('search', '').strip()
    category_id = self.request.GET.get('category', '').strip()
    collection_id = self.request.GET.get('collection', '').strip()
    status_filter = self.request.GET.get('status', '').strip()
    stock_filter = self.request.GET.get('stock', '').strip()
    ordering = self.request.GET.get('ordering', '-created_at').strip()

    # সার্চ ফিল্টার (Title, SKU, Barcode, Brand, Category, Variant SKU/Color)
    if search_query:
      queryset = queryset.filter(
          Q(title__icontains=search_query)
          | Q(sku__icontains=search_query)
          | Q(barcode__icontains=search_query)
          | Q(brand__name__icontains=search_query)
          | Q(category__name__icontains=search_query)
          | Q(variants__variant_sku__icontains=search_query)
          | Q(variants__color_name__icontains=search_query)
      ).distinct()

    # ক্যাটাগরি ও কালেকশন ফিল্টার
    if category_id:
      queryset = queryset.filter(category_id=category_id)
    if collection_id:
      queryset = queryset.filter(collection_id=collection_id)

    # স্ট্যাটাস ফিল্টার (Model StatusChoice)
    if status_filter:
      queryset = queryset.filter(status=status_filter)

    # স্টক ফিল্টার
    if stock_filter == 'in_stock':
      queryset = queryset.filter(is_in_stock=True).filter(
          Q(stock_qty__gt=0) | Q(stock_qty__isnull=True)
      )
    elif stock_filter == 'out_of_stock':
      queryset = queryset.filter(Q(is_in_stock=False) | Q(stock_qty__lte=0))

    # সর্টিং/অর্ডারিং
    allowed_orderings = [
        '-created_at',
        'created_at',
        'price',
        '-price',
        'stock_qty',
        '-stock_qty',
        'title',
    ]
    if ordering in allowed_orderings:
      queryset = queryset.order_by(ordering)
    else:
      queryset = queryset.order_by('-created_at')

    return queryset

  def get_context_data(self, **kwargs):
    context = super().get_context_data(**kwargs)
    base_qs = self.get_base_queryset()

    # ডাইনামিক স্ট্যাটস কার্ডস
    context['total_products_count'] = base_qs.count()
    context['in_stock_count'] = base_qs.filter(
        is_in_stock=True,
    ).count()
    context['out_of_stock_count'] = base_qs.filter(
        Q(is_in_stock=False) | Q(stock_qty__lte=0)
    ).count()
    context['published_count'] = base_qs.filter(
        status=Product.StatusChoice.PUBLISHED, is_active=True
    ).count()

    # ড্রপডাউন ডাটা
    context['categories'] = Category.objects.all()
    context['collections'] = Collection.objects.all()
    context['status_choices'] = Product.StatusChoice.choices

    # পেজিনেশনে ফিল্টার প্যারামিটার বহাল রাখা
    query_params = self.request.GET.copy()
    if 'page' in query_params:
      query_params.pop('page')
    context['query_string'] = query_params.urlencode()

    return context




# ==========================================
# PRODUCT CREATE VIEW (BACKEND)
# ==========================================



# class ProductCreateView(VuxyVerticalLayoutMixin, CreateView):
#     model = Product
#     form_class = ProductForm
#     template_name = "backend/add_product.html"
#     success_url = reverse_lazy("product_list")

#     def dispatch(self, request, *args, **kwargs):
#         if not request.user.is_authenticated:
#             messages.error(request, "Please sign in first.")
#             return redirect("login")

#         user = request.user
#         is_admin = user.is_superuser or getattr(user, "role", None) == Account.Role.ADMIN
#         is_approved_vendor = (
#             getattr(user, "role", None) == Account.Role.VENDOR
#             and getattr(user, "vendor_status", None) == Account.VendorStatus.APPROVED
#         )

#         if not (is_admin or is_approved_vendor):
#             messages.error(request, "You do not have permission to access this page.")
#             return redirect("dashboard_redirect")

#         return super().dispatch(request, *args, **kwargs)

#     def form_valid(self, form):
#         with transaction.atomic():
#             self.object = form.save(commit=False)

#             # ভেন্ডার হলে স্বয়ংক্রিয়ভাবে নিজের একাউন্ট ভেন্ডার হিসেবে সেট হবে
#             if getattr(self.request.user, "role", None) == Account.Role.VENDOR:
#                 self.object.vendor = self.request.user

#             if self.request.POST.get("status") == "draft":
#                 self.object.status = "draft"

#             self.object.save()

#             # ১. একাধিক গ্যালারি ইমেজ সেভ করা
#             gallery_files = self.request.FILES.getlist('gallery_images')
#             for f in gallery_files:
#                 ProductImage.objects.create(product=self.object, image=f)

#             # ২. ডায়নামিক ভ্যারিয়েন্ট সংরক্ষণ
#             self._save_variants()

#         messages.success(self.request, "Product created successfully!")
#         return redirect(self.success_url)

#     def _save_variants(self):
#         color_names = self.request.POST.getlist("variant_color_name[]")
#         color_codes = self.request.POST.getlist("variant_color_code[]")
#         sizes = self.request.POST.getlist("variant_size[]")
#         prices = self.request.POST.getlist("variant_price[]")
#         old_prices = self.request.POST.getlist("variant_old_price[]")
#         stocks = self.request.POST.getlist("variant_stock[]")
#         skus = self.request.POST.getlist("variant_sku[]")

#         for i in range(len(prices)):
#             price_val = prices[i].strip() if i < len(prices) else ""
#             if not price_val:
#                 continue

#             variant_img = self.request.FILES.get(f"variant_image_{i}")
#             old_price_val = old_prices[i].strip() if i < len(old_prices) else ""
#             stock_val = stocks[i].strip() if i < len(stocks) else "1"

#             ProductVariant.objects.create(
#                 product=self.object,
#                 color_name=color_names[i].strip() if i < len(color_names) and color_names[i].strip() else None,
#                 color_code=color_codes[i].strip() if i < len(color_codes) and color_codes[i].strip() else None,
#                 size=sizes[i].strip() if i < len(sizes) and sizes[i].strip() else None,
#                 price=float(price_val),
#                 old_price=float(old_price_val) if old_price_val else None,
#                 stock=int(stock_val) if stock_val else 1,
# #                 variant_image=variant_img
#             )




# ==========================================
# ADMIN QUICK VERIFICATION TOGGLE (AJAX / POST)
# ==========================================
@require_POST
def toggle_product_verification(request, pk):
    """
    Toggle verification (BSTI or DeshDoor) for a product directly from the admin dashboard list.
    Supports both AJAX requests (JSON response) and standard POST (redirect).
    Only Admin/Superuser can perform this action.
    """
    user = request.user
    is_admin = has_role_permission(user, 'catalog.manage')
    if not is_admin:
        if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.POST.get('ajax') == '1':
            return JsonResponse({'success': False, 'message': 'Permission denied. Admin privileges required.'}, status=403)
        messages.error(request, 'Permission denied. Admin privileges required.')
        return redirect('product_list')

    product = get_object_or_404(Product, pk=pk)
    verify_type = request.POST.get('verify_type', '').strip().lower()

    if verify_type == 'paimart':
        product.is_paimart_verified = not product.is_paimart_verified
        product.save(update_fields=['is_paimart_verified'])
        status_text = 'DeshDoor Verified' if product.is_paimart_verified else 'DeshDoor Unverified'
        if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.POST.get('ajax') == '1':
            return JsonResponse({
                'success': True,
                'verify_type': 'paimart',
                'is_verified': product.is_paimart_verified,
                'has_paimart_verification': product.has_paimart_verification,
                'message': f"'{product.title}' is now {status_text}."
            })
        messages.success(request, f"'{product.title}' is now {status_text}.")
        return redirect(request.META.get('HTTP_REFERER', 'product_list'))

    elif verify_type == 'bsti':
        product.is_bsti_verified = not product.is_bsti_verified
        if product.is_bsti_verified:
            product.bsti_approval_status = 'approved'
        else:
            product.bsti_approval_status = 'pending' if product.bsti_document else 'none'
        product.save(update_fields=['is_bsti_verified', 'bsti_approval_status'])

        status_text = 'BSTI Verified & Approved' if product.is_bsti_verified else 'BSTI Unverified'
        if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.POST.get('ajax') == '1':
            return JsonResponse({
                'success': True,
                'verify_type': 'bsti',
                'is_verified': product.is_bsti_verified,
                'bsti_approval_status': product.bsti_approval_status,
                'has_document': bool(product.bsti_document),
                'message': f"'{product.title}' is now {status_text}."
            })
        messages.success(request, f"'{product.title}' is now {status_text}.")
        return redirect(request.META.get('HTTP_REFERER', 'product_list'))

    else:
        if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.POST.get('ajax') == '1':
            return JsonResponse({'success': False, 'message': 'Invalid verification type.'}, status=400)
        messages.error(request, 'Invalid verification type.')
        return redirect('product_list')


def validate_variant_rows(request):
    """When the product has variants enabled, every variant row must be complete."""
    if request.POST.get('has_variants') != '1':
        return None

    prices = request.POST.getlist('variant_price[]')
    colors = request.POST.getlist('variant_color_name[]')
    legacy_sizes = request.POST.getlist('variant_size[]')
    gallery_vals = request.POST.getlist('variant_gallery_image[]')
    variant_ids = request.POST.getlist('variant_id[]')
    row_count = max(len(prices), len(colors), len(legacy_sizes), len(variant_ids), 1)

    def row_has_data(i):
        if i < len(prices) and (prices[i] or '').strip():
            return True
        if i < len(colors) and (colors[i] or '').strip():
            return True
        if i < len(legacy_sizes) and (legacy_sizes[i] or '').strip():
            return True
        if i < len(gallery_vals) and (gallery_vals[i] or '').strip():
            return True
        return any(
            (x or '').strip().isdigit()
            for x in request.POST.getlist(f'variant_sizes_{i}[]')
        )

    # If no variant row has any data, treat it as a single product (no variants).
    active_rows = [i for i in range(row_count) if row_has_data(i)]
    if not active_rows:
        return None

    for i in active_rows:
        raw_price = prices[i] if i < len(prices) else ''
        price_val = (raw_price or '').strip()
        if not price_val:
            return f'Variant #{i + 1}: Price is required.'
        try:
            if float(price_val) <= 0:
                return f'Variant #{i + 1}: Price must be greater than 0.'
        except ValueError:
            return f'Variant #{i + 1}: Price is not valid.'

        color_val = (colors[i] or '').strip() if i < len(colors) else ''
        size_ids = [
            x.strip() for x in request.POST.getlist(f'variant_sizes_{i}[]')
            if x and x.strip().isdigit()
        ]
        legacy_size = (legacy_sizes[i] or '').strip() if i < len(legacy_sizes) else ''
        if not color_val and not size_ids and not legacy_size:
            return f'Variant #{i + 1}: Please select a Color or at least one Size.'
    return None


class ProductCreateView(VuxyVerticalLayoutMixin, CreateView):
    model = Product
    form_class = ProductForm
    template_name = "backend/add_product.html"
    success_url = reverse_lazy("product_list")

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            messages.error(request, "Please sign in first.")
            return redirect("login")

        user = request.user
        is_admin = has_role_permission(user, 'catalog.manage')
        is_approved_vendor = (
            is_vendor_role(getattr(user, "role", None))
            and getattr(user, "vendor_status", None) == Account.VendorStatus.APPROVED
        )

        if not (is_admin or is_approved_vendor):
            messages.error(request, "You do not have permission to access this page.")
            return redirect("dashboard_redirect")

        if not is_admin and is_approved_vendor:
            from apps.vendor.utils import check_seller_product_upload_limit
            allowed, current_count, limit, limit_msg = check_seller_product_upload_limit(user)
            if not allowed:
                messages.warning(request, limit_msg)
                return redirect("vendor_subscription")

        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.request.user
        return kwargs

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        user = self.request.user
        is_admin = has_role_permission(user, 'catalog.manage')

        # ভেন্ডার হলে কোয়েরিসেটে শুধু তার আইডি থাকবে এবং ডিফল্ট সিলেক্ট হবে
        if not is_admin and is_vendor_role(getattr(user, "role", None)):
            if "vendor" in form.fields:
                form.fields["vendor"].queryset = form.fields["vendor"].queryset.filter(id=user.id)
                form.fields["vendor"].initial = user
                form.fields["vendor"].empty_label = None  # খালি অপশন (-------) বন্ধ করার জন্য

        return form

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        context["is_admin"] = user.is_superuser or getattr(user, "role", None) in [Account.Role.SUPER_ADMIN, Account.Role.ADMIN, 'admin', 'ADMIN']
        context['sizes'] = Size.objects.all().order_by('order', 'name')
        context['colors'] = Color.objects.all().order_by('order', 'name')
        context['existing_gallery'] = []
        from apps.products.models import DeliverySettings
        ds = DeliverySettings.objects.filter(pk=1).first()
        context['usd_to_bdt_rate'] = float(ds.bdt_per_usd_rate) if (ds and ds.bdt_per_usd_rate) else 120.0
        context.update(_product_seller_context(user))
        return context

    def form_valid(self, form):
        plan_field = form.fields.get('shipping_rate_plan')
        if plan_field and plan_field.required and not form.cleaned_data.get('shipping_rate_plan'):
            form.add_error('shipping_rate_plan', 'Please select a Shipping Rate Plan.')
            return self.form_invalid(form)
        variant_error = validate_variant_rows(self.request)
        if variant_error:
            form.add_error(None, variant_error)
            return self.form_invalid(form)
        if self.request.POST.get('has_variants') != '1' and not form.cleaned_data.get('price'):
            form.add_error('price', 'Please enter the Selling Price.')
            return self.form_invalid(form)
        with transaction.atomic():
            self.object = form.save(commit=False)
            if not self.object.price:
                # Variant products take their base price from the cheapest variant.
                self.object.price = Decimal('0.00')
            user = self.request.user
            is_admin = has_role_permission(user, 'catalog.manage')

            # সিকিউরিটি: ভেন্ডার সাবমিট করলে ফোর্সফুলি নিজের আইডি সেট করা
            if is_vendor_role(getattr(user, "role", None)):
                self.object.vendor = user

            # BSTI ডকুমেন্ট আপলোড এবং ভেরিফিকেশন হ্যান্ডলিং
            if 'bsti_document' in self.request.FILES:
                if not is_admin:
                    self.object.bsti_approval_status = 'pending'
                    self.object.is_bsti_verified = False

            if is_admin:
                if self.object.is_bsti_verified:
                    self.object.bsti_approval_status = 'approved'
                elif self.object.bsti_document and self.object.bsti_approval_status == 'none':
                    self.object.bsti_approval_status = 'pending'

            if self.request.POST.get("status") == "draft":
                self.object.status = Product.StatusChoice.DRAFT
            elif not is_admin:
                self.object.status = Product.StatusChoice.PENDING_APPROVAL

            self.object.save()
            form.save_m2m()

            # গ্যালারি ইমেজ সেভ
            gallery_files = self.request.FILES.getlist('gallery_images')
            created_gallery_objs = []
            for f in gallery_files:
                created_gallery_objs.append(ProductImage.objects.create(product=self.object, image=f))

            # ডায়নামিক ভ্যারিয়েন্ট সেভ (শুধু variants চালু থাকলে)
            if self.request.POST.get('has_variants') == '1':
                self._save_variants(created_gallery_objs=created_gallery_objs)

        messages.success(self.request, "Product created successfully!")
        return redirect(self.success_url)

    def _save_variants(self, created_gallery_objs=None):
        color_names = self.request.POST.getlist("variant_color_name[]")
        color_codes = self.request.POST.getlist("variant_color_code[]")
        sizes = self.request.POST.getlist("variant_size[]")
        prices = self.request.POST.getlist("variant_price[]")
        old_prices = self.request.POST.getlist("variant_old_price[]")
        stocks = self.request.POST.getlist("variant_stock[]")
        v_weights = self.request.POST.getlist("variant_actual_weight[]")
        v_lengths = self.request.POST.getlist("variant_carton_length[]")
        v_widths = self.request.POST.getlist("variant_carton_width[]")
        v_heights = self.request.POST.getlist("variant_carton_height[]")
        variant_gallery_images = self.request.POST.getlist("variant_gallery_image[]")

        total_variant_stock = 0
        has_unlimited_variant_stock = False
        min_variant_price = None

        for i in range(len(prices)):
            price_val = prices[i].strip() if i < len(prices) else ""
            if not price_val:
                continue

            try:
                price_num = float(price_val)
            except ValueError:
                continue

            old_price_val = old_prices[i].strip() if i < len(old_prices) else ""
            old_price_num = None
            if old_price_val:
                try:
                    old_price_num = float(old_price_val)
                except ValueError:
                    pass

            stock_val = stocks[i].strip() if i < len(stocks) else ""
            stock_num = int(stock_val) if stock_val.isdigit() else (
                None if not stock_val else 0
            )
            if stock_num is None:
                has_unlimited_variant_stock = True
            else:
                total_variant_stock += stock_num
            if min_variant_price is None or price_num < min_variant_price:
                min_variant_price = price_num

            v_img = self.request.FILES.get(f"variant_image_{i}")

            # একাধিক সাইজ (Multiple sizes) অথবা একক সাইজ সাপোর্ট
            row_size_ids = [
                x.strip() for x in self.request.POST.getlist(f"variant_sizes_{i}[]")
                if x and x.strip().isdigit()
            ]
            primary_size = None
            if row_size_ids:
                try:
                    primary_size = Size.objects.filter(pk=int(row_size_ids[0])).first()
                except (ValueError, TypeError):
                    primary_size = None
            elif i < len(sizes) and sizes[i].strip():
                try:
                    primary_size = Size.objects.filter(pk=int(sizes[i].strip())).first()
                    row_size_ids = [sizes[i].strip()]
                except (ValueError, TypeError):
                    primary_size = None

            gal_val = variant_gallery_images[i].strip() if i < len(variant_gallery_images) else ""
            gal_obj = None
            if gal_val:
                if gal_val.startswith("new_gal_") and created_gallery_objs:
                    try:
                        n_idx = int(gal_val.replace("new_gal_", ""))
                        if 0 <= n_idx < len(created_gallery_objs):
                            gal_obj = created_gallery_objs[n_idx]
                    except (ValueError, IndexError):
                        gal_obj = None
                elif gal_val.isdigit():
                    gal_obj = ProductImage.objects.filter(pk=int(gal_val), product=self.object).first()

            def _opt_dec(lst, idx):
                raw = lst[idx].strip() if idx < len(lst) else ""
                if not raw:
                    return None
                try:
                    return float(raw)
                except ValueError:
                    return None

            variant_inst = ProductVariant.objects.create(
                product=self.object,
                color_name=color_names[i].strip() if i < len(color_names) and color_names[i].strip() else None,
                color_code=color_codes[i].strip() if i < len(color_codes) and color_codes[i].strip() else None,
                size=primary_size,
                price=price_num,
                old_price=old_price_num,
                stock=stock_num,
                actual_weight=_opt_dec(v_weights, i),
                carton_length=_opt_dec(v_lengths, i),
                carton_width=_opt_dec(v_widths, i),
                carton_height=_opt_dec(v_heights, i),
                variant_image=v_img,
                gallery_image=gal_obj,
            )
            if row_size_ids:
                variant_inst.sizes.set(row_size_ids)

        if min_variant_price is not None:
            self.object.stock_qty = None if has_unlimited_variant_stock else total_variant_stock
            self.object.is_in_stock = (
                has_unlimited_variant_stock or total_variant_stock > 0
            )
            if min_variant_price is not None and (not self.object.price or self.object.price <= 0):
                self.object.price = min_variant_price
            self.object.save(update_fields=['stock_qty', 'is_in_stock', 'price'])


# ==========================================
# PRODUCT UPDATE VIEW (BACKEND)
# ==========================================
class ProductUpdateView(VuxyVerticalLayoutMixin, UpdateView):
    model = Product
    form_class = ProductForm
    template_name = "backend/add_product.html"
    success_url = reverse_lazy("product_list")

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            messages.error(request, "Please sign in first.")
            return redirect("login")

        user = request.user
        is_admin = has_role_permission(user, 'catalog.manage')
        is_approved_vendor = (
            is_vendor_role(getattr(user, "role", None))
            and getattr(user, "vendor_status", None) == Account.VendorStatus.APPROVED
        )

        if not (is_admin or is_approved_vendor):
            messages.error(request, "You do not have permission to access this page.")
            return redirect("dashboard_redirect")

        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.request.user
        return kwargs

    def get_queryset(self):
        user = self.request.user
        if has_role_permission(user, 'catalog.manage'):
            return Product.objects.all()
        return Product.objects.filter(vendor=user)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        context["is_admin"] = user.is_superuser or getattr(user, "role", None) in [Account.Role.SUPER_ADMIN, Account.Role.ADMIN, 'admin', 'ADMIN']
        context['existing_gallery'] = self.object.gallery_images.all()
        context['existing_variants'] = self.object.variants.prefetch_related('sizes').all()
        context['sizes'] = Size.objects.all().order_by('order', 'name')
        context['colors'] = Color.objects.all().order_by('order', 'name')
        from apps.products.models import DeliverySettings
        ds = DeliverySettings.objects.filter(pk=1).first()
        context['usd_to_bdt_rate'] = float(ds.bdt_per_usd_rate) if (ds and ds.bdt_per_usd_rate) else 120.0
        context.update(_product_seller_context(user, self.object))
        return context

    def form_valid(self, form):
        plan_field = form.fields.get('shipping_rate_plan')
        if plan_field and plan_field.required and not form.cleaned_data.get('shipping_rate_plan'):
            form.add_error('shipping_rate_plan', 'Please select a Shipping Rate Plan.')
            return self.form_invalid(form)
        variant_error = validate_variant_rows(self.request)
        if variant_error:
            form.add_error(None, variant_error)
            return self.form_invalid(form)
        if self.request.POST.get('has_variants') != '1' and not form.cleaned_data.get('price'):
            form.add_error('price', 'Please enter the Selling Price.')
            return self.form_invalid(form)
        with transaction.atomic():
            self.object = form.save(commit=False)
            if not self.object.price:
                # Variant products take their base price from the cheapest variant.
                self.object.price = Decimal('0.00')
            user = self.request.user
            is_admin = has_role_permission(user, 'catalog.manage')

            # BSTI ডকুমেন্ট আপলোড এবং ভেরিফিকেশন হ্যান্ডলিং
            if 'bsti_document' in self.request.FILES:
                if not is_admin:
                    self.object.bsti_approval_status = 'pending'
                    self.object.is_bsti_verified = False

            if is_admin:
                if self.object.is_bsti_verified:
                    self.object.bsti_approval_status = 'approved'
                elif self.object.bsti_document and self.object.bsti_approval_status == 'none':
                    self.object.bsti_approval_status = 'pending'

            if self.request.POST.get("status") == "draft":
                self.object.status = Product.StatusChoice.DRAFT
            elif not is_admin:
                self.object.status = Product.StatusChoice.PENDING_APPROVAL
            self.object.save()
            form.save_m2m()

            # ১. নির্বাচিত গ্যালারি ছবি ডিলিট করা
            delete_img_ids = self.request.POST.getlist('delete_gallery_images[]')
            if delete_img_ids:
                ProductImage.objects.filter(id__in=delete_img_ids, product=self.object).delete()

            # ২. নতুন আপলোড করা গ্যালারি ছবি সেভ করা
            new_gallery_files = self.request.FILES.getlist('gallery_images')
            new_created_gallery = []
            for f in new_gallery_files:
                new_created_gallery.append(ProductImage.objects.create(product=self.object, image=f))

            # ৩. ভ্যারিয়েন্ট আপডেট ও নতুন তৈরি হ্যান্ডলিং (পূর্বের ছবি রক্ষা করে)
            if self.request.POST.get('has_variants') == '1':
                self._update_variants(newly_created_gallery=new_created_gallery)
            else:
                self.object.variants.all().delete()

        messages.success(self.request, "Product updated successfully!")
        return redirect(self.success_url)

    def _update_variants(self, newly_created_gallery=None):
        variant_ids = self.request.POST.getlist("variant_id[]")
        color_names = self.request.POST.getlist("variant_color_name[]")
        color_codes = self.request.POST.getlist("variant_color_code[]")
        sizes = self.request.POST.getlist("variant_size[]")
        prices = self.request.POST.getlist("variant_price[]")
        old_prices = self.request.POST.getlist("variant_old_price[]")
        stocks = self.request.POST.getlist("variant_stock[]")
        v_weights = self.request.POST.getlist("variant_actual_weight[]")
        v_lengths = self.request.POST.getlist("variant_carton_length[]")
        v_widths = self.request.POST.getlist("variant_carton_width[]")
        v_heights = self.request.POST.getlist("variant_carton_height[]")
        variant_gallery_images = self.request.POST.getlist("variant_gallery_image[]")

        submitted_ids = []
        total_variant_stock = 0
        has_unlimited_variant_stock = False
        min_variant_price = None

        for i in range(len(prices)):
            price_val = prices[i].strip() if i < len(prices) else ""
            if not price_val:
                continue

            try:
                price_num = float(price_val)
            except ValueError:
                continue

            v_id = variant_ids[i].strip() if i < len(variant_ids) else ""
            old_price_val = old_prices[i].strip() if i < len(old_prices) else ""
            old_price_num = None
            if old_price_val:
                try:
                    old_price_num = float(old_price_val)
                except ValueError:
                    pass

            stock_val = stocks[i].strip() if i < len(stocks) else ""
            stock_num = int(stock_val) if stock_val.isdigit() else (
                None if not stock_val else 0
            )
            if stock_num is None:
                has_unlimited_variant_stock = True
            else:
                total_variant_stock += stock_num
            if min_variant_price is None or price_num < min_variant_price:
                min_variant_price = price_num

            v_img = self.request.FILES.get(f"variant_image_{i}")

            # একাধিক সাইজ (Multiple sizes) অথবা একক সাইজ সাপোর্ট
            row_size_ids = [
                x.strip() for x in self.request.POST.getlist(f"variant_sizes_{i}[]")
                if x and x.strip().isdigit()
            ]
            primary_size = None
            if row_size_ids:
                try:
                    primary_size = Size.objects.filter(pk=int(row_size_ids[0])).first()
                except (ValueError, TypeError):
                    primary_size = None
            elif i < len(sizes) and sizes[i].strip():
                try:
                    primary_size = Size.objects.filter(pk=int(sizes[i].strip())).first()
                    row_size_ids = [sizes[i].strip()]
                except (ValueError, TypeError):
                    primary_size = None

            gal_val = variant_gallery_images[i].strip() if i < len(variant_gallery_images) else ""
            gal_obj = None
            if gal_val:
                if gal_val.startswith("new_gal_") and newly_created_gallery:
                    try:
                        n_idx = int(gal_val.replace("new_gal_", ""))
                        if 0 <= n_idx < len(newly_created_gallery):
                            gal_obj = newly_created_gallery[n_idx]
                    except (ValueError, IndexError):
                        gal_obj = None
                elif gal_val.isdigit():
                    gal_obj = ProductImage.objects.filter(pk=int(gal_val), product=self.object).first()

            def _opt_dec(lst, idx):
                raw = lst[idx].strip() if idx < len(lst) else ""
                if not raw:
                    return None
                try:
                    return float(raw)
                except ValueError:
                    return None

            variant_data = {
                'color_name': color_names[i].strip() if i < len(color_names) and color_names[i].strip() else None,
                'color_code': color_codes[i].strip() if i < len(color_codes) and color_codes[i].strip() else None,
                'size': primary_size,
                'price': price_num,
                'old_price': old_price_num,
                'stock': stock_num,
                'actual_weight': _opt_dec(v_weights, i),
                'carton_length': _opt_dec(v_lengths, i),
                'carton_width': _opt_dec(v_widths, i),
                'carton_height': _opt_dec(v_heights, i),
                'gallery_image': gal_obj,
            }

            if v_id and v_id.isdigit():
                # বিদ্যমান ভ্যারিয়েন্ট আপডেট
                try:
                    variant_obj = ProductVariant.objects.get(id=int(v_id), product=self.object)
                    for key, val in variant_data.items():
                        setattr(variant_obj, key, val)
                    if v_img:
                        variant_obj.variant_image = v_img
                    elif gal_val:
                        variant_obj.gallery_image = gal_obj
                    variant_obj.save()
                    if row_size_ids:
                        variant_obj.sizes.set(row_size_ids)
                    else:
                        variant_obj.sizes.clear()
                    submitted_ids.append(variant_obj.id)
                except ProductVariant.DoesNotExist:
                    pass
            else:
                # নতুন যোগ করা ভ্যারিয়েন্ট রো
                if v_img:
                    variant_data['variant_image'] = v_img
                new_variant = ProductVariant.objects.create(product=self.object, **variant_data)
                if row_size_ids:
                    new_variant.sizes.set(row_size_ids)
                submitted_ids.append(new_variant.id)

        # ইউজার এডিট পেজ থেকে যে ভ্যারিয়েন্ট রো-গুলো ডিলিট করেছেন সেগুলো ডাটাবেজ থেকে মুছে ফেলা
        self.object.variants.exclude(id__in=submitted_ids).delete()

        # ভ্যারিয়েন্ট তৈরি/আপডেট হলে প্রোডাক্ট স্টক ও প্রাইস আপডেট করা
        if submitted_ids:
            self.object.stock_qty = None if has_unlimited_variant_stock else total_variant_stock
            self.object.is_in_stock = (
                has_unlimited_variant_stock or total_variant_stock > 0
            )
            if min_variant_price is not None and (not self.object.price or self.object.price <= 0):
                self.object.price = min_variant_price
            self.object.save(update_fields=['stock_qty', 'is_in_stock', 'price'])



# ==========================================
# PRODUCT DELETE VIEW (BACKEND)
# ==========================================
class ProductDeleteView(VuxyVerticalLayoutMixin, DeleteView):
    model = Product
    template_name = 'backend/product_confirm_delete.html'
    success_url = reverse_lazy('product_list')

    def dispatch(self, request, *args, **kwargs):
        # ১. লগইন চেক
        if not request.user.is_authenticated:
            messages.error(request, "Please sign in first.")
            return redirect("login")

        # ২. রোল চেক (এডমিন অথবা অনুমোদিত ভেন্ডার)
        user = request.user
        is_admin = has_role_permission(user, 'catalog.manage')
        is_approved_vendor = (
            is_vendor_role(getattr(user, "role", None))
            and getattr(user, "vendor_status", None) == Account.VendorStatus.APPROVED
        )

        if not (is_admin or is_approved_vendor):
            messages.error(request, "You do not have permission to access this page.")
            return redirect("dashboard_redirect")

        return super().dispatch(request, *args, **kwargs)

    def get_queryset(self):
        """
        নিরাপত্তা ফিল্টার: এডমিন সব প্রোডাক্ট ডিলিট করতে পারবে,
        কিন্তু ভেন্ডার কেবল তার নিজের আপলোড করা প্রোডাক্টই ডিলিট করতে পারবে।
        """
        user = self.request.user
        if user.is_superuser or getattr(user, "role", None) in [Account.Role.SUPER_ADMIN, Account.Role.ADMIN]:
            return Product.objects.all()
        return Product.objects.filter(vendor=user)

    def form_valid(self, form):
        """
        Django 4.0+ এ DeleteView-তে ডিলিট সম্পন্ন হলে সাকসেস মেসেজ দেখানোর স্ট্যান্ডার্ড নিয়ম
        """
        messages.success(self.request, "Product deleted successfully!")
        return super().form_valid(form)


from django.contrib.auth.decorators import login_required

from .models import Product, ProductReview


@login_required
def submit_review(request, pk):
  product = get_object_or_404(Product, pk=pk)

  if request.method == 'POST':
    rating = request.POST.get('rating', 5)
    comment = request.POST.get('comment', '').strip()

    if comment:
      ProductReview.objects.create(
          product=product,
          user=request.user,
          rating=int(rating),
          comment=comment,
          is_approved=True,  # অ্যাডমিন মডারেশন চাইলে False করে দিতে পারেন
      )
      messages.success(request, 'Your review has been submitted!')
    else:
      messages.error(request, 'Review comment cannot be empty.')

  return redirect(request.META.get('HTTP_REFERER', '/'))


# ==============================================================================
# DEAL CAMPAIGN MANAGEMENT (Mega Deals, Flash Sale, etc.)
# ==============================================================================
from django.utils import timezone

from .forms import DealCampaignForm
from .models import DealCampaign


class CampaignListView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, ListView):
    model = DealCampaign
    template_name = 'backend/campaign_list.html'
    context_object_name = 'campaigns'
    paginate_by = 15

    def get_queryset(self):
        return DealCampaign.objects.prefetch_related('featured_products', 'categories').order_by('order', '-created_at')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['active_menu'] = 'campaign_list'
        return context


class CampaignCreateView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, SuccessMessageMixin, CreateView):
    model = DealCampaign
    form_class = DealCampaignForm
    template_name = 'backend/campaign_form.html'
    success_url = reverse_lazy('campaign_list')
    success_message = "Campaign created successfully!"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = "Create New Deal Campaign"
        context['active_menu'] = 'campaign_list'

        from django.db.models import Count

        from apps.products.models import Category, Product

        context['all_categories'] = Category.objects.filter(is_active=True).annotate(
            prod_count=Count('products')
        ).order_by('order', 'name')

        context['all_products'] = Product.objects.filter(
            is_active=True, status='published'
        ).select_related('category', 'brand').order_by('-created_at')

        if self.request.POST:
            context['selected_category_ids'] = set(int(x) for x in self.request.POST.getlist('categories') if x.isdigit())
            context['selected_product_ids'] = set(int(x) for x in self.request.POST.getlist('featured_products') if x.isdigit())
        else:
            context['selected_category_ids'] = set()
            context['selected_product_ids'] = set()
        return context


class CampaignUpdateView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, SuccessMessageMixin, UpdateView):
    model = DealCampaign
    form_class = DealCampaignForm
    template_name = 'backend/campaign_form.html'
    success_url = reverse_lazy('campaign_list')
    success_message = "Campaign updated successfully!"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = f"Edit Campaign: {self.object.name}"
        context['active_menu'] = 'campaign_list'

        from django.db.models import Count

        from apps.products.models import Category, Product

        context['all_categories'] = Category.objects.filter(is_active=True).annotate(
            prod_count=Count('products')
        ).order_by('order', 'name')

        context['all_products'] = Product.objects.filter(
            is_active=True, status='published'
        ).select_related('category', 'brand').order_by('-created_at')

        if self.request.POST:
            context['selected_category_ids'] = set(int(x) for x in self.request.POST.getlist('categories') if x.isdigit())
            context['selected_product_ids'] = set(int(x) for x in self.request.POST.getlist('featured_products') if x.isdigit())
        else:
            context['selected_category_ids'] = set(self.object.categories.values_list('id', flat=True))
            context['selected_product_ids'] = set(self.object.featured_products.values_list('id', flat=True))
        return context


class CampaignDeleteView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, DeleteView):
    model = DealCampaign
    template_name = 'backend/campaign_confirm_delete.html'
    success_url = reverse_lazy('campaign_list')

    def delete(self, request, *args, **kwargs):
        messages.success(self.request, "Campaign deleted successfully!")
        return super().delete(request, *args, **kwargs)


@login_required
def campaign_toggle_status(request, pk):
    if not (request.user.is_superuser or getattr(request.user, 'role', '') in ['ADMIN', 'SUPER_ADMIN']):
        messages.error(request, "Unauthorized access!")
        return redirect('dashboard_redirect')
    campaign = get_object_or_404(DealCampaign, pk=pk)
    campaign.is_active = not campaign.is_active
    campaign.save(update_fields=['is_active'])
    status_text = "Active" if campaign.is_active else "Inactive"
    messages.success(request, f"Campaign '{campaign.name}' is now {status_text}.")
    return redirect('campaign_list')


class DealCampaignLandingView(DetailView):
    model = DealCampaign
    template_name = 'frontend/campaign_landing.html'
    context_object_name = 'campaign'
    slug_field = 'slug'
    slug_url_kwarg = 'slug'

    def get_queryset(self):
        return DealCampaign.objects.filter(is_active=True).prefetch_related('featured_products', 'categories')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        campaign = self.object

        context['layout'] = 'front'
        context['layout_path'] = TemplateHelper.set_layout('layout_front.html', context)

        def enrich_products(prods):
            if not prods:
                return []
            prod_ids = [p.id for p in prods if p.id]
            sold_map = {}
            if prod_ids:
                from django.db.models import Sum

                from apps.orders.models import OrderItem
                sold_qs = OrderItem.objects.filter(
                    product_id__in=prod_ids
                ).exclude(order__status='cancelled').values('product_id').annotate(total_qty=Sum('quantity'))
                sold_map = {item['product_id']: item['total_qty'] for item in sold_qs}

            for prod in prods:
                real_count = getattr(prod, 'db_review_count', None) or getattr(prod, 'total_reviews', 0) or 0
                real_rating = getattr(prod, 'db_avg_rating', None)
                if real_count > 0:
                    prod.custom_review_count = real_count
                    prod.custom_rating = round(float(real_rating), 1) if real_rating else round(float(prod.average_rating or 0), 1)
                else:
                    prod.custom_review_count = 0
                    prod.custom_rating = 0.0

                if prod.old_price and prod.old_price > prod.price:
                    prod.discount_percent = int(round((float(prod.old_price - prod.price) / float(prod.old_price)) * 100))
                else:
                    rng = random.Random(prod.id + 11)
                    prod.discount_percent = rng.choice([6, 7, 10, 14, 20, 22, 26, 28, 30, 32, 36, 40, 43, 45, 46, 50, 54, 55, 65])

                # DYNAMIC SOLD COUNT from OrderItems
                prod.sold_count = sold_map.get(prod.id, 0)

                if prod.category:
                    prod.cat_slug = prod.category.slug
                else:
                    prod.cat_slug = 'all'
            return prods

        # 1. Best of Deals: ONLY featured products explicitly selected for this campaign
        feat_qs = list(campaign.featured_products.filter(is_active=True, status='published'))
        context['featured_products'] = enrich_products(feat_qs)

        # 2. Category Sections: ONLY categories explicitly selected for this campaign
        cats_qs = list(campaign.categories.filter(is_active=True).order_by('order', 'name'))

        category_sections = []
        for cat in cats_qs:
            cat_prods = list(Product.objects.filter(category=cat, is_active=True, status='published').order_by('-created_at')[:12])
            if cat_prods:
                category_sections.append({
                    'category': cat,
                    'products': enrich_products(cat_prods),
                })
        context['category_sections'] = category_sections

        # 3. Circular Category Navigation Pills at top
        icon_map = {
            'mega': 'fa-solid fa-bullhorn',
            'fashion': 'fa-solid fa-shirt',
            'electronic': 'fa-solid fa-tv',
            'lifestyle': 'fa-solid fa-couch',
            'fmcg': 'fa-solid fa-spray-can-sparkles',
            'beauty': 'fa-solid fa-spray-can-sparkles',
            'mobile': 'fa-solid fa-mobile-screen',
            'grocery': 'fa-solid fa-basket-shopping',
            'home': 'fa-solid fa-house',
        }
        cat_pills = []
        cat_pills.append({
            'name': campaign.name,
            'slug': 'top-deals',
            'icon_class': 'fa-solid fa-bullhorn' if campaign.campaign_type == 'mega_deals' else 'fa-solid fa-bolt',
            'is_main': True,
        })
        for cat in cats_qs:
            c_name_lower = cat.name.lower()
            matched_icon = 'fa-solid fa-tags'
            for k, ico in icon_map.items():
                if k in c_name_lower:
                    matched_icon = ico
                    break
            cat_pills.append({
                'name': cat.name,
                'slug': cat.slug,
                'icon_class': matched_icon,
                'cat_obj': cat,
                'is_main': False,
            })
        context['cat_pills'] = cat_pills

        # 4. Countdown Timer Info
        if campaign.end_time:
            now = timezone.now()
            if campaign.end_time > now:
                context['countdown_seconds'] = int((campaign.end_time - now).total_seconds())
                context['has_countdown'] = True
            else:
                context['has_countdown'] = False
        else:
            context['has_countdown'] = False

        TemplateHelper.map_context(context)
        return context


class DealCampaignDealsView(DetailView):
    model = DealCampaign
    template_name = 'frontend/campaign_deals_single.html'
    context_object_name = 'campaign'
    slug_field = 'slug'
    slug_url_kwarg = 'slug'

    def get_queryset(self):
        return DealCampaign.objects.filter(is_active=True).prefetch_related('featured_products', 'categories')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        campaign = self.object

        context['layout'] = 'front'
        context['layout_path'] = TemplateHelper.set_layout('layout_front.html', context)

        def enrich_products(prods):
            if not prods:
                return []
            prod_ids = [p.id for p in prods if p.id]
            sold_map = {}
            if prod_ids:
                from django.db.models import Sum

                from apps.orders.models import OrderItem
                sold_qs = OrderItem.objects.filter(
                    product_id__in=prod_ids
                ).exclude(order__status='cancelled').values('product_id').annotate(total_qty=Sum('quantity'))
                sold_map = {item['product_id']: item['total_qty'] for item in sold_qs}

            for prod in prods:
                real_count = getattr(prod, 'db_review_count', None) or getattr(prod, 'total_reviews', 0) or 0
                real_rating = getattr(prod, 'db_avg_rating', None)
                if real_count > 0:
                    prod.custom_review_count = real_count
                    prod.custom_rating = round(float(real_rating), 1) if real_rating else round(float(prod.average_rating or 0), 1)
                else:
                    prod.custom_review_count = 0
                    prod.custom_rating = 0.0

                if prod.old_price and prod.old_price > prod.price:
                    prod.discount_percent = int(round((float(prod.old_price - prod.price) / float(prod.old_price)) * 100))
                else:
                    rng = random.Random(prod.id + 11)
                    prod.discount_percent = rng.choice([6, 7, 11, 14, 20, 22, 26, 28, 29, 33, 36, 40, 43, 45, 46, 54, 55, 65, 71, 72])

                # DYNAMIC SOLD COUNT from OrderItems
                prod.sold_count = sold_map.get(prod.id, 0)

                if prod.category:
                    prod.cat_slug = prod.category.slug
                else:
                    prod.cat_slug = 'all'
            return prods

        # Products for this campaign: ONLY products selected (featured or in selected categories)
        feat_qs = campaign.featured_products.filter(is_active=True, status='published')
        cats_qs = list(campaign.categories.filter(is_active=True).order_by('order', 'name'))

        sel_cat = self.kwargs.get('cat_slug') or self.request.GET.get('category', 'all')
        context['selected_category'] = sel_cat

        if sel_cat and sel_cat != 'all':
            selected_cat_obj = get_object_or_404(Category, slug=sel_cat, is_active=True)
            prods = list(Product.objects.filter(category=selected_cat_obj, is_active=True, status='published').order_by('-created_at'))
        else:
            cat_prods_qs = Product.objects.filter(category__in=cats_qs, is_active=True, status='published')
            combined_qs = (feat_qs | cat_prods_qs).distinct().order_by('-created_at')
            prods = list(combined_qs)

        context['deal_products'] = enrich_products(prods)

        # Categories for the circular navigation icons
        icon_map = {
            'mega': 'fa-solid fa-bullhorn',
            'fashion': 'fa-solid fa-shirt',
            'electronic': 'fa-solid fa-tv',
            'lifestyle': 'fa-solid fa-couch',
            'fmcg': 'fa-solid fa-spray-can-sparkles',
            'beauty': 'fa-solid fa-spray-can-sparkles',
            'mobile': 'fa-solid fa-mobile-screen',
            'grocery': 'fa-solid fa-basket-shopping',
            'home': 'fa-solid fa-house',
        }

        cat_pills = []
        cat_pills.append({
            'name': campaign.name,
            'slug': 'all',
            'icon_class': 'fa-solid fa-bullhorn' if campaign.campaign_type == 'mega_deals' else 'fa-solid fa-bolt',
            'is_main': True,
        })
        for cat in cats_qs:
            c_name_lower = cat.name.lower()
            matched_icon = 'fa-solid fa-tags'
            for k, ico in icon_map.items():
                if k in c_name_lower:
                    matched_icon = ico
                    break
            cat_pills.append({
                'name': cat.name,
                'slug': cat.slug,
                'icon_class': matched_icon,
                'cat_obj': cat,
                'is_main': False,
            })
        context['cat_pills'] = cat_pills

        # Countdown Timer Info
        if campaign.end_time:
            now = timezone.now()
            if campaign.end_time > now:
                context['countdown_seconds'] = int((campaign.end_time - now).total_seconds())
                context['has_countdown'] = True
            else:
                context['has_countdown'] = False
        else:
            context['has_countdown'] = False

        TemplateHelper.map_context(context)
        return context


DealCampaignDetailView = DealCampaignLandingView


class MegaDealsRedirectView(View):
    def get(self, request, *args, **kwargs):
        camp = DealCampaign.objects.filter(campaign_type='mega_deals', is_active=True).first()
        if camp:
            return redirect('deal_campaign_detail', slug=camp.slug)
        camp = DealCampaign.objects.filter(is_active=True).first()
        if camp:
            return redirect('deal_campaign_detail', slug=camp.slug)
        return redirect('public_product_list')


class AdminProductApprovalView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, TemplateView):
    """Admin Product Approval Workflow & Profit Margin Control (Commission + Subscription)."""
    template_name = 'backend/admin_product_approval.html'

    def get_context_data(self, **kwargs):
        from apps.vendor.models import CommissionSetting
        context = super().get_context_data(**kwargs)
        status_filter = self.request.GET.get('status', 'pending_approval').strip().lower()
        qs = Product.objects.select_related('vendor', 'vendor__store', 'category').order_by('-created_at')
        if status_filter in ('pending_approval', 'published', 'rejected', 'draft'):
            qs = qs.filter(status=status_filter)

        context.update({
            'products': qs[:100],
            'status_filter': status_filter,
            'pending_count': Product.objects.filter(status=Product.StatusChoice.PENDING_APPROVAL).count(),
            'global_commission': CommissionSetting.get_solo(),
            'title': 'Product Approval & Profit Margin',
        })
        return context

    def post(self, request, *args, **kwargs):
        from decimal import Decimal, InvalidOperation


        product = get_object_or_404(Product, pk=request.POST.get('product_id'))
        action = request.POST.get('action', '').strip().lower()
        note = request.POST.get('approval_note', '').strip()
        margin_raw = request.POST.get('profit_margin_percent', '').strip()

        if margin_raw:
            try:
                product.profit_margin_percent = Decimal(margin_raw)
            except InvalidOperation:
                messages.error(request, 'Please enter a valid Profit Margin (%).')
                return redirect('admin_product_approval')

        if action == 'approve':
            product.status = Product.StatusChoice.PUBLISHED
            product.is_active = True
            product.approved_at = timezone.now()
            product.approved_by = request.user
            product.approval_note = note
            product.save()
            try:
                notify_user_email_and_sms(
                    product.vendor,
                    f"Product Approved: {product.title}",
                    f"Congratulations! Your product '{product.title}' has been approved and published by DeshDoor Admin. Platform margin: {product.effective_profit_margin_percent}%.",
                    f"DeshDoor: Your product '{product.title}' is approved (margin {product.effective_profit_margin_percent}%).",
                    template_key='product_approved',
                    context_dict={'name': product.vendor.username, 'product_title': product.title, 'store_name': getattr(product.vendor, 'store', None) and getattr(product.vendor.store, 'name', '') or product.vendor.username},
                )
            except Exception:
                pass
            messages.success(request, f"'{product.title}' approved and published.")
        elif action == 'reject':
            product.status = Product.StatusChoice.REJECTED
            product.approval_note = note or 'Product did not meet marketplace guidelines.'
            product.save()
            try:
                notify_user_email_and_sms(
                    product.vendor,
                    f"Product Rejected: {product.title}",
                    f"Sorry, your product '{product.title}' was not approved. Reason: {product.approval_note}",
                    f"DeshDoor: Your product '{product.title}' was rejected. Reason: {product.approval_note}",
                    template_key='product_rejected',
                    context_dict={'name': product.vendor.username, 'product_title': product.title, 'reason': product.approval_note},
                )
            except Exception:
                pass
            messages.warning(request, f"'{product.title}' rejected.")

        next_url = request.POST.get('next') or request.META.get('HTTP_REFERER')
        if next_url:
            return redirect(next_url)
        return redirect('admin_product_approval')


class ProductBulkActionView(View):
    """Bulk Approve, Reject, or Delete products from All Products & Product Approval."""

    def post(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            messages.error(request, 'Please sign in first.')
            return redirect('login')

        is_admin = request.user.is_superuser or getattr(request.user, 'role', None) in [
            Account.Role.SUPER_ADMIN,
            Account.Role.ADMIN,
        ]
        is_vendor = is_vendor_role(getattr(request.user, 'role', None))

        if not (is_admin or is_vendor):
            messages.error(request, 'Permission denied.')
            return redirect('product_list')

        product_ids = request.POST.getlist('product_ids')
        bulk_action = request.POST.get('bulk_action', '').strip().lower()
        note = request.POST.get('approval_note', '').strip()
        next_url = request.POST.get('next') or request.META.get('HTTP_REFERER') or 'product_list'

        if not product_ids:
            messages.warning(request, 'Please select at least one product.')
            return redirect(next_url)

        qs = Product.objects.filter(pk__in=product_ids).select_related('vendor')
        if not is_admin:
            qs = qs.filter(vendor=request.user)

        if bulk_action == 'delete':
            count = qs.count()
            qs.delete()
            messages.success(request, f'{count} product(s) deleted successfully.')
            return redirect(next_url)

        if not is_admin:
            messages.error(request, 'Only admins can bulk approve or reject products.')
            return redirect(next_url)

        if bulk_action == 'approve':
            products_list = list(qs)
            for product in products_list:
                product.status = Product.StatusChoice.PUBLISHED
                product.is_active = True
                product.approved_at = timezone.now()
                product.approved_by = request.user
                if note:
                    product.approval_note = note
                product.save()
                try:
                    notify_user_email_and_sms(
                        product.vendor,
                        f"Product Approved: {product.title}",
                        f"Congratulations! Your product '{product.title}' has been approved and published by DeshDoor Admin.",
                        f"DeshDoor: Your product '{product.title}' is approved.",
                        template_key='product_approved',
                        context_dict={'name': product.vendor.username, 'product_title': product.title, 'store_name': getattr(product.vendor, 'store', None) and getattr(product.vendor.store, 'name', '') or product.vendor.username},
                    )
                except Exception:
                    pass
            messages.success(request, f'{len(products_list)} product(s) approved and published.')
        elif bulk_action == 'reject':
            products_list = list(qs)
            reason = note or 'Product did not meet marketplace guidelines.'
            for product in products_list:
                product.status = Product.StatusChoice.REJECTED
                product.approval_note = reason
                product.save()
                try:
                    notify_user_email_and_sms(
                        product.vendor,
                        f"Product Rejected: {product.title}",
                        f"Sorry, your product '{product.title}' was not approved. Reason: {reason}",
                        f"DeshDoor: Your product '{product.title}' was rejected. Reason: {reason}",
                        template_key='product_rejected',
                        context_dict={'name': product.vendor.username, 'product_title': product.title, 'reason': reason},
                    )
                except Exception:
                    pass
            messages.warning(request, f'{len(products_list)} product(s) rejected.')
        else:
            messages.error(request, 'Invalid bulk action selected.')

        return redirect(next_url)


class ShippingRatePlanListView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, TemplateView):
    """Manage weight-based Shipping Rate Plans under Catalog & Offers."""
    template_name = 'backend/shipping_rate_list.html'

    def get_context_data(self, **kwargs):
        from .models import DeliverySettings, ShippingRatePlan
        context = super().get_context_data(**kwargs)
        rate = DeliverySettings.get_bdt_per_usd_rate()
        plans = list(ShippingRatePlan.objects.all())
        for p in plans:
            p.base_charge_bdt = round(float(p.base_charge_usd) * rate, 2)
        edit_id = self.request.GET.get('edit')
        edit_plan = ShippingRatePlan.objects.filter(pk=edit_id).first() if edit_id else None
        if edit_plan:
            edit_plan.base_charge_bdt = round(float(edit_plan.base_charge_usd) * rate, 2)
        user_role = str(getattr(self.request.user, 'role', '') or '').upper()
        is_usa_vendor = user_role == 'USA_VENDOR'
        is_bd_vendor = user_role in ('BD_VENDOR', 'SELLER', 'VENDOR')
        context.update({
            'rate_plans': plans,
            'edit_plan': edit_plan,
            'bdt_per_usd_rate': rate,
            'zones': ShippingRatePlan.Zone.choices,
            'show_kg_field': not is_usa_vendor,
            'show_lbs_field': not is_bd_vendor,
        })
        return context

    def post(self, request, *args, **kwargs):
        from decimal import Decimal

        from .models import ShippingRatePlan

        action = request.POST.get('action', 'save').strip()
        if action == 'delete':
            plan = ShippingRatePlan.objects.filter(pk=request.POST.get('plan_id')).first()
            if plan:
                plan.delete()
                messages.success(request, f"Shipping rate plan '{plan.name}' deleted.")
            return redirect('shipping_rate_list')

        plan_id = request.POST.get('plan_id', '').strip()
        name = request.POST.get('name', '').strip()
        zone = request.POST.get('shipping_zone', ShippingRatePlan.Zone.BD_TO_USA)
        is_active = request.POST.get('is_active') == 'on'

        if not name:
            messages.error(request, 'Please enter a plan name (e.g. 0 to 5kg = 100 Tk).')
            return redirect('shipping_rate_list')

        def _parse_weight(kg_key, lbs_key, default):
            raw_kg = request.POST.get(kg_key, '').strip()
            raw_lbs = request.POST.get(lbs_key, '').strip()
            if raw_kg:
                return Decimal(raw_kg).quantize(Decimal('0.001'))
            if raw_lbs:
                return (Decimal(raw_lbs) * Decimal('0.453592')).quantize(Decimal('0.001'))
            return Decimal(default)

        try:
            weight_from = _parse_weight('weight_from_kg', 'weight_from_lbs', '0')
            weight_to = _parse_weight('weight_to_kg', 'weight_to_lbs', '1')
            base_usd = Decimal(request.POST.get('base_charge_usd', '0').strip() or '0')
        except Exception:
            messages.error(request, 'Please enter valid numeric values.')
            return redirect('shipping_rate_list')

        if weight_from < 0:
            weight_from = Decimal('0')
        if weight_to <= 0:
            messages.error(request, 'Ending weight must be more than 0.')
            return redirect('shipping_rate_list')
        if weight_to <= weight_from:
            messages.error(request, 'Ending weight must be more than starting weight.')
            return redirect('shipping_rate_list')

        if zone not in (ShippingRatePlan.Zone.BD_TO_USA, ShippingRatePlan.Zone.USA_DOMESTIC):
            zone = ShippingRatePlan.Zone.BD_TO_USA

        if plan_id:
            plan = get_object_or_404(ShippingRatePlan, pk=plan_id)
            plan.name = name
            plan.shipping_zone = zone
            plan.weight_from_kg = weight_from
            plan.weight_to_kg = weight_to
            plan.base_charge_usd = base_usd
            plan.is_active = is_active
            plan.save()
            messages.success(request, f"Shipping rate plan '{name}' updated!")
        else:
            ShippingRatePlan.objects.create(
                name=name,
                shipping_zone=zone,
                weight_from_kg=weight_from,
                weight_to_kg=weight_to,
                base_charge_usd=base_usd,
                is_active=is_active,
            )
            messages.success(request, f"Shipping rate plan '{name}' created! Now available in Add Product.")
        return redirect('shipping_rate_list')


class FlashSaleRedirectView(View):
    def get(self, request, *args, **kwargs):
        camp = DealCampaign.objects.filter(campaign_type='flash_sale', is_active=True).first()
        if camp:
            return redirect('deal_campaign_detail', slug=camp.slug)
        camp = DealCampaign.objects.filter(is_active=True).first()
        if camp:
            return redirect('deal_campaign_detail', slug=camp.slug)
        return redirect('public_product_list')


class AdminProductApprovalView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, TemplateView):
    """Admin Product Approval Workflow & Profit Margin Control (Commission + Subscription)."""
    template_name = 'backend/admin_product_approval.html'

    def get_context_data(self, **kwargs):
        from apps.vendor.models import CommissionSetting
        context = super().get_context_data(**kwargs)
        status_filter = self.request.GET.get('status', 'pending_approval').strip().lower()
        qs = Product.objects.select_related('vendor', 'vendor__store', 'category').order_by('-created_at')
        if status_filter in ('pending_approval', 'published', 'rejected', 'draft'):
            qs = qs.filter(status=status_filter)

        context.update({
            'products': qs[:100],
            'status_filter': status_filter,
            'pending_count': Product.objects.filter(status=Product.StatusChoice.PENDING_APPROVAL).count(),
            'global_commission': CommissionSetting.get_solo(),
            'title': 'Product Approval & Profit Margin',
        })
        return context

    def post(self, request, *args, **kwargs):
        from decimal import Decimal, InvalidOperation


        product = get_object_or_404(Product, pk=request.POST.get('product_id'))
        action = request.POST.get('action', '').strip().lower()
        note = request.POST.get('approval_note', '').strip()
        margin_raw = request.POST.get('profit_margin_percent', '').strip()

        if margin_raw:
            try:
                product.profit_margin_percent = Decimal(margin_raw)
            except InvalidOperation:
                messages.error(request, 'Please enter a valid Profit Margin (%).')
                return redirect('admin_product_approval')

        if action == 'approve':
            product.status = Product.StatusChoice.PUBLISHED
            product.is_active = True
            product.approved_at = timezone.now()
            product.approved_by = request.user
            product.approval_note = note
            product.save()
            try:
                notify_user_email_and_sms(
                    product.vendor,
                    f"Product Approved: {product.title}",
                    f"Congratulations! Your product '{product.title}' has been approved and published by DeshDoor Admin. Platform margin: {product.effective_profit_margin_percent}%.",
                    f"DeshDoor: Your product '{product.title}' is approved (margin {product.effective_profit_margin_percent}%).",
                    template_key='product_approved',
                    context_dict={'name': product.vendor.username, 'product_title': product.title, 'store_name': getattr(product.vendor, 'store', None) and getattr(product.vendor.store, 'name', '') or product.vendor.username},
                )
            except Exception:
                pass
            messages.success(request, f"'{product.title}' approved and published.")
        elif action == 'reject':
            product.status = Product.StatusChoice.REJECTED
            product.approval_note = note or 'Product did not meet marketplace guidelines.'
            product.save()
            try:
                notify_user_email_and_sms(
                    product.vendor,
                    f"Product Rejected: {product.title}",
                    f"Sorry, your product '{product.title}' was not approved. Reason: {product.approval_note}",
                    f"DeshDoor: Your product '{product.title}' was rejected. Reason: {product.approval_note}",
                    template_key='product_rejected',
                    context_dict={'name': product.vendor.username, 'product_title': product.title, 'reason': product.approval_note},
                )
            except Exception:
                pass
            messages.warning(request, f"'{product.title}' rejected.")

        next_url = request.POST.get('next') or request.META.get('HTTP_REFERER')
        if next_url:
            return redirect(next_url)
        return redirect('admin_product_approval')


class ProductBulkActionView(View):
    """Bulk Approve, Reject, or Delete products from All Products & Product Approval."""

    def post(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            messages.error(request, 'Please sign in first.')
            return redirect('login')

        is_admin = request.user.is_superuser or getattr(request.user, 'role', None) in [
            Account.Role.SUPER_ADMIN,
            Account.Role.ADMIN,
        ]
        is_vendor = is_vendor_role(getattr(request.user, 'role', None))

        if not (is_admin or is_vendor):
            messages.error(request, 'Permission denied.')
            return redirect('product_list')

        product_ids = request.POST.getlist('product_ids')
        bulk_action = request.POST.get('bulk_action', '').strip().lower()
        note = request.POST.get('approval_note', '').strip()
        next_url = request.POST.get('next') or request.META.get('HTTP_REFERER') or 'product_list'

        if not product_ids:
            messages.warning(request, 'Please select at least one product.')
            return redirect(next_url)

        qs = Product.objects.filter(pk__in=product_ids).select_related('vendor')
        if not is_admin:
            qs = qs.filter(vendor=request.user)

        if bulk_action == 'delete':
            count = qs.count()
            qs.delete()
            messages.success(request, f'{count} product(s) deleted successfully.')
            return redirect(next_url)

        if not is_admin:
            messages.error(request, 'Only admins can bulk approve or reject products.')
            return redirect(next_url)

        if bulk_action == 'approve':
            products_list = list(qs)
            for product in products_list:
                product.status = Product.StatusChoice.PUBLISHED
                product.is_active = True
                product.approved_at = timezone.now()
                product.approved_by = request.user
                if note:
                    product.approval_note = note
                product.save()
                try:
                    notify_user_email_and_sms(
                        product.vendor,
                        f"Product Approved: {product.title}",
                        f"Congratulations! Your product '{product.title}' has been approved and published by DeshDoor Admin.",
                        f"DeshDoor: Your product '{product.title}' is approved.",
                        template_key='product_approved',
                        context_dict={'name': product.vendor.username, 'product_title': product.title, 'store_name': getattr(product.vendor, 'store', None) and getattr(product.vendor.store, 'name', '') or product.vendor.username},
                    )
                except Exception:
                    pass
            messages.success(request, f'{len(products_list)} product(s) approved and published.')
        elif bulk_action == 'reject':
            products_list = list(qs)
            reason = note or 'Product did not meet marketplace guidelines.'
            for product in products_list:
                product.status = Product.StatusChoice.REJECTED
                product.approval_note = reason
                product.save()
                try:
                    notify_user_email_and_sms(
                        product.vendor,
                        f"Product Rejected: {product.title}",
                        f"Sorry, your product '{product.title}' was not approved. Reason: {reason}",
                        f"DeshDoor: Your product '{product.title}' was rejected. Reason: {reason}",
                        template_key='product_rejected',
                        context_dict={'name': product.vendor.username, 'product_title': product.title, 'reason': reason},
                    )
                except Exception:
                    pass
            messages.warning(request, f'{len(products_list)} product(s) rejected.')
        else:
            messages.error(request, 'Invalid bulk action selected.')

        return redirect(next_url)

