from django.conf import settings
from django.core.cache import cache
from django.db.models import Sum

from apps.orders.models import Cart
from apps.setting.models import SiteSetting


def my_setting(request):
    return {'MY_SETTING': settings}

def language_code(request):
    return {"LANGUAGE_CODE": getattr(request, 'LANGUAGE_CODE', 'en')}

def get_cookie(request):
    return {"COOKIES": request.COOKIES}

# Add the 'ENVIRONMENT' setting to the template context
def environment(request):
    return {'ENVIRONMENT': settings.ENVIRONMENT}


def site_global_settings(request):
    cache_key = 'site_global_settings_cache'
    site_settings = cache.get(cache_key)
    if site_settings is None:
        site_settings = SiteSetting.objects.first()
        if not site_settings:
            try:
                site_settings = SiteSetting.objects.create()
            except Exception:
                site_settings = None
        if site_settings:
            cache.set(cache_key, site_settings, timeout=300)

    return {
        'global_settings': site_settings
    }


def cart_count(request):
    count = 0
    wishlist_count = 0

    try:
        if request.user.is_authenticated:
            cart = Cart.objects.filter(user=request.user).first()
            if cart:
                count = cart.items.aggregate(total=Sum('quantity'))['total'] or 0

            from apps.products.models import Wishlist
            wishlist_count = Wishlist.objects.filter(user=request.user).count()
        elif request.session.session_key:
            cart = Cart.objects.filter(session_key=request.session.session_key).first()
            if cart:
                count = cart.items.aggregate(total=Sum('quantity'))['total'] or 0
    except Exception:
        pass

    return {
        'cart_count': count,
        'wishlist_count': wishlist_count,
    }
