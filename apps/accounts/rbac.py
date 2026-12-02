"""Central role capabilities shared by views and the access middleware."""

from .models import Account


ROLE_PERMISSIONS = {
    Account.Role.SUPER_ADMIN: {"*"},
    Account.Role.ADMIN: {"admin.access", "users.manage", "catalog.manage", "orders.manage", "vendors.manage", "wms.access", "products.manage_own", "orders.manage_own", "vendor.access"},
    Account.Role.SELLER: {"vendor.access", "products.manage_own", "orders.manage_own"},
    Account.Role.BD_VENDOR: {"vendor.access", "products.manage_own", "orders.manage_own"},
    Account.Role.USA_VENDOR: {"vendor.access", "products.manage_own", "orders.manage_own"},
    Account.Role.WMS: {"wms.access"},
    Account.Role.CUSTOMER: {"customer.access"},
}


def role_of(user):
    return getattr(user, "role", None)


def is_vendor_role(role):
    return str(role).upper() in {Account.Role.SELLER, Account.Role.BD_VENDOR, Account.Role.USA_VENDOR, "VENDOR"}


def has_role_permission(user, permission):
    if not user or not user.is_authenticated or not user.is_active:
        return False
    if user.is_superuser:
        return True
    role = role_of(user)
    if permission == "admin.access" and role == Account.Role.ADMIN and not user.is_staff:
        return False
    role_permissions = ROLE_PERMISSIONS.get(role, set())
    if "*" in role_permissions or permission in role_permissions:
        return True
    # Django groups and per-user permissions can grant additional capabilities.
    return user.has_perm(f"accounts.{permission.replace('.', '_')}")


def warehouse_scope_for(user):
    """Return warehouse codes visible to this user; None means all, empty means none."""
    if not user or not user.is_authenticated or not user.is_active:
        return set()
    if user.is_superuser or role_of(user) in {Account.Role.SUPER_ADMIN, Account.Role.ADMIN, Account.Role.WMS}:
        return None
    if role_of(user) == Account.Role.BD_VENDOR:
        return {"BD"}
    if role_of(user) == Account.Role.USA_VENDOR:
        return {"US"}
    return set()


class RoleAccessMiddleware:
    """Second access-control layer for sensitive URL families."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        path = request.path_info
        permission = None
        # Account dashboard views have role-checking mixins of their own. Let
        # those return the app's normal login/dashboard redirects for wrong roles.
        if path.startswith("/settings/"):
            permission = "admin.access"
        elif path.startswith("/inventory/"):
            permission = "wms.access"
        elif path.startswith(("/products/categories/", "/products/backend/")):
            permission = "catalog.manage"
        elif path in {"/products/add/"} or path.startswith(("/products/edit/", "/products/delete/")):
            permission = "products.manage_own"
        elif path.startswith(("/orders/admin/", "/orders/backend/", "/orders/dashboard/admin/")):
            permission = "orders.manage"
        elif path.startswith(("/orders/vendor/", "/orders/seller/", "/orders/dashboard/vendor/", "/orders/dashboard/coupons/", "/orders/dashboard/delivery-settings/")):
            permission = "orders.manage_own"

        if permission and not has_role_permission(request.user, permission):
            from django.core.exceptions import PermissionDenied
            raise PermissionDenied
        return self.get_response(request)
