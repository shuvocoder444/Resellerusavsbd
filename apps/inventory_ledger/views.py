from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.views.generic import TemplateView

from apps.accounts.rbac import has_role_permission, warehouse_scope_for
from apps.accounts.views import VuxyVerticalLayoutMixin
from .models import Warehouse, WarehouseStock, WarehouseTransfer


class WMSDashboardView(LoginRequiredMixin, VuxyVerticalLayoutMixin, TemplateView):
    template_name = 'inventory_ledger/wms_dashboard.html'

    def dispatch(self, request, *args, **kwargs):
        if not has_role_permission(request.user, 'wms.access'):
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        warehouse_scope = warehouse_scope_for(self.request.user)
        warehouses = Warehouse.objects.filter(is_active=True)
        stocks = WarehouseStock.objects.select_related(
            'warehouse', 'product', 'variant', 'cost_currency'
        )
        transfers = WarehouseTransfer.objects.select_related(
            'source_warehouse', 'destination_warehouse'
        ).prefetch_related('items')
        if warehouse_scope is not None:
            warehouses = warehouses.filter(code__in=warehouse_scope)
            stocks = stocks.filter(warehouse__code__in=warehouse_scope)
            transfers = transfers.filter(
                Q(source_warehouse__code__in=warehouse_scope)
                | Q(destination_warehouse__code__in=warehouse_scope)
            )
        context.update({
            'title': 'Warehouse Management',
            'warehouses': warehouses.order_by('code'),
            'stocks': stocks.order_by('warehouse__code', 'product__title')[:100],
            'transfers': transfers.order_by('-created_at')[:50],
            'warehouse_scope': warehouse_scope,
        })
        return context
