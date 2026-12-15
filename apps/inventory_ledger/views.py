from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.views import View
from django.views.generic import TemplateView

from apps.accounts.rbac import has_role_permission, warehouse_scope_for
from apps.accounts.views import VuxyVerticalLayoutMixin
from apps.orders.models import Order, OrderTrackingEvent
from .models import (CargoBox, CargoBoxItem, InboundRequest, InboundRequestItem,
                     QualityCheck, StockMovement, TransferTrackingEvent, Warehouse,
                     WarehouseStock, WarehouseTransfer, WarehouseTransferItem)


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
        ).prefetch_related('items', 'cargo_boxes__items', 'tracking_events')
        inbound_requests = InboundRequest.objects.select_related('vendor', 'warehouse').prefetch_related('items__product', 'items__quality_checks')
        if warehouse_scope is not None:
            warehouses = warehouses.filter(code__in=warehouse_scope)
            stocks = stocks.filter(warehouse__code__in=warehouse_scope)
            transfers = transfers.filter(
                Q(source_warehouse__code__in=warehouse_scope)
                | Q(destination_warehouse__code__in=warehouse_scope)
            )
            inbound_requests = inbound_requests.filter(warehouse__code__in=warehouse_scope)
        context.update({
            'title': 'Warehouse Management',
            'warehouses': warehouses.order_by('code'),
            'stocks': stocks.order_by('warehouse__code', 'product__title')[:100],
            'transfers': transfers.order_by('-created_at')[:50],
            'warehouse_scope': warehouse_scope,
            'receiving_warehouses': warehouses,
            'inbound_requests': inbound_requests[:50],
            'tracking_orders': Order.objects.exclude(
                status__in=[Order.StatusChoice.CANCELLED, Order.StatusChoice.RETURNED]
            ).order_by('-created_at')[:50],
            'warehouse_tracking_stages': [
                (value, label) for value, label in OrderTrackingEvent.Stage.choices
                if value not in {
                    OrderTrackingEvent.Stage.ORDER_STATUS,
                    OrderTrackingEvent.Stage.BD_VENDOR_PREPARING,
                    OrderTrackingEvent.Stage.BD_VENDOR_PACKED,
                    OrderTrackingEvent.Stage.USA_VENDOR_PREPARING,
                    OrderTrackingEvent.Stage.USA_VENDOR_PACKED,
                    OrderTrackingEvent.Stage.COURIER_STATUS,
                }
            ],
        })
        return context


class VendorInboundView(LoginRequiredMixin, VuxyVerticalLayoutMixin, TemplateView):
    template_name = 'inventory_ledger/vendor_inbound.html'

    def dispatch(self, request, *args, **kwargs):
        from apps.accounts.rbac import is_vendor_role
        if not is_vendor_role(getattr(request.user, 'role', None)):
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        from apps.products.models import Product
        context = super().get_context_data(**kwargs)
        context.update({
            'title': 'Send stock to BD warehouse',
            'products': Product.objects.filter(vendor=self.request.user).order_by('title'),
            'inbound_requests': InboundRequest.objects.filter(vendor=self.request.user).prefetch_related('items__product'),
        })
        return context

    def post(self, request, *args, **kwargs):
        from apps.products.models import Product
        bd_warehouse = get_object_or_404(Warehouse, code=Warehouse.Code.BD, is_active=True)
        product_ids = request.POST.getlist('product')
        quantities = request.POST.getlist('quantity')
        items = []
        for product_id, raw_qty in zip(product_ids, quantities):
            try:
                qty = int(raw_qty)
                product = Product.objects.get(pk=product_id, vendor=request.user)
            except (ValueError, Product.DoesNotExist):
                continue
            if qty > 0:
                items.append((product, qty))
        if not items:
            messages.error(request, 'Select at least one of your products and enter a positive quantity.')
            return redirect('vendor_inbound')
        import uuid
        reference = f"IN-{timezone.now():%y%m%d%H%M%S}-{request.user.pk}-{uuid.uuid4().hex[:6].upper()}"
        with transaction.atomic():
            inbound = InboundRequest.objects.create(
                reference_no=reference, vendor=request.user, warehouse=bd_warehouse,
                notes=request.POST.get('notes', '').strip(),
            )
            InboundRequestItem.objects.bulk_create([
                InboundRequestItem(request=inbound, product=product, quantity_expected=qty)
                for product, qty in items
            ])
        messages.success(request, f'Inbound request {reference} submitted.')
        return redirect('vendor_inbound')


