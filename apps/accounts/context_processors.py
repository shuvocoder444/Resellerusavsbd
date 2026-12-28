from django.urls import NoReverseMatch, reverse

from .models import Account
from .rbac import has_role_permission, is_vendor_role


def navbar_user_profile(request):
    """Build the dynamic user profile data used by the dashboard navbar."""
    user = getattr(request, 'user', None)
    if not user or not user.is_authenticated:
        return {'nav_profile': None}

    role = getattr(user, 'role', None)
    store = getattr(user, 'store', None)
    full_name = (user.get_full_name() or '').strip()
    display_name = full_name or user.username

    if user.is_superuser or role == Account.Role.SUPER_ADMIN:
        role_label, role_kind = 'Super Admin', 'admin'
    elif role == Account.Role.ADMIN or has_role_permission(user, 'admin.access'):
        role_label, role_kind = 'Admin', 'admin'
    elif is_vendor_role(role):
        role_kind = 'seller'
        country = getattr(store, 'country', None)
        if role == Account.Role.BD_VENDOR or country == 'BD':
            role_label = 'BD Seller'
        elif role == Account.Role.USA_VENDOR or country == 'US':
            role_label = 'USA Seller'
        else:
            role_label = 'Seller'
    elif role == Account.Role.CUSTOMER:
        role_label, role_kind = 'Customer', 'customer'
    elif role == Account.Role.WMS:
        role_label, role_kind = 'Warehouse (WMS)', 'wms'
    else:
        role_label, role_kind = user.get_role_display() if hasattr(user, 'get_role_display') else 'User', 'other'

    avatar_url = None
    if getattr(user, 'avatar', None) and user.avatar.name:
        avatar_url = user.avatar.url
    elif store and getattr(store, 'logo', None) and store.logo.name:
        avatar_url = store.logo.url

    store_url = None
    if store and getattr(store, 'slug', None):
        try:
            store_url = reverse('store_profile', kwargs={'slug': store.slug})
        except NoReverseMatch:
            store_url = None

    return {
        'nav_profile': {
            'user': user,
            'display_name': display_name,
            'username': user.username,
            'role_label': role_label,
            'role_kind': role_kind,
            'avatar_url': avatar_url,
            'initials': display_name[:1].upper(),
            'store': store,
            'store_name': getattr(store, 'name', '') if store else '',
            'store_url': store_url,
        }
    }
