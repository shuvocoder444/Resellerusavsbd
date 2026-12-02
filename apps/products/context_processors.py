from django.core.cache import cache

from apps.products.models import Category


def category_menu_context(request):
    cache_key = 'mega_menu_categories_context'
    categories = cache.get(cache_key)
    if categories is None:
        categories = list(Category.objects.filter(
            parent__isnull=True,
            is_active=True
        ).exclude(
            menu_group__in=['none', '', None]
        ).prefetch_related(
            'subcategories__subcategories'
        ).order_by('order', 'name'))
        cache.set(cache_key, categories, timeout=300)

    return {
        'mega_menu_categories': categories
    }