class InboundActionView(LoginRequiredMixin, View):
    def post(self, request, pk):
        if not has_role_permission(request.user, 'wms.access'):
            raise PermissionDenied
        inbound = get_object_or_404(InboundRequest.objects.prefetch_related('items'), pk=pk)
        scope = warehouse_scope_for(request.user)
        if scope is not None and inbound.warehouse.code not in scope:
            raise PermissionDenied
        action = request.POST.get('action')
        allowed_transition = (
            (action == 'approve' and inbound.status == InboundRequest.Status.REQUESTED)
            or (action == 'reject' and inbound.status == InboundRequest.Status.REQUESTED)
            or (action == 'in_transit' and inbound.status == InboundRequest.Status.APPROVED)
        )
        if allowed_transition:
            inbound.status = {
                'approve': InboundRequest.Status.APPROVED,
                'reject': InboundRequest.Status.REJECTED,
                'in_transit': InboundRequest.Status.IN_TRANSIT,
            }[action]
            inbound.save(update_fields=['status', 'updated_at'])
            messages.success(request, f'{inbound.reference_no}: {inbound.get_status_display()}.')
        elif action == 'receive':
            self.receive_scanned_item(request, inbound)
        else:
            messages.error(request, 'This inbound request cannot be changed in its current status.')
        return redirect('wms_dashboard')

    def receive_scanned_item(self, request, inbound):
        code = request.POST.get('barcode', '').strip()
        try:
            qty = int(request.POST.get('quantity', '1'))
            accepted = int(request.POST.get('accepted') or qty)
        except ValueError:
            messages.error(request, 'Enter valid quantities.')
            return
        damaged = qty - accepted
        if not code or qty < 1 or accepted < 0 or accepted > qty:
            messages.error(request, 'Scan a product code and ensure accepted quantity is between zero and received quantity.')
            return
        from apps.products.models import Product
        product = Product.objects.filter(Q(sku=code) | Q(barcode=code)).first()
        item = inbound.items.filter(product=product).first() if product else None
        if not item:
            messages.error(request, 'Scanned product is not included in this inbound request.')
            return
        remaining = item.quantity_expected - item.quantity_received
        if qty > remaining:
            messages.error(request, f'Only {remaining} units remain expected for this product.')
            return
        with transaction.atomic():
            item.quantity_received += qty
            item.save(update_fields=['quantity_received'])
            QualityCheck.objects.create(
                inbound_item=item, quantity_checked=qty, quantity_accepted=accepted,
                quantity_damaged=damaged,
                result=(QualityCheck.Result.FAIL if accepted == 0 else QualityCheck.Result.PARTIAL if damaged else QualityCheck.Result.PASS),
                damage_note=request.POST.get('damage_note', '').strip(), checked_by=request.user,
            )
            if accepted:
                stock, _ = WarehouseStock.objects.select_for_update().get_or_create(
                    warehouse=inbound.warehouse, product=item.product, variant=item.variant,
                    defaults={'cost_currency': inbound.warehouse.default_currency},
                )
                stock.quantity_on_hand += accepted
                stock.save(update_fields=['quantity_on_hand', 'updated_at'])
                StockMovement.objects.create(
                    warehouse=inbound.warehouse, product=item.product, variant=item.variant,
                    movement_type=StockMovement.MovementType.IN, quantity_delta=accepted,
                    balance_after=stock.quantity_on_hand, currency=stock.cost_currency,
                    note=f'{inbound.reference_no} received via scan {code}', created_by=request.user,
                )
            if all(row.quantity_received >= row.quantity_expected for row in inbound.items.all()):
                inbound.status = InboundRequest.Status.RECEIVED
            else:
                inbound.status = InboundRequest.Status.RECEIVING
            inbound.save(update_fields=['status', 'updated_at'])
        messages.success(request, f'QC logged: accepted {accepted}, damaged {damaged}.')


