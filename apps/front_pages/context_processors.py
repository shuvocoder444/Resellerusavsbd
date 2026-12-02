from django.core.cache import cache

from apps.front_pages.models import Page
from apps.products.models import Category


def footer_pages_processor(request):
    cache_key = 'global_footer_menu_context_v1'
    cached_context = cache.get(cache_key)
    if cached_context is not None:
        return cached_context

    # মেগা মেনু ক্যাটাগরি
    mega_menu_categories = list(Category.objects.filter(
        parent__isnull=True,
        is_active=True,
        menu_group='all_categories'
    ).prefetch_related(
        'subcategories__subcategories'
    ).order_by('order', 'name'))

    if not mega_menu_categories:
        mega_menu_categories = list(Category.objects.filter(
            parent__isnull=True,
            is_active=True
        ).exclude(
            menu_group__in=['none', '', None]
        ).prefetch_related(
            'subcategories__subcategories'
        ).order_by('order', 'name'))

    # পেজের জন্য সেফ কুয়েরি
    page_qs = Page.objects.all()
    page_fields = {f.name for f in Page._meta.get_fields()}
    if 'is_active' in page_fields:
        page_qs = page_qs.filter(is_active=True)
    if 'status' in page_fields:
        page_qs = page_qs.filter(status='published')

    # ক্যাটাগরির জন্য সেফ কুয়েরি
    cat_qs = Category.objects.all()
    cat_fields = {f.name for f in Category._meta.get_fields()}
    if 'is_active' in cat_fields:
        cat_qs = cat_qs.filter(is_active=True)

    result = {
        # Header & Mega Menu
        'header_pages': list(page_qs.filter(menu_group='header').order_by('order', 'id')),
        'header_categories': list(cat_qs.filter(menu_group='header', parent__isnull=True).order_by('order', 'id')),
        'mega_menu_categories': mega_menu_categories,

        # Footers
        'footer_1_pages': list(page_qs.filter(menu_group='footer_1').order_by('order', 'id')),
        'footer_1_categories': list(cat_qs.filter(menu_group='footer_1').order_by('order', 'id')),

        'footer_2_pages': list(page_qs.filter(menu_group='footer_2').order_by('order', 'id')),
        'footer_2_categories': list(cat_qs.filter(menu_group='footer_2').order_by('order', 'id')),

        'footer_3_pages': list(page_qs.filter(menu_group='footer_3').order_by('order', 'id')),
        'footer_3_categories': list(cat_qs.filter(menu_group='footer_3').order_by('order', 'id')),

        'footer_4_pages': list(page_qs.filter(menu_group='footer_4').order_by('order', 'id')),
        'footer_4_categories': list(cat_qs.filter(menu_group='footer_4').order_by('order', 'id')),

        # All Categories Menu
        'all_categories_pages': list(page_qs.filter(menu_group='all_categories').order_by('order', 'id')),
        'all_categories_categories': list(cat_qs.filter(menu_group='all_categories').order_by('order', 'id')),
    }

    cache.set(cache_key, result, timeout=300)
    return result