class TransferActionView(LoginRequiredMixin, View):
    def post(self, request, pk):
        if not has_role_permission(request.user, 'wms.access'):
            raise PermissionDenied
        transfer = get_object_or_404(WarehouseTransfer.objects.prefetch_related('items'), pk=pk)
        scope = warehouse_scope_for(request.user)
        if scope is not None and (
            transfer.source_warehouse.code not in scope
            or transfer.destination_warehouse.code not in scope
        ):
            raise PermissionDenied
        action = request.POST.get('action')
        if action == 'ship' and transfer.status == WarehouseTransfer.Status.DRAFT:
            items = list(transfer.items.select_related('product', 'variant').all())
            if not items:
                messages.error(request, 'Add shipment items before creating the manifest.')
                return redirect('wms_dashboard')
            for item in items:
                packed = CargoBoxItem.objects.filter(
                    box__transfer=transfer, product=item.product, variant=item.variant,
                ).aggregate(total=Sum('quantity'))['total'] or 0
                if packed < item.quantity_sent:
                    messages.error(request, f'Pack all {item.quantity_sent} units of {item.product} before shipping.')
                    return redirect('wms_dashboard')
            with transaction.atomic():
                source_stocks = {}
                for item in items:
                    stock = WarehouseStock.objects.select_for_update().filter(
                        warehouse=transfer.source_warehouse, product=item.product, variant=item.variant,
                    ).first()
                    if not stock or stock.quantity_available < item.quantity_sent:
                        messages.error(request, f'Insufficient source stock for {item.product}.')
                        return redirect('wms_dashboard')
                    source_stocks[item.pk] = stock
                for item in items:
                    stock = source_stocks[item.pk]
                    stock.quantity_on_hand -= item.quantity_sent
                    stock.save(update_fields=['quantity_on_hand', 'updated_at'])
                    StockMovement.objects.create(
                        warehouse=transfer.source_warehouse, product=item.product, variant=item.variant,
                        movement_type=StockMovement.MovementType.TRANSFER_OUT,
                        quantity_delta=-item.quantity_sent, balance_after=stock.quantity_on_hand,
                        currency=stock.cost_currency, reference_transfer=transfer,
                        note=f'Manifest {transfer.reference_no}', created_by=request.user,
                    )
                    dest, _ = WarehouseStock.objects.get_or_create(
                        warehouse=transfer.destination_warehouse, product=item.product, variant=item.variant,
                        defaults={'cost_currency': transfer.destination_warehouse.default_currency},
                    )
                    dest.quantity_in_transit += item.quantity_sent
                    dest.save(update_fields=['quantity_in_transit', 'updated_at'])
                transfer.status = WarehouseTransfer.Status.IN_TRANSIT
                transfer.shipped_at = timezone.now()
                transfer.save(update_fields=['status', 'shipped_at'])
                TransferTrackingEvent.objects.create(
                    transfer=transfer, status='Shipment departed', location=transfer.source_warehouse.name,
                    created_by=request.user,
                )
        elif action == 'event' and transfer.status == WarehouseTransfer.Status.IN_TRANSIT:
            status = request.POST.get('status', '').strip()[:80]
            if status:
                TransferTrackingEvent.objects.create(
                    transfer=transfer, status=status,
                    location=request.POST.get('location', '').strip()[:160],
                    notes=request.POST.get('notes', '').strip(), created_by=request.user,
                )
        elif action == 'receive' and transfer.status == WarehouseTransfer.Status.IN_TRANSIT:
            with transaction.atomic():
                for item in transfer.items.select_related('product', 'variant').all():
                    destination_stock, _ = WarehouseStock.objects.select_for_update().get_or_create(
                        warehouse=transfer.destination_warehouse,
                        product=item.product,
                        variant=item.variant,
                        defaults={'cost_currency': transfer.destination_warehouse.default_currency},
                    )
                    destination_stock.quantity_in_transit = max(0, destination_stock.quantity_in_transit - item.quantity_sent)
                    destination_stock.quantity_on_hand += item.quantity_sent
                    destination_stock.save(update_fields=['quantity_in_transit', 'quantity_on_hand', 'updated_at'])
                    item.quantity_received = item.quantity_sent
                    item.save(update_fields=['quantity_received'])
                    StockMovement.objects.create(
                        warehouse=transfer.destination_warehouse, product=item.product, variant=item.variant,
                        movement_type=StockMovement.MovementType.TRANSFER_IN,
                        quantity_delta=item.quantity_sent, balance_after=destination_stock.quantity_on_hand,
                        currency=destination_stock.cost_currency, reference_transfer=transfer,
                        note=f'Received {transfer.reference_no}', created_by=request.user,
                    )
                transfer.status = WarehouseTransfer.Status.RECEIVED
                transfer.received_at = timezone.now()
                transfer.save(update_fields=['status', 'received_at'])
                TransferTrackingEvent.objects.create(
                    transfer=transfer, status='Shipment received', location=transfer.destination_warehouse.name,
                    created_by=request.user,
                )
        else:
            messages.error(request, 'This shipment action is not available in its current status.')
        return redirect('wms_dashboard')


class TransferManifestView(LoginRequiredMixin, VuxyVerticalLayoutMixin, TemplateView):
    template_name = 'inventory_ledger/transfer_manifest.html'

    def dispatch(self, request, *args, **kwargs):
        if not has_role_permission(request.user, 'wms.access'):
            raise PermissionDenied
        self.transfer = get_object_or_404(WarehouseTransfer.objects.select_related(
            'source_warehouse', 'destination_warehouse'
        ).prefetch_related('items__product', 'cargo_boxes__items__product'), pk=kwargs['pk'])
        scope = warehouse_scope_for(request.user)
        if scope is not None and (self.transfer.source_warehouse.code not in scope or self.transfer.destination_warehouse.code not in scope):
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        import base64
        from io import BytesIO
        import qrcode
        from barcode import get as get_barcode
        from barcode.writer import SVGWriter
        context = super().get_context_data(**kwargs)
        labels = []
        for box in self.transfer.cargo_boxes.all():
            qr_buffer = BytesIO()
            qrcode.make(box.box_no).save(qr_buffer, format='PNG')
            barcode_buffer = BytesIO()
            get_barcode('code128', box.box_no, writer=SVGWriter()).write(barcode_buffer)
            labels.append({
                'box': box,
                'qr_data': base64.b64encode(qr_buffer.getvalue()).decode('ascii'),
                'barcode_data': base64.b64encode(barcode_buffer.getvalue()).decode('ascii'),
            })
        context.update({'transfer': self.transfer, 'labels': labels, 'title': f'Manifest {self.transfer.reference_no}'})
        return context

    def post(self, request, *args, **kwargs):
        if self.transfer.status != WarehouseTransfer.Status.DRAFT:
            messages.error(request, 'Cartons can only be packed before the shipment leaves.')
            return redirect('wms_transfer_manifest', pk=self.transfer.pk)
        box_no = request.POST.get('box_no', '').strip()
        try:
            weight = float(request.POST.get('weight_kg') or 0)
            length = float(request.POST.get('length_cm') or 0) or None
            width = float(request.POST.get('width_cm') or 0) or None
            height = float(request.POST.get('height_cm') or 0) or None
        except ValueError:
            messages.error(request, 'Enter valid carton measurements.')
            return redirect('wms_transfer_manifest', pk=self.transfer.pk)
        product_ids = request.POST.getlist('product')
        quantities = request.POST.getlist('quantity')
        packed = []
        for product_id, raw_qty in zip(product_ids, quantities):
            try:
                item = self.transfer.items.get(pk=product_id)
                qty = int(raw_qty)
            except (ValueError, WarehouseTransferItem.DoesNotExist):
                continue
            already_packed = CargoBoxItem.objects.filter(box__transfer=self.transfer, product=item.product, variant=item.variant).aggregate(total=Sum('quantity'))['total'] or 0
            if qty > 0 and already_packed + qty <= item.quantity_sent:
                packed.append((item, qty))
        if not box_no or weight < 0 or not packed:
            messages.error(request, 'Enter a carton number and pack at least one valid shipment item.')
            return redirect('wms_transfer_manifest', pk=self.transfer.pk)
        with transaction.atomic():
            box = CargoBox.objects.create(
                transfer=self.transfer, box_no=box_no, weight_kg=weight,
                length_cm=length, width_cm=width, height_cm=height,
            )
            CargoBoxItem.objects.bulk_create([
                CargoBoxItem(box=box, product=item.product, variant=item.variant, quantity=qty)
                for item, qty in packed
            ])
        messages.success(request, f'Carton {box_no} added to the manifest.')
        return redirect('wms_transfer_manifest', pk=self.transfer.pk)
