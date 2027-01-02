import json
import os
import re
from decimal import Decimal, InvalidOperation

import requests
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, F, Q, Sum
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.crypto import get_random_string
from django.utils.safestring import mark_safe
from django.views import View
from django.views.decorators.http import require_GET, require_http_methods, require_POST
from django.views.generic import ListView, TemplateView

from apps.accounts.models import Account
from apps.accounts.rbac import is_vendor_role
from apps.accounts.views import VuxyVerticalLayoutMixin, is_admin_user
from apps.orders.forms import (
    AdminOrderEditForm,
    CheckoutForm,
    CouponForm,
)
from apps.orders.measurements import parse_custom_measurements
from apps.orders.models import (
    Cart,
    CartItem,
    Coupon,
    Order,
    OrderItem,
    OrderTrackingEvent,
    OrderTrackingSettings,
    SteadfastConfig,
    SteadfastPickupRequest,
)
from apps.orders.tracking import create_tracking_event
from apps.products.models import Category, DeliverySettings, Product, ProductVariant
from apps.setting.emailing import send_dynamic_email
from apps.setting.utils import clean_bangladeshi_phone, send_custom_sms
from web_project.template_helpers.theme import TemplateHelper


def get_frontend_layout_context(request=None, base_context=None):
    """
    à¦—à§à¦²à§‹à¦¬à¦¾à¦² à¦²à§‡à¦†à¦‰à¦Ÿ à¦•à¦¨à¦Ÿà§‡à¦•à§à¦¸à¦Ÿ à¦¤à§ˆà¦°à¦¿ à¦•à¦°à¦¾à¦° à¦«à¦¾à¦‚à¦¶à¦¨ (TemplateLayout à¦›à¦¾à¦¡à¦¼à¦¾)
    """
    if base_context is None:
        base_context = {}

    context = base_context.copy()

    # à¦«à§à¦°à¦¨à§à¦Ÿà¦à¦¨à§à¦¡ à¦²à§‡à¦†à¦‰à¦Ÿà§‡à¦° à¦œà¦¨à§à¦¯ à¦ªà§à¦°à¦¯à¦¼à§‹à¦œà¦¨à§€à¦¯à¦¼ à¦ªà§à¦¯à¦¾à¦°à¦¾à¦®à¦¿à¦Ÿà¦¾à¦°à¦—à§à¦²à§‹ à¦¯à§à¦•à§à¦¤ à¦•à¦°à¦¾
    context.update({
        "layout": "front",
        "is_frontend": True,
        "categories": Category.objects.filter(is_active=True),
        "layout_path": TemplateHelper.set_layout("layout_front.html", context),
    })

    if request:
        context["active_url"] = request.path

    if hasattr(TemplateHelper, 'map_context'):
        TemplateHelper.map_context(context)

    return context


def get_or_create_cart(request):
    if request.user.is_authenticated:
        cart, created = Cart.objects.get_or_create(user=request.user)
    else:
        if not request.session.session_key:
            request.session.create()
        cart, created = Cart.objects.get_or_create(session_key=request.session.session_key)
    return cart


def get_delivery_location(request):
    location = request.session.get('delivery_location')
    if location:
        return location

    return {
        'division': 'Dhaka',
        'district': 'Dhaka',
        'thana': 'Dhanmondi',
    }


def find_delivery_location(division, district, thana):
    json_path = os.path.join(settings.BASE_DIR, 'apps', 'orders', 'data', 'bd_districts_thanas.json')
    with open(json_path, 'r', encoding='utf-8') as location_file:
        locations = json.load(location_file)

    district_key = str(district or '').strip().casefold()
    thana_key = str(thana or '').strip().casefold()
    for entry in locations:
        if entry.get('district', '').strip().casefold() != district_key:
            continue
        if division and entry.get('division', '').strip().casefold() != str(division).strip().casefold():
            continue
        if not thana_key:
            return {
                'division': entry.get('division', ''),
                'district': entry.get('district', ''),
                'thana': '',
            }
        match = next(
            (area.get('name') for area in entry.get('thanas', [])
             if area.get('name', '').strip().casefold() == thana_key),
            None,
        )
        if match:
            return {
                'division': entry.get('division', ''),
                'district': entry.get('district', ''),
                'thana': match,
            }
    return None


def delivery_zone_for_district(district):
    return 'inside' if str(district or '').strip().casefold() == 'dhaka' else 'outside'


def get_order_tracking_context(order):
    tracking_steps = [
        ('pending', 'Order Placed', 'Order received'),
        ('processing', 'Processing', 'Sent to seller'),
        ('packaging', 'Seller Packaging', 'Seller preparing products'),
        ('ready_for_admin', 'Sent to Admin', 'Seller completed fulfillment'),
        ('confirmed', 'Admin Confirmed', 'Order verified by admin'),
        ('pickup', 'Pickup', 'Ready for courier pickup'),
        ('shipped', 'Delivery', 'Out for delivery'),
        ('delivered', 'Delivered', 'Package received'),
    ]
    current_stage = next((i for i, stage in enumerate(tracking_steps) if stage[0] == order.status), -1)
    vendor_countries = set(
        order.items.filter(product__vendor__store__isnull=False)
        .values_list('product__vendor__store__country', flat=True)
    )
    if order.shipping_country == 'US':
        if 'BD' in vendor_countries and 'US' in vendor_countries:
            fulfillment_route = 'BD & USA Sellers -> BD Steadfast -> BD Warehouse -> USA Warehouse -> USA Courier -> Customer'
        elif 'BD' in vendor_countries:
            fulfillment_route = 'BD Seller -> BD Steadfast -> BD Admin Warehouse -> USA Warehouse -> USA Courier -> Customer'
        else:
            fulfillment_route = 'USA Seller -> USA Admin Warehouse -> USA Courier -> Customer'
    else:
        fulfillment_route = 'Seller -> Admin Warehouse -> Local Courier -> Customer'
    return {
        'tracking_steps': tracking_steps,
        'current_stage': current_stage,
        'is_cancelled': order.status == Order.StatusChoice.CANCELLED,
        'is_returned': order.status == Order.StatusChoice.RETURNED,
        'fulfillment_route': fulfillment_route,
        'step1_done': current_stage >= 0,
        'step2_done': current_stage >= 1,
        'step3_done': current_stage >= 2,
        'step4_done': current_stage >= 3,
        'step5_done': current_stage >= 4,
        'step6_done': current_stage >= 5,
        'step7_done': current_stage >= 6,
        'step8_done': current_stage >= 7,
    }


def get_order_tracking_timeline(order):
    """Build the full customer journey and annotate progress from the order/event log."""
    stage = OrderTrackingEvent.Stage
    vendor_countries = set(order.items.filter(product__vendor__store__isnull=False).values_list(
        'product__vendor__store__country', flat=True
    ))
    is_bd_to_usa = order.shipping_country == 'US' and 'BD' in vendor_countries

    if is_bd_to_usa:
        status_steps = [
            ('pending', 'Order Placed', 'Order received'),
            ('confirmed', 'Admin Confirmed', 'Order verified by admin'),
            ('processing', 'Sent to BD Seller', 'Assigned to Bangladesh seller'),
            ('packaging', 'Seller Packaging', 'BD seller prepares products'),
        ]
        event_codes = [
            stage.STEADFAST_PICKUP_REQUESTED,
            stage.BD_WAREHOUSE_RECEIVED,
            stage.INTERNATIONAL_DISPATCHED,
            stage.USA_WAREHOUSE_RECEIVED,
            stage.USA_COURIER_PICKUP,
            stage.OUT_FOR_DELIVERY,
        ]
    else:
        status_steps = [
            ('pending', 'Order Placed', 'Order received'),
            ('confirmed', 'Admin Confirmed', 'Order verified by admin'),
            ('processing', 'Sent to USA Seller', 'Assigned to USA seller'),
            ('packaging', 'Seller Packaging', 'USA seller prepares products'),
            ('ready_for_admin', 'Sent to USA Warehouse', 'Dispatched to USA admin warehouse'),
        ]
        event_codes = [
            stage.USA_WAREHOUSE_RECEIVED,
            stage.USA_COURIER_PICKUP,
            stage.OUT_FOR_DELIVERY,
        ]

    event_labels = dict(stage.choices)
    steps = [
        {'key': code, 'label': label, 'sub': sub, 'kind': 'status', 'code': code}
        for code, label, sub in status_steps
    ]
    steps.extend(
        {'key': code, 'label': event_labels[code], 'sub': 'Update pending', 'kind': 'event', 'code': code}
        for code in event_codes
    )
    steps.append({'key': 'delivered', 'label': 'Delivered', 'sub': 'Package received', 'kind': 'status', 'code': 'delivered'})

    status_order = ['pending', 'confirmed', 'processing', 'packaging', 'ready_for_admin', 'pickup', 'shipped', 'delivered']
    current_index = status_order.index(order.status) if order.status in status_order else -1
    events = list(order.tracking_events.all())
    latest_events = {event.stage: event for event in events}
    event_set = set(latest_events)
    for step in steps:
        if step['kind'] == 'status':
            status_index = status_order.index(step['code'])
            step['done'] = status_index <= current_index or (step['code'] == 'shipped' and order.status == 'delivered')
        else:
            step['done'] = (
                step['code'] in event_set
                or order.status == Order.StatusChoice.DELIVERED
                or (step['code'] == OrderTrackingEvent.Stage.OUT_FOR_DELIVERY
                    and order.status == Order.StatusChoice.SHIPPED)
            )
        if step['kind'] == 'event':
            event = latest_events.get(step['code'])
            if event:
                step['sub'] = event.location or event.created_at.strftime('%d %b, %I:%M %p')
            elif step['done']:
                step['sub'] = 'Out for delivery' if step['code'] == stage.OUT_FOR_DELIVERY else 'Completed'
    first_incomplete = next((i for i, item in enumerate(steps) if not item['done']), None)
    for i, step in enumerate(steps):
        step['active'] = i == first_incomplete
    return steps


def get_customer_visible_tracking_steps(order, tracking_settings=None):
    tracking_settings = tracking_settings or OrderTrackingSettings.get_solo()
    visible_steps = []
    for step in get_order_tracking_timeline(order):
        if step['kind'] == 'status' and step['code'] in tracking_settings.visible_order_statuses or step['kind'] == 'event' and step['code'] in tracking_settings.visible_event_stages:
            visible_steps.append(step)
    return visible_steps


# Customer-facing order detail only shows clean, customer-friendly event stages.
CUSTOMER_FRIENDLY_EVENT_STAGES = {
    OrderTrackingEvent.Stage.ORDER_STATUS,
    OrderTrackingEvent.Stage.USA_COURIER_PICKUP,
    OrderTrackingEvent.Stage.OUT_FOR_DELIVERY,
    OrderTrackingEvent.Stage.DELIVERED,
    OrderTrackingEvent.Stage.CUSTOM,
}


def get_customer_five_step_tracking(order):
    """Return the clean 5-step USA customer tracking progress."""
    status = order.status
    done_statuses = ['pending', 'confirmed', 'processing', 'packaging', 'ready_for_admin', 'pickup', 'shipped', 'delivered']
    index = done_statuses.index(status) if status in done_statuses else -1
    delivered = status == Order.StatusChoice.DELIVERED
    steps = [
        {'key': 'placed', 'label': 'Order Placed', 'done': index >= 0,
         'sub': order.created_at.strftime('%d %b, %I:%M %p') if order.created_at else 'Order received'},
        {'key': 'confirmed', 'label': 'Confirmed', 'done': index >= 1,
         'sub': 'Order confirmed'},
        {'key': 'shipped', 'label': 'Shipped', 'done': index >= 5,
         'sub': 'Package shipped'},
        {'key': 'out_for_delivery', 'label': 'Out for Delivery', 'done': index >= 6 or delivered,
         'sub': 'On the way to you'},
        {'key': 'delivered', 'label': 'Delivered', 'done': delivered,
         'sub': 'Package received'},
    ]
    first_incomplete = next((i for i, step in enumerate(steps) if not step['done']), None)
    for i, step in enumerate(steps):
        step['active'] = i == first_incomplete
        step['kind'] = 'status'
    return steps


# Vendor-facing tracking visibility by vendor country.
USA_VENDOR_HIDDEN_EVENT_STAGES = {
    OrderTrackingEvent.Stage.BD_VENDOR_PREPARING,
    OrderTrackingEvent.Stage.BD_VENDOR_PACKED,
    OrderTrackingEvent.Stage.BD_WAREHOUSE_RECEIVED,
    OrderTrackingEvent.Stage.QC_COMPLETED,
    OrderTrackingEvent.Stage.QC_DAMAGED,
    OrderTrackingEvent.Stage.STEADFAST_PICKUP_REQUESTED,
    OrderTrackingEvent.Stage.STEADFAST_PICKED_UP,
    OrderTrackingEvent.Stage.INTERNATIONAL_MANIFESTED,
    OrderTrackingEvent.Stage.INTERNATIONAL_DISPATCHED,
    OrderTrackingEvent.Stage.INTERNATIONAL_IN_TRANSIT,
    OrderTrackingEvent.Stage.CUSTOMS_CLEARANCE,
}
BD_VENDOR_HIDDEN_EVENT_STAGES = {
    OrderTrackingEvent.Stage.USA_VENDOR_PREPARING,
    OrderTrackingEvent.Stage.USA_VENDOR_PACKED,
    OrderTrackingEvent.Stage.USA_WAREHOUSE_RECEIVED,
    OrderTrackingEvent.Stage.USA_COURIER_PICKUP,
    OrderTrackingEvent.Stage.OUT_FOR_DELIVERY,
    OrderTrackingEvent.Stage.DELIVERED,
    OrderTrackingEvent.Stage.ARRIVED_USA,
    OrderTrackingEvent.Stage.CUSTOMS_CLEARANCE,
    OrderTrackingEvent.Stage.INTERNATIONAL_IN_TRANSIT,
    OrderTrackingEvent.Stage.INTERNATIONAL_DISPATCHED,
    OrderTrackingEvent.Stage.INTERNATIONAL_MANIFESTED,
    OrderTrackingEvent.Stage.COURIER_STATUS,
}


def get_vendor_tracking_steps(order, role):
    """Return role-based tracking steps for a vendor (USA vendor vs BD vendor)."""
    status = order.status
    order_flow = ['pending', 'confirmed', 'processing', 'packaging', 'ready_for_admin', 'pickup', 'shipped', 'delivered']
    index = order_flow.index(status) if status in order_flow else -1
    event_stages = set(order.tracking_events.values_list('stage', flat=True))

    if role == Account.Role.USA_VENDOR:
        steps = [
            {'key': 'placed', 'label': 'Order Placed', 'sub': 'Order received', 'done': index >= 0},
            {'key': 'confirmed', 'label': 'Confirmed', 'sub': 'Order confirmed', 'done': index >= 1},
            {'key': 'packaging', 'label': 'Seller Packaging', 'sub': 'Preparing your items',
             'done': index >= 3 or bool(event_stages & {OrderTrackingEvent.Stage.USA_VENDOR_PREPARING, OrderTrackingEvent.Stage.USA_VENDOR_PACKED})},
            {'key': 'shipped', 'label': 'Shipped', 'sub': 'Handed to delivery', 'done': index >= 5 or OrderTrackingEvent.Stage.USA_COURIER_PICKUP in event_stages},
            {'key': 'delivered', 'label': 'Delivered', 'sub': 'Order delivered', 'done': index >= 7},
        ]
    elif role == Account.Role.BD_VENDOR:
        picked_up = index >= 4 or bool(event_stages & {
            OrderTrackingEvent.Stage.BD_WAREHOUSE_RECEIVED,
            OrderTrackingEvent.Stage.STEADFAST_PICKUP_REQUESTED,
            OrderTrackingEvent.Stage.STEADFAST_PICKED_UP,
        })
        steps = [
            {'key': 'placed', 'label': 'Order Placed', 'sub': 'Order received', 'done': index >= 0},
            {'key': 'confirmed', 'label': 'Confirmed', 'sub': 'Order confirmed', 'done': index >= 1},
            {'key': 'packaging', 'label': 'Seller Packaging', 'sub': 'Seller prepares products',
             'done': index >= 3 or bool(event_stages & {OrderTrackingEvent.Stage.BD_VENDOR_PREPARING, OrderTrackingEvent.Stage.BD_VENDOR_PACKED})},
            {'key': 'picked_up', 'label': 'Picked Up / Sent to Warehouse', 'sub': 'Handed to courier or warehouse', 'done': picked_up},
        ]
    else:
        steps = [
            {'key': 'placed', 'label': 'Order Placed', 'sub': 'Order received', 'done': index >= 0},
            {'key': 'confirmed', 'label': 'Confirmed', 'sub': 'Order confirmed', 'done': index >= 1},
            {'key': 'packaging', 'label': 'Seller Packaging', 'sub': 'Seller prepares products', 'done': index >= 3},
            {'key': 'shipped', 'label': 'Shipped', 'sub': 'Package shipped', 'done': index >= 5},
            {'key': 'delivered', 'label': 'Delivered', 'sub': 'Package received', 'done': index >= 7},
        ]
    first_incomplete = next((i for i, step in enumerate(steps) if not step['done']), None)
    for i, step in enumerate(steps):
        step['active'] = i == first_incomplete
    return steps


DEFAULT_USA_ZONE_RATES = {
    'A': {
        'label': 'Zone A (Nearby)',
        'states': 'NY, NJ, CT, PA, MA, RI, VT, NH, ME, DE, MD, VA',
        'under_1lb': '5.50',
        'up_to_3lb': '8.00',
        'over_3lb': '11.00',
        'tax_rate': '0.00',
        'eta': '1-3 days',
    },
    'B': {
        'label': 'Zone B (Mid)',
        'states': 'NC, SC, GA, FL, OH, MI, IL, TX, TN, MN, CO',
        'under_1lb': '6.50',
        'up_to_3lb': '10.50',
        'over_3lb': '16.00',
        'tax_rate': '0.00',
        'eta': '2-4 days',
    },
    'C': {
        'label': 'Zone C (Far / Other States)',
        'states': 'CA, WA, OR, NV, AZ, AK, HI, PR',
        'under_1lb': '7.50',
        'up_to_3lb': '13.50',
        'over_3lb': '22.00',
        'tax_rate': '0.00',
        'eta': '4-6 days',
    },
}


def _usa_zone_rates_file():
    import os

    from django.conf import settings
    os.makedirs(settings.MEDIA_ROOT, exist_ok=True)
    return os.path.join(settings.MEDIA_ROOT, 'usa_zone_rates.json')


def get_usa_zone_rates():
    import copy
    import json
    import os
    rates = copy.deepcopy(DEFAULT_USA_ZONE_RATES)
    rates['state_taxes'] = {}
    path = _usa_zone_rates_file()
    if os.path.exists(path):
        try:
            with open(path, 'r', encoding='utf-8') as f:
                saved = json.load(f)
            for k in ('A', 'B', 'C'):
                if isinstance(saved.get(k), dict):
                    rates[k].update(saved[k])
                    rates[k].setdefault('tax_rate', '0.00')
            if isinstance(saved.get('state_taxes'), dict):
                rates['state_taxes'] = {
                    str(st).strip().upper(): str(val)
                    for st, val in saved['state_taxes'].items()
                    if str(st).strip()
                }
        except Exception:
            pass
    return rates


def save_usa_zone_rates(rates):
    import json
    path = _usa_zone_rates_file()
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(rates, f, indent=2)


def usa_zone_code_for_state(us_state, rates=None):
    """Return the USA zone code (A/B/C) for a US state, or '' when no state is given."""
    st = (us_state or '').strip().upper()
    if not st:
        return ''
    rates = rates or get_usa_zone_rates()
    zone_a_states = {x.strip().upper() for x in rates['A']['states'].split(',') if x.strip()}
    zone_b_states = {x.strip().upper() for x in rates['B']['states'].split(',') if x.strip()}
    if st in zone_a_states:
        return 'A'
    if st in zone_b_states:
        return 'B'
    return 'C'


def get_usa_zone_tax_rate(us_state):
    """Return the configured tax rate (%) for a US state (state override first, else zone default)."""
    st = (us_state or '').strip().upper()
    if not st:
        return Decimal('0.00')
    rates = get_usa_zone_rates()
    state_override = rates.get('state_taxes', {}).get(st)
    if state_override is not None and str(state_override).strip() != '':
        try:
            rate = Decimal(str(state_override))
            return max(Decimal('0.00'), rate).quantize(Decimal('0.01'))
        except Exception:
            pass
    zone_code = usa_zone_code_for_state(st, rates)
    if not zone_code:
        return Decimal('0.00')
    try:
        rate = Decimal(str(rates[zone_code].get('tax_rate', '0.00') or '0.00'))
    except Exception:
        rate = Decimal('0.00')
    return max(Decimal('0.00'), rate).quantize(Decimal('0.01'))


def calculate_usa_zone_shipping_usd(us_state, total_lbs):
    """Return (zone_code, zone_label, eta, charge_usd) from NY Warehouse to customer's US State."""
    st = (us_state or '').strip().upper()
    if not st:
        return ('', 'Select USA State', '', Decimal('0.00'))

    rates = get_usa_zone_rates()
    zone_code = usa_zone_code_for_state(st, rates)
    if not zone_code:
        return ('', 'Select USA State', '', Decimal('0.00'))

    cfg = rates[zone_code]
    lbs = Decimal(str(total_lbs or '0'))
    if lbs < Decimal('1.00'):
        rate = Decimal(str(cfg['under_1lb']))
    elif lbs <= Decimal('3.00'):
        rate = Decimal(str(cfg['up_to_3lb']))
    else:
        rate = Decimal(str(cfg['over_3lb']))

    eta = cfg.get('eta', '')
    return (zone_code, f"{cfg['label']} · {eta}", eta, rate.quantize(Decimal('0.01')))


def calculate_cart_totals(cart, delivery_zone='inside', coupon_code=None, items_override=None, us_state=''):
    """
    à§¨ à¦¸à§à¦¤à¦°à§‡à¦° à¦«à§à¦°à¦¿ à¦¡à§‡à¦²à¦¿à¦­à¦¾à¦°à¦¿ (à¦ªà§à¦°à§‹à¦¡à¦¾à¦•à§à¦Ÿ-à¦²à§‡à¦­à§‡à¦² à¦à¦¬à¦‚ à¦¸à§‡à¦²à¦¾à¦°-à¦²à§‡à¦­à§‡à¦²)
    à¦à¦¬à¦‚ à¦•à§à¦ªà¦¨ à¦¡à¦¿à¦¸à¦•à¦¾à¦‰à¦¨à§à¦Ÿ à¦¹à¦¿à¦¸à¦¾à¦¬ à¦•à¦°à¦¾à¦° à¦•à§‡à¦¨à§à¦¦à§à¦°à§€à§Ÿ à¦«à¦¾à¦‚à¦¶à¦¨à¥¤
    """
    items = (
        list(items_override)
        if items_override is not None
        else list(cart.items.select_related('product', 'product__vendor', 'product__vendor__store', 'variant').all())
    )
    subtotal = sum(item.total_price for item in items)

    # à¦¸à§‡à¦²à¦¾à¦° à¦…à¦¨à§à¦¯à¦¾à§Ÿà§€ à¦†à¦‡à¦Ÿà§‡à¦® à¦—à§à¦°à§à¦ª à¦•à¦°à¦¾
    seller_items = {}
    for item in items:
        seller = item.product.vendor
        seller_id = seller.id if seller else None
        if seller_id not in seller_items:
            seller_items[seller_id] = {
                'seller': seller,
                'items': [],
                'seller_subtotal': Decimal('0.00'),
            }
        seller_items[seller_id]['items'].append(item)
        seller_items[seller_id]['seller_subtotal'] += item.total_price

    total_delivery_charge = Decimal('0.00')
    free_delivery_messages = []
    for s_data in seller_items.values():
        # Bangladesh delivery charges are handled through courier pickup;
        # legacy per-product/store Dhaka fees are no longer applied.
        s_data['delivery_fee'] = Decimal('0.00')
        s_data['is_free'] = True

    if not items:
        total_delivery_charge = Decimal('0.00')

    # à¦¶à¦¿à¦ªà¦¿à¦‚ à¦“à¦œà¦¨ à¦“ à¦•à¦¾à¦°à§à¦Ÿà¦¨à§‡à¦° à¦®à¦¾à¦ª à¦¹à¦¿à¦¸à¦¾à¦¬ (Actual Weight vs Volumetric Weight)
    total_actual_weight_kg = Decimal('0.000')
    total_volumetric_weight_kg = Decimal('0.000')
    carton_parts = []
    for item in items:
        prod = item.product
        var = item.variant
        qty = Decimal(str(item.quantity or 1))
        if var and var.actual_weight is not None:
            unit_actual = var.actual_weight_kg
        else:
            unit_actual = prod.actual_weight_kg
        if var and var.carton_length and var.carton_width and var.carton_height:
            unit_vol = var.volumetric_weight_kg
            carton_parts.append(f"{var.carton_length}x{var.carton_width}x{var.carton_height} {prod.dimension_unit} (x{item.quantity})")
        elif prod.carton_length and prod.carton_width and prod.carton_height:
            unit_vol = prod.volumetric_weight_kg
            carton_parts.append(f"{prod.carton_length}x{prod.carton_width}x{prod.carton_height} {prod.dimension_unit} (x{item.quantity})")
        else:
            unit_vol = Decimal('0.000')
        if unit_actual <= 0 and hasattr(prod, 'effective_weight_kg'):
            unit_actual = prod.effective_weight_kg
        total_actual_weight_kg += (unit_actual * qty)
        total_volumetric_weight_kg += (unit_vol * qty)

    total_actual_weight_kg = total_actual_weight_kg.quantize(Decimal('0.001'))
    total_volumetric_weight_kg = total_volumetric_weight_kg.quantize(Decimal('0.001'))
    total_chargeable_weight_kg = max(total_actual_weight_kg, total_volumetric_weight_kg)
    total_weight_lbs = (total_chargeable_weight_kg * Decimal('2.20462')).quantize(Decimal('0.01'))
    carton_summary = ", ".join(carton_parts[:6])[:255]

    weight_surcharge = Decimal('0.00')
    d_settings = DeliverySettings.objects.first()
    bdt_per_usd = (d_settings.bdt_per_usd_rate if d_settings and d_settings.bdt_per_usd_rate else Decimal('120.00'))

    bd_to_usa_shipping_usd = Decimal('0.00')
    usa_zone_shipping_usd = Decimal('0.00')
    usa_zone_label = 'Select USA State'
    total_delivery_usd = Decimal('0.00')
    shipping_plan_labels = []
    has_chargeable_item = False

    if items:
        for item in items:
            prod = item.product
            if getattr(prod, 'is_free_delivery', False):
                continue
            has_chargeable_item = True

            vendor_obj = getattr(prod, 'vendor', None)
            vendor_store = getattr(vendor_obj, 'store', None) if vendor_obj else None
            is_usa_vendor = (
                getattr(vendor_obj, 'role', '') == 'USA_VENDOR'
                or (vendor_store and getattr(vendor_store, 'country', '') == 'US')
            )

            # BD-to-USA shipping is already merged into each item's product price.
            # Only the USA local delivery charge is shown separately at checkout.
            if not is_usa_vendor:
                if "USA Delivery" not in shipping_plan_labels:
                    shipping_plan_labels.append("USA Delivery")
            else:
                if "USA Domestic" not in shipping_plan_labels:
                    shipping_plan_labels.append("USA Domestic")

        bd_to_usa_shipping_usd = Decimal('0.00')
        if has_chargeable_item and (us_state or '').strip():
            _, usa_zone_label, _, usa_zone_shipping_usd = calculate_usa_zone_shipping_usd(us_state, total_weight_lbs)
        elif has_chargeable_item and not (us_state or '').strip():
            # Fallback when no US state selected yet (e.g. cart page)
            usa_zone_shipping_usd = Decimal('0.00')

        total_delivery_usd = usa_zone_shipping_usd.quantize(Decimal('0.01'))
        total_delivery_charge = (total_delivery_usd * bdt_per_usd).quantize(Decimal('0.01'))

    shipping_label = ", ".join(shipping_plan_labels) if shipping_plan_labels else "Standard Shipping"
    # à¦•à§à¦ªà¦¨ à¦¡à¦¿à¦¸à¦•à¦¾à¦‰à¦¨à§à¦Ÿ à¦¹à¦¿à¦¸à¦¾à¦¬
    discount_amount = Decimal('0.00')
    coupon_obj = None
    coupon_message = ''
    coupon_valid = False

    if coupon_code:
        coupon_code = coupon_code.strip().upper()
        try:
            coupon = Coupon.objects.get(code=coupon_code)
            is_valid, msg = coupon.is_valid()
            if is_valid:
                if coupon.seller:
                    seller_group = seller_items.get(coupon.seller.id)
                    if not seller_group:
                        coupon_message = f"Coupon '{coupon.code}' is only valid for products from seller {coupon.seller.username}."
                    elif seller_group['seller_subtotal'] < coupon.min_purchase_amount:
                        needed = coupon.min_purchase_amount - seller_group['seller_subtotal']
                        coupon_message = f"Minimum purchase of ৳{coupon.min_purchase_amount} from seller {coupon.seller.username} is required (add ৳{needed:,.2f} more)."
                    else:
                        discount_amount = coupon.calculate_discount(seller_group['seller_subtotal'])
                        coupon_obj = coupon
                        coupon_valid = True
                        coupon_message = f"Coupon applied! You saved ৳{discount_amount:,.2f} on products from seller {coupon.seller.username}."
                else:
                    if subtotal < coupon.min_purchase_amount:
                        needed = coupon.min_purchase_amount - subtotal
                        coupon_message = f"Minimum order of ৳{coupon.min_purchase_amount} is required for this coupon (add ৳{needed:,.2f} more)."
                    else:
                        discount_amount = coupon.calculate_discount(subtotal)
                        coupon_obj = coupon
                        coupon_valid = True
                        coupon_message = f"Coupon applied! You saved ৳{discount_amount:,.2f}."
            else:
                coupon_message = msg
        except Coupon.DoesNotExist:
            coupon_message = "Invalid coupon code."

    # USA Location / State-based tax (configured per USA Zone in Admin -> USA Zone Shipping Rates)
    usa_tax_rate = Decimal('0.00')
    if (us_state or '').strip() and items:
        usa_tax_rate = get_usa_zone_tax_rate(us_state)
    subtotal_usd = (subtotal / bdt_per_usd).quantize(Decimal('0.01')) if bdt_per_usd > 0 else Decimal('0.00')
    tax_amount_usd = (subtotal_usd * usa_tax_rate / Decimal(100)).quantize(Decimal('0.01'))
    tax_amount = (tax_amount_usd * bdt_per_usd).quantize(Decimal('0.01')) if bdt_per_usd > 0 else Decimal('0.00')

    grand_total = max(Decimal('0.00'), subtotal + total_delivery_charge + tax_amount - discount_amount)

    # à¦ªà¦£à§à¦¯à§‡à¦° à¦°à§‡à¦—à§à¦²à¦¾à¦° à¦®à§‚à¦²à§à¦¯ à¦“ à¦®à§‹à¦Ÿ à¦¸à§‡à¦­à¦¿à¦‚à¦¸ à¦¹à¦¿à¦¸à¦¾à¦¬ (à¦ªà§à¦°à§‹à¦¡à¦¾à¦•à§à¦Ÿ à¦›à¦¾à§œ + à¦•à§à¦ªà¦¨ à¦›à¦¾à§œ)
    total_regular_amount = sum(
        ((item.unit_old_price or item.unit_price) * item.quantity)
        for item in items
    )
    total_item_savings = sum(item.total_discount_amount for item in items)
    total_savings = total_item_savings + discount_amount
    total_savings_percent = 0
    if total_regular_amount > 0 and total_savings > 0:
        total_savings_percent = int(round((total_savings / total_regular_amount) * 100))

    delivery_charge_usd = (total_delivery_charge / bdt_per_usd).quantize(Decimal('0.01')) if bdt_per_usd > 0 else Decimal('0.00')
    discount_amount_usd = (discount_amount / bdt_per_usd).quantize(Decimal('0.01')) if bdt_per_usd > 0 else Decimal('0.00')
    total_savings_usd = (total_savings / bdt_per_usd).quantize(Decimal('0.01')) if bdt_per_usd > 0 else Decimal('0.00')
    grand_total_usd = (grand_total / bdt_per_usd).quantize(Decimal('0.01')) if bdt_per_usd > 0 else Decimal('0.00')

    return {
        'items': items,
        'subtotal': subtotal,
        'subtotal_usd': subtotal_usd,
        'delivery_charge': total_delivery_charge,
        'delivery_charge_usd': delivery_charge_usd,
        'shipping_label': shipping_label,
        'weight_surcharge': weight_surcharge,
        'total_actual_weight_kg': total_actual_weight_kg,
        'total_volumetric_weight_kg': total_volumetric_weight_kg,
        'total_chargeable_weight_kg': total_chargeable_weight_kg,
        'total_weight_lbs': total_weight_lbs,
        'bd_to_usa_shipping_usd': bd_to_usa_shipping_usd,
        'usa_zone_shipping_usd': usa_zone_shipping_usd,
        'usa_zone_label': usa_zone_label,
        'carton_summary': carton_summary,
        'bdt_per_usd_rate': bdt_per_usd,
        'discount_amount_usd': discount_amount_usd,
        'total_savings_usd': total_savings_usd,
        'usa_tax_rate': usa_tax_rate,
        'tax_amount': tax_amount,
        'tax_amount_usd': tax_amount_usd,
        'grand_total_usd': grand_total_usd,
        'is_free_delivery': total_delivery_charge == 0 and len(items) > 0,
        'free_delivery_messages': free_delivery_messages,
        'discount_amount': discount_amount,
        'coupon': coupon_obj,
        'coupon_code': coupon_code if coupon_valid else None,
        'coupon_message': coupon_message,
        'coupon_valid': coupon_valid,
        'grand_total': grand_total,
        'total_regular_amount': total_regular_amount,
        'total_item_savings': total_item_savings,
        'total_savings': total_savings,
        'total_savings_percent': total_savings_percent,
    }


def cart_view(request):
    cart = get_or_create_cart(request)
    location = get_delivery_location(request)
    delivery_zone = delivery_zone_for_district(location.get('district'))
    coupon_code = request.session.get('applied_coupon_code')
    totals = calculate_cart_totals(cart, delivery_zone=delivery_zone, coupon_code=coupon_code)

    context = get_frontend_layout_context(request)
    context['cart'] = cart
    context['totals'] = totals
    context['delivery_location'] = location
    context['delivery_zone'] = delivery_zone
    context['applied_coupon_code'] = coupon_code if totals['coupon_valid'] else None
    return render(request, 'orders/cart.html', context)


@require_GET
def cart_drawer_api(request):
    cart = get_or_create_cart(request)
    items = cart.items.select_related('product', 'variant').all()
    from django.urls import reverse
    item_data = [
        {
            'id': item.pk,
            'title': item.product.title,
            'image': item.display_image_url,
            'url': item.product.get_absolute_url(),
            'quantity': item.quantity,
            'unit_price': str(item.unit_price),
            'unit_price_usd': f'{item.unit_price_usd:.2f}',
            'total_price_usd': f'{item.total_price_usd:.2f}',
            'update_url': reverse('update_cart_quantity', args=[item.pk]),
            'remove_url': reverse('remove_from_cart', args=[item.pk]),
        }
        for item in items
    ]
    return JsonResponse({
        'status': 'success',
        'cart_count': sum(item['quantity'] for item in item_data),
        'items': item_data,
        'subtotal': str(sum((item.total_price for item in items), Decimal('0.00'))),
        'subtotal_usd': f'{sum(item.total_price_usd for item in items):.2f}',
    })


def add_to_cart(request, product_id):
    product = get_object_or_404(Product, pk=product_id, is_active=True)
    cart = get_or_create_cart(request)
    is_ajax = (
        request.headers.get('x-requested-with') == 'XMLHttpRequest'
        or 'application/json' in request.headers.get('Accept', '')
    )

    qty = 1
    if request.method == 'POST':
        try:
            qty = max(1, int(request.POST.get('quantity', 1)))
        except (ValueError, TypeError):
            qty = 1

    # à¦­à§à¦¯à¦¾à¦°à¦¿à¦¯à¦¼à§‡à¦¨à§à¦Ÿ à¦¨à¦¿à¦°à§à¦£à¦¯à¦¼ (Color / Size)
    variant_id = (
        request.POST.get('selected_variant_id')
        or request.POST.get('variant_id')
        or request.GET.get('selected_variant_id')
        or request.GET.get('variant_id')
    )
    variant = None
    if variant_id:
        try:
            variant = product.variants.select_related('size').get(pk=int(variant_id))
        except (ProductVariant.DoesNotExist, ValueError, TypeError):
            variant = None

    if not variant and product.variants.exists():
        variant = product.variants.select_related('size').first()

    # à¦¸à§à¦Ÿà¦• à¦šà§‡à¦•: à¦­à§à¦¯à¦¾à¦°à¦¿à¦¯à¦¼à§‡à¦¨à§à¦Ÿ à¦¸à§à¦Ÿà¦• à¦…à¦—à§à¦°à¦¾à¦§à¦¿à¦•à¦¾à¦° à¦ªà¦¾à¦¬à§‡
    effective_stock = variant.stock if (variant and variant.stock is not None) else product.stock_qty
    is_in_stock = (variant.stock is None or variant.stock > 0) if variant else product.is_in_stock

    if not is_in_stock or (effective_stock is not None and effective_stock < 1):
        if is_ajax:
            return JsonResponse({'success': False, 'message': 'This product/variant is currently out of stock.'}, status=400)
        messages.error(request, "This product/variant is currently out of stock.")
        return redirect(request.META.get('HTTP_REFERER') or reverse('public_product_list'))
    if effective_stock is not None and qty > effective_stock:
        if is_ajax:
            return JsonResponse({'success': False, 'message': f'Only {effective_stock} unit(s) of this product are in stock.'}, status=400)
        messages.error(request, f"Only {effective_stock} unit(s) of this product are in stock.")
        return redirect(request.META.get('HTTP_REFERER') or reverse('public_product_list'))

    selected_size = (
        request.POST.get('selected_size')
        or request.GET.get('selected_size')
        or (variant.size.name if (variant and variant.size) else '')
        or (variant.get_sizes_display().split(',')[0].strip() if (variant and variant.get_sizes_display()) else '')
    )
    selected_color = (
        request.POST.get('selected_color')
        or request.GET.get('selected_color')
        or (variant.color_name if variant else '')
    )

    custom_measurements = None
    post_or_get = request.POST if request.method == 'POST' else request.GET
    wants_tailor = bool(
        (post_or_get.get('custom_measurements') or '').strip()
        or post_or_get.get('use_tailor') == '1'
        or any((post_or_get.get(k) or '').strip() for k in post_or_get.keys() if k.startswith('measurement_'))
    )
    if product.has_custom_measurement and wants_tailor:
        custom_measurements, measurement_error = parse_custom_measurements(post_or_get)
        if measurement_error:
            if is_ajax:
                return JsonResponse({'success': False, 'message': measurement_error}, status=400)
            messages.error(request, measurement_error)
            return redirect(request.META.get('HTTP_REFERER') or product.get_absolute_url())

    with transaction.atomic():
        if product.has_custom_measurement:
            cart_item = None
            existing_items = CartItem.objects.filter(
                cart=cart,
                product=product,
                variant=variant,
                size_name=selected_size,
            )
            for candidate in existing_items:
                if candidate.custom_measurements == custom_measurements:
                    cart_item = candidate
                    break
            if cart_item is None:
                cart_item = CartItem.objects.create(
                    cart=cart,
                    product=product,
                    variant=variant,
                    size_name=selected_size,
                    quantity=qty,
                    color_name=selected_color or (variant.color_name if variant else ''),
                    color_code=variant.color_code if variant else '',
                    custom_measurements=custom_measurements,
                )
                created = True
            else:
                created = False
        else:
            cart_item, created = CartItem.objects.get_or_create(
                cart=cart,
                product=product,
                variant=variant,
                size_name=selected_size,
                custom_measurements=None,
                defaults={
                    'quantity': qty,
                    'color_name': selected_color or (variant.color_name if variant else ''),
                    'color_code': variant.color_code if variant else '',
                    'size_name': selected_size,
                }
            )
        if not created:
            new_quantity = cart_item.quantity + qty
            if effective_stock is not None:
                new_quantity = min(new_quantity, effective_stock)
            CartItem.objects.filter(pk=cart_item.pk).update(quantity=new_quantity)

        total_cart_qty = CartItem.objects.filter(cart=cart).aggregate(total=Sum('quantity'))['total'] or 0

    cart_url = reverse('cart')

    if is_ajax:
        return JsonResponse({
            'success': True,
            'message': f'{product.title} added to cart.',
            'product_title': product.title,
            'cart_count': total_cart_qty,
            'cart_url': cart_url,
        })

    # à¦•à¦¾à¦°à§à¦Ÿ à¦ªà§‡à¦œà§‡à¦° à¦¸à¦ à¦¿à¦• à¦²à¦¿à¦‚à¦•à§‡à¦° à¦œà¦¨à§à¦¯ 'cart' à¦¨à§‡à¦® à¦¬à§à¦¯à¦¬à¦¹à¦¾à¦° à¦•à¦°à¦¾ à¦¹à§Ÿà§‡à¦›à§‡ (à¦†à¦ªà¦¨à¦¾à¦° urls.py à¦…à¦¨à§à¦¯à¦¾à§Ÿà§€ à¦¨à¦¾à¦® à¦®à¦¿à¦²à¦¬à§‡)
    success_msg = mark_safe(f'{product.title} added to cart. <a href="{cart_url}" class="btn btn-sm btn-outline-success ms-3 fw-bold px-3 py-1">View Cart</a>')
    messages.success(request, success_msg)

    next_url = request.POST.get('next') or request.GET.get('next') or request.META.get('HTTP_REFERER') or reverse_lazy('cart')
    return redirect(next_url)


def remove_from_cart(request, item_id):
    cart_item = get_object_or_404(CartItem, pk=item_id, cart=get_or_create_cart(request))
    cart = get_or_create_cart(request)
    cart_item = get_object_or_404(CartItem, pk=item_id, cart=cart)
    cart_item.delete()
    if request.headers.get('x-requested-with') == 'XMLHttpRequest':
        remaining = cart.items.count()
        return JsonResponse({'status': 'success', 'remaining': remaining})
    messages.success(request, "Item removed from cart.")
    if request.GET.get('next') == 'checkout' and cart.items.exists():
        return redirect('checkout')
    return redirect('cart')


def update_cart_quantity(request, item_id):
    if request.method != 'POST':
        return HttpResponse(status=405)
    cart = get_or_create_cart(request)
    cart_item = get_object_or_404(CartItem.objects.select_related('product', 'variant'), pk=item_id, cart=cart)
    action = request.POST.get('action')
    stock = cart_item.variant.stock if (cart_item.variant and cart_item.variant.stock is not None) else cart_item.product.stock_qty
    is_in_stock = (cart_item.variant.stock is None or cart_item.variant.stock > 0) if cart_item.variant else cart_item.product.is_in_stock

    if action == 'increase':
        if (stock is None or cart_item.quantity < stock) and is_in_stock:
            CartItem.objects.filter(pk=cart_item.pk).update(quantity=F('quantity') + 1)
        else:
            if request.headers.get('x-requested-with') == 'XMLHttpRequest':
                return JsonResponse({'status': 'error', 'message': 'You have reached the maximum available stock.'}, status=400)
            messages.error(request, "You have reached the maximum available stock.")
    elif action == 'decrease' and cart_item.quantity > 1:
        CartItem.objects.filter(pk=cart_item.pk).update(quantity=F('quantity') - 1)
    elif action == 'set':
        try:
            quantity = int(request.POST.get('quantity', '1'))
        except (TypeError, ValueError):
            quantity = 0
        if (
            quantity < 1
            or (stock is not None and quantity > stock)
            or not is_in_stock
        ):
            return JsonResponse({'status': 'error', 'message': 'The selected quantity is not available in stock.'}, status=400)
        CartItem.objects.filter(pk=cart_item.pk).update(quantity=quantity)

    if request.headers.get('x-requested-with') == 'XMLHttpRequest':
        cart_item.refresh_from_db()
        location = get_delivery_location(request)
        delivery_zone = delivery_zone_for_district(location.get('district'))
        totals = calculate_cart_totals(
            cart,
            delivery_zone=delivery_zone,
            coupon_code=request.session.get('applied_coupon_code'),
        )
        return JsonResponse({
            'status': 'success',
            'delivery_zone': delivery_zone,
            'subtotal': float(totals['subtotal']),
            'delivery_charge': float(totals['delivery_charge']),
            'discount_amount': float(totals['discount_amount']),
            'grand_total': float(totals['grand_total']),
            'total_savings': float(totals['total_savings']),
            'total_savings_percent': int(totals['total_savings_percent']),
            'item_total': float(cart_item.total_price),
            'item_savings': float(cart_item.total_discount_amount),
            'item_discount_percent': int(cart_item.discount_percent),
            'quantity': cart_item.quantity,
        })

    next_url = request.POST.get('next')
    if next_url == 'checkout':
        return redirect('checkout')
    return redirect('cart')


# def checkout_view(request):
#     cart = get_or_create_cart(request)
#     if not cart.items.exists():
#         messages.error(request, "Your cart is empty.")
#         return redirect('public_product_list')

#     if request.method == 'POST':
#         form = CheckoutForm(request.POST)
#         if form.is_valid():
#             create_account = form.cleaned_data.get('create_account')
#             user = request.user if request.user.is_authenticated else None

#             if create_account and not user:
#                 username = form.cleaned_data.get('username')
#                 password = form.cleaned_data.get('password1')
#                 if Account.objects.filter(username=username).exists():
#                     context = get_frontend_layout_context(request)
#                     context['cart'] = cart
#                     context['form'] = form
#                     messages.error(request, "Username already exists.")
#                     return render(request, 'orders/checkout.html', context)

#                 user = Account.objects.create_user(
#                     username=username,
#                     email=form.cleaned_data.get('email', ''),
#                     password=password,
#                     role=Account.Role.CUSTOMER,
#                     phone_number=form.cleaned_data.get('phone_number'),
#                 )

#             if not user:
#                 messages.error(request, "Please login or create an account to checkout.")
#                 return redirect('login')

#             order = Order.objects.create(
#                 user=user,
#                 shipping_address=form.cleaned_data.get('shipping_address'),
#                 phone_number=form.cleaned_data.get('phone_number'),
#                 email=form.cleaned_data.get('email') or user.email,
#             )

#             total = 0
#             for item in cart.items.all():
#                 OrderItem.objects.create(
#                     order=order,
#                     product=item.product,
#                     quantity=item.quantity,
#                     price=item.product.price,
#                 )
#                 total += item.total_price

#             order.total_amount = total
#             order.save()
#             cart.items.all().delete()
#             messages.success(request, f"Order {order.order_id} placed successfully!")
#             return redirect('customer_orders')
#     else:
#         initial = {}
#         if request.user.is_authenticated:
#             initial = {
#                 'email': request.user.email,
#                 'phone_number': request.user.phone_number,
#             }
#         form = CheckoutForm(initial=initial)
#         context = get_frontend_layout_context(request)
#         context['cart'] = cart
#         context['form'] = form

#     return render(request, 'orders/checkout.html', context)







def checkout_view(request):
    from apps.accounts.models import EmailVerificationOTP

    # Login is required to open the checkout page. Guests can still add to cart.
    if not request.user.is_authenticated:
        messages.info(request, "Please login to continue to checkout.")
        return redirect(f"{reverse('login')}?next={reverse('checkout')}")

    cart = get_or_create_cart(request)
    if not cart.items.exists():
        messages.error(request, "Your cart is empty.")
        return redirect('public_product_list')

    require_checkout_email_otp = not request.user.is_authenticated
    coupon_code = request.session.get('applied_coupon_code')

    if request.method == 'POST':
        form = CheckoutForm(request.POST)
        if require_checkout_email_otp:
            form.fields['email'].required = True
        if form.is_valid():
            selected_location = find_delivery_location(
                '',
                form.cleaned_data.get('district'),
                form.cleaned_data.get('thana'),
            )
            if selected_location:
                request.session['delivery_location'] = selected_location

            raw_phone = form.cleaned_data.get('phone_number')
            clean_11, _ = clean_bangladeshi_phone(raw_phone)
            user = request.user if request.user.is_authenticated else None
            pending_email_user = None
            new_email_otp_user = False

            # Guest checkout creates a pending account verified through email.
            if not user:
                full_name = form.cleaned_data.get('full_name', '').strip()
                email = form.cleaned_data.get('email', '').strip()

                with transaction.atomic():
                    existing_user = None
                    if clean_11:
                        existing_user = Account.objects.filter(phone_number=clean_11).first() or \
                                        Account.objects.filter(username=clean_11).first()

                    if (
                        existing_user
                        and not existing_user.is_active
                        and (existing_user.email or '').casefold() == email.casefold()
                        and EmailVerificationOTP.objects.filter(user=existing_user).exists()
                    ):
                        user = existing_user
                        pending_email_user = existing_user
                    elif existing_user or Account.objects.filter(email__iexact=email).exists():
                        # Do not silently sign in to or attach an existing account to a guest order.
                        user = None
                    else:
                        generated_password = get_random_string(10)
                        first_name = full_name.split(' ')[0] if full_name else ''
                        last_name = ' '.join(full_name.split(' ')[1:]) if len(full_name.split(' ')) > 1 else ''
                        username_base = clean_11 or re.sub(r'\D', '', raw_phone) or email.split('@')[0]
                        username = username_base[:140]
                        while Account.objects.filter(username__iexact=username).exists():
                            username = f"{username}-{get_random_string(8)}"

                        user = Account.objects.create_user(
                            username=username,
                            email=email,
                            password=generated_password,
                            role=Account.Role.CUSTOMER,
                            phone_number=clean_11 or raw_phone,
                            first_name=first_name,
                            last_name=last_name,
                            is_active=False,
                        )
                        pending_email_user = user
                        new_email_otp_user = True

                        # à¦¨à¦¤à§à¦¨ à¦‡à¦‰à¦œà¦¾à¦°à¦•à§‡ à¦°à§‡à¦œà¦¿à¦¸à§à¦Ÿà§à¦°à§‡à¦¶à¦¨ à¦à¦¸à¦à¦®à¦à¦¸ à¦ªà¦¾à¦ à¦¾à¦¨à§‹
                        try:
                            send_custom_sms(
                                clean_11 or raw_phone,
                                'reg',
                                {
                                    'name': full_name or clean_11 or raw_phone,
                                    'phone': clean_11 or raw_phone,
                                },
                            )
                        except Exception:
                            pass

                request.session.pop('checkout_otp_verified', None)
                request.session.pop('checkout_verified_phone', None)
                request.session.pop('checkout_phone', None)

            # à¦¡à§‡à¦²à¦¿à¦­à¦¾à¦°à¦¿ à¦œà§‹à¦¨ à¦“ à¦Ÿà§‹à¦Ÿà¦¾à¦² à¦¹à¦¿à¦¸à¦¾à¦¬
            shipping_country = form.cleaned_data.get('shipping_country') or 'US'
            if shipping_country == 'US':
                delivery_zone = form.cleaned_data.get('shipping_zone_type') or 'usa_domestic'
                if delivery_zone not in ('usa_domestic', 'bd_to_usa'):
                    delivery_zone = 'usa_domestic'
            else:
                delivery_zone = delivery_zone_for_district(form.cleaned_data.get('district'))
            # Card payment only (Stripe). Order is saved first, then Stripe collects the card.
            payment_method = 'stripe'

            all_cart_items = list(
                cart.items.select_related('product', 'product__vendor', 'product__vendor__store', 'variant', 'variant__size').all()
            )
            us_state_val = form.cleaned_data.get('us_state', '').strip()
            combined_totals = calculate_cart_totals(cart, delivery_zone=delivery_zone, coupon_code=coupon_code, items_override=all_cart_items, us_state=us_state_val)

            origin_groups = {}
            for item in all_cart_items:
                vendor_obj = getattr(item.product, 'vendor', None)
                vendor_store = getattr(vendor_obj, 'store', None) if vendor_obj else None
                is_usa_vendor = (
                    getattr(vendor_obj, 'role', '') == 'USA_VENDOR'
                    or (vendor_store and getattr(vendor_store, 'country', '') == 'US')
                )
                origin_key = 'US' if is_usa_vendor else 'BD'
                origin_groups.setdefault(origin_key, []).append(item)

            group_keys = list(origin_groups.keys())
            is_split_order = len(group_keys) > 1
            total_combined_discount = combined_totals['discount_amount'] or Decimal('0.00')
            combined_subtotal = combined_totals['subtotal'] or Decimal('0.00')
            used_coupon = combined_totals['coupon']
            used_coupon_code = combined_totals['coupon_code'] or ''
            remaining_discount = total_combined_discount

            created_orders = []
            with transaction.atomic():
                for idx, origin_key in enumerate(group_keys):
                    grp_items = origin_groups[origin_key]
                    if shipping_country == 'US':
                        grp_zone = 'usa_domestic' if origin_key == 'US' else 'bd_to_usa'
                    else:
                        grp_zone = delivery_zone

                    grp_totals = calculate_cart_totals(
                        cart,
                        delivery_zone=grp_zone,
                        coupon_code=None,
                        items_override=grp_items,
                        us_state=us_state_val,
                    )

                    grp_discount = Decimal('0.00')
                    if total_combined_discount > 0 and used_coupon:
                        if used_coupon.seller_id:
                            if any(it.product.vendor_id == used_coupon.seller_id for it in grp_items):
                                grp_discount = total_combined_discount
                        elif idx == len(group_keys) - 1:
                            grp_discount = remaining_discount
                        elif combined_subtotal > 0:
                            grp_discount = (
                                (total_combined_discount * grp_totals['subtotal']) / combined_subtotal
                            ).quantize(Decimal('0.01'))
                            remaining_discount -= grp_discount

                    grp_grand_total = max(
                        Decimal('0.00'),
                        grp_totals['subtotal'] + grp_totals['delivery_charge'] + grp_totals['tax_amount'] - grp_discount,
                    )
                    bdt_rate = grp_totals['bdt_per_usd_rate'] or Decimal('120.00')
                    grp_grand_total_usd = (
                        (grp_grand_total / bdt_rate).quantize(Decimal('0.01'))
                        if bdt_rate > 0
                        else Decimal('0.00')
                    )

                    order = Order.objects.create(
                        user=user,
                        shipping_country=shipping_country,
                        shipping_zone_type=grp_zone,
                        us_state=form.cleaned_data.get('us_state', '').strip(),
                        us_city=form.cleaned_data.get('us_city', '').strip(),
                        us_zip_code=form.cleaned_data.get('us_zip_code', '').strip(),
                        district=form.cleaned_data.get('district'),
                        thana=form.cleaned_data.get('thana'),
                        shipping_address=form.cleaned_data.get('shipping_address'),
                        phone_number=clean_11 or raw_phone,
                        email=form.cleaned_data.get('email') or (user.email if user else None),
                        subtotal=grp_totals['subtotal'],
                        delivery_charge=grp_totals['delivery_charge'],
                        tax_rate=grp_totals['usa_tax_rate'],
                        tax_amount=grp_totals['tax_amount'],
                        tax_amount_usd=grp_totals['tax_amount_usd'],
                        weight_surcharge=grp_totals['weight_surcharge'],
                        total_actual_weight_kg=grp_totals['total_actual_weight_kg'],
                        total_volumetric_weight_kg=grp_totals['total_volumetric_weight_kg'],
                        total_chargeable_weight_kg=grp_totals['total_chargeable_weight_kg'],
                        carton_summary=grp_totals['carton_summary'],
                        currency_code='USD' if shipping_country == 'US' else 'BDT',
                        exchange_rate_bdt=bdt_rate,
                        total_amount_usd=grp_grand_total_usd,
                        discount_amount=grp_discount,
                        coupon=used_coupon if grp_discount > 0 or not is_split_order else None,
                        coupon_code=used_coupon_code if grp_discount > 0 or not is_split_order else '',
                        total_amount=grp_grand_total,
                        payment_method=payment_method,
                    )

                    for item in grp_items:
                        OrderItem.objects.create(
                            order=order,
                            product=item.product,
                            variant=item.variant,
                            color_name=item.color_name or (item.variant.color_name if item.variant else ''),
                            color_code=item.color_code or (item.variant.color_code if item.variant else ''),
                            size_name=item.size_name or (item.variant.size.name if (item.variant and item.variant.size) else ''),
                            variant_sku=item.variant.variant_sku if item.variant else (item.product.sku or ''),
                            quantity=item.quantity,
                            price=item.unit_price,
                            offer_badge_text=item.offer_badge_text,
                            offer_original_price=item.offer_original_price,
                            custom_measurements=item.custom_measurements,
                        )

                    try:
                        from apps.vendor.utils import process_order_commissions
                        process_order_commissions(order)
                    except Exception as comm_err:
                        import logging
                        logging.getLogger(__name__).error(f"Commission calculation error for order {order.id}: {comm_err}")

                    created_orders.append(order)

                if used_coupon:
                    used_coupon.used_count += 1
                    used_coupon.save(update_fields=['used_count'])
                    request.session.pop('applied_coupon_code', None)

                cart.items.all().delete()

            for ord_obj in created_orders:
                create_tracking_event(
                    order=ord_obj,
                    stage=OrderTrackingEvent.Stage.ORDER_STATUS,
                    title='Order placed',
                    message=f'We received your order {ord_obj.order_id} and will update you as it moves through fulfillment.',
                    actor=user,
                    request=request,
                )

            if payment_method == 'stripe':
                try:
                    from apps.orders.stripe_payments import create_checkout_session

                    stripe_pay_url = create_checkout_session(request, created_orders)
                    return redirect(stripe_pay_url)
                except Exception as stripe_exc:  # noqa: BLE001
                    logging.getLogger(__name__).error('Stripe session error: %s', stripe_exc)
                    messages.error(
                        request,
                        'Stripe payment could not start. Your order is saved as unpaid. Please try again.',
                    )
                    return redirect('customer_orders')

            order = created_orders[0]
            try:
                customer_name = user.get_full_name() if user else full_name
                send_dynamic_email(
                    'order_placed',
                    user.email if user else '',
                    {
                        'name': customer_name or '',
                        'order_id': order.id,
                        'status': 'Order placed',
                        'tracking_url': request.build_absolute_uri(reverse('customer_order_detail', args=[order.id])) if request else '',
                    },
                )
                send_custom_sms(clean_11, 'order', {'name': customer_name or clean_11, 'phone': clean_11, 'order_id': order.id})
            except Exception:
                pass

            if is_split_order:
                order_ids_str = ', '.join(f"#{o.order_id}" for o in created_orders)
                messages.success(
                    request,
                    f"Your cart was split into {len(created_orders)} separate shipments ({order_ids_str}) for faster BD & USA tracking!",
                )
            else:
                messages.success(request, f"Order #{order.id} placed successfully!")
            if pending_email_user:
                request.session['pending_email_verification_user_id'] = pending_email_user.pk
                request.session['checkout_email_verification_user_id'] = pending_email_user.pk
                if new_email_otp_user:
                    from apps.accounts.views import registration_success_response

                    return registration_success_response(
                        request,
                        pending_email_user,
                        "Order placed successfully. Please verify your email to activate your account.",
                        force_email_otp=True,
                    )
                return redirect('verify_email')
            if require_checkout_email_otp and not user:
                messages.info(
                    request,
                    "Your order has been placed as guest. Order updates will be sent via SMS.",
                )
                return redirect('public_product_list')
            return redirect('customer_orders')

    else:
        location = get_delivery_location(request)
        initial = {}
        initial.update({
            'district': location.get('district', ''),
            'thana': location.get('thana', ''),
        })
        if request.user.is_authenticated:
            initial.update({
                'full_name': request.user.get_full_name(),
                'email': request.user.email,
                'phone_number': getattr(request.user, 'phone_number', '') or getattr(request.user, 'phone', ''),
            })
        form = CheckoutForm(initial=initial)
        if require_checkout_email_otp:
            form.fields['email'].required = True

    location = get_delivery_location(request)
    delivery_zone = delivery_zone_for_district(location.get('district'))
    totals = calculate_cart_totals(cart, delivery_zone=delivery_zone, coupon_code=coupon_code)

    context = get_frontend_layout_context(request)
    context['cart'] = cart
    context['form'] = form
    context['totals'] = totals
    context['delivery_location'] = location
    context['delivery_zone'] = delivery_zone
    context['applied_coupon_code'] = coupon_code if totals['coupon_valid'] else None
    context['checkout_email_required'] = require_checkout_email_otp

    from apps.orders.stripe_payments import get_stripe_config, stripe_is_configured

    stripe_config = get_stripe_config()
    context['stripe_enabled'] = stripe_is_configured()
    context['stripe_publishable_key'] = stripe_config['publishable_key']
    context['stripe_mode'] = stripe_config['mode']
    return render(request, 'orders/checkout.html', context)






def get_thanas(request):
    district_name = request.GET.get('district', '').strip()
    json_path = os.path.join(settings.BASE_DIR, 'apps', 'orders', 'data', 'bd_districts_thanas.json')

    if not district_name or not os.path.exists(json_path):
        return JsonResponse({'thanas': []})

    try:
        with open(json_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
            for entry in data:
                if entry.get('district', '').lower() == district_name.lower():
                    thanas = [thana['name'] for thana in entry.get('thanas', []) if 'name' in thana]
                    return JsonResponse({'thanas': sorted(thanas)})
    except Exception as e:
        return JsonResponse({'thanas': [], 'error': str(e)}, status=500)

    return JsonResponse({'thanas': []})


def get_locations_data(request):
    """Return all divisions, districts and thanas for delivery location selector"""
    json_path = os.path.join(settings.BASE_DIR, 'apps', 'orders', 'data', 'bd_districts_thanas.json')
    if not os.path.exists(json_path):
        return JsonResponse({'locations': []})

    try:
        with open(json_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
            return JsonResponse({'locations': data})
    except Exception as e:
        return JsonResponse({'locations': [], 'error': str(e)}, status=500)


@require_http_methods(['GET', 'POST'])
def delivery_location(request):
    """Read or update the visitor's shared delivery destination."""
    if request.method == 'GET':
        location = get_delivery_location(request)
        return JsonResponse({
            'status': 'success',
            'location': location,
            'is_saved': 'delivery_location' in request.session,
            'delivery_zone': delivery_zone_for_district(location.get('district')),
        })

    try:
        data = json.loads(request.body) if request.content_type == 'application/json' else request.POST
    except json.JSONDecodeError:
        return JsonResponse({'status': 'error', 'message': 'Invalid location data.'}, status=400)

    location = find_delivery_location(
        data.get('division'),
        data.get('district'),
        data.get('thana'),
    )
    if not location:
        return JsonResponse({'status': 'error', 'message': 'Please select a valid district/state and area.'}, status=400)

    request.session['delivery_location'] = location
    zone = delivery_zone_for_district(location['district'])
    return JsonResponse({
        'status': 'success',
        'location': location,
        'delivery_zone': zone,
    })


def detect_visitor_location(request):
    """Auto-detect visitor's location based on client IP"""
    x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
    if x_forwarded_for:
        ip = x_forwarded_for.split(',')[0].strip()
    else:
        ip = request.META.get('REMOTE_ADDR')

    # If running locally or private IP, leave empty so geo-ip service checks caller's public IP
    is_private = not ip or ip.startswith(('127.', '192.168.', '10.', '172.16.', '172.17.', '172.18.', '172.19.', '172.20.', '172.21.', '172.22.', '172.23.', '172.24.', '172.25.', '172.26.', '172.27.', '172.28.', '172.29.', '172.30.', '172.31.', '::1', 'localhost'))
    target_ip = '' if is_private else ip

    location_data = {
        'city': '',
        'region': '',
        'country': '',
        'ip': ip or ''
    }

    try:
        import urllib.request
        url = f"https://ipwho.is/{target_ip}" if target_ip else "https://ipwho.is/"
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=3) as resp:
            if resp.status == 200:
                res_json = json.loads(resp.read().decode('utf-8'))
                if res_json.get('success', False):
                    location_data['city'] = res_json.get('city', '')
                    location_data['region'] = res_json.get('region', '')
                    location_data['country'] = res_json.get('country', '')
    except Exception:
        pass

    return JsonResponse({'status': 'ok', 'data': location_data})





from apps.accounts.forms import OrderCancelForm, OrderReturnForm
from apps.accounts.views import CustomerRoleRequiredMixin
from apps.products.models import ProductReview

from .models import Order, OrderItem, OrderReturn


class CustomerOrderListView(CustomerRoleRequiredMixin, VuxyVerticalLayoutMixin, ListView):
    model = Order
    template_name = 'orders/customer_orders.html'
    context_object_name = 'orders'
    paginate_by = 10

    def get_queryset(self):
        user = self.request.user
        qs = Order.objects.filter(user=user).prefetch_related('items__product').order_by('-created_at')

        # Status tab filter
        status_filter = self.request.GET.get('status', 'all').strip().lower()
        if status_filter == 'pending':
            qs = qs.filter(status__in=[Order.StatusChoice.PENDING, Order.StatusChoice.CONFIRMED])
        elif status_filter == 'processing':
            qs = qs.filter(status=Order.StatusChoice.PROCESSING)
        elif status_filter == 'packaging':
            qs = qs.filter(status=Order.StatusChoice.PACKAGING)
        elif status_filter == 'ready_for_admin':
            qs = qs.filter(status=Order.StatusChoice.READY_FOR_ADMIN)
        elif status_filter == 'pickup':
            qs = qs.filter(status=Order.StatusChoice.PICKUP)
        elif status_filter == 'shipped':
            qs = qs.filter(status=Order.StatusChoice.SHIPPED)
        elif status_filter == 'delivered':
            qs = qs.filter(status=Order.StatusChoice.DELIVERED)
        elif status_filter == 'cancelled':
            qs = qs.filter(status=Order.StatusChoice.CANCELLED)
        elif status_filter == 'returned':
            qs = qs.filter(status=Order.StatusChoice.RETURNED)

        # Search query
        q = self.request.GET.get('q', '').strip()
        if q:
            qs = qs.filter(
                Q(order_id__icontains=q) |
                Q(items__product__title__icontains=q) |
                Q(phone_number__icontains=q)
            ).distinct()

        return qs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        user_orders = Order.objects.filter(user=user)

        # Tab Counters
        context['count_all'] = user_orders.count()
        context['count_pending'] = user_orders.filter(status__in=[Order.StatusChoice.PENDING, Order.StatusChoice.CONFIRMED]).count()
        context['count_processing'] = user_orders.filter(status=Order.StatusChoice.PROCESSING).count()
        context['count_shipped'] = user_orders.filter(status=Order.StatusChoice.SHIPPED).count()
        context['count_delivered'] = user_orders.filter(status=Order.StatusChoice.DELIVERED).count()
        context['count_cancelled'] = user_orders.filter(status=Order.StatusChoice.CANCELLED).count()
        context['count_returned'] = user_orders.filter(status=Order.StatusChoice.RETURNED).count()

        context['current_status'] = self.request.GET.get('status', 'all').lower()
        context['search_query'] = self.request.GET.get('q', '')
        context['cancel_form'] = OrderCancelForm()
        context['return_form'] = OrderReturnForm()
        context['active_menu'] = 'customer-orders'
        return context


class CustomerOrderDetailView(CustomerRoleRequiredMixin, VuxyVerticalLayoutMixin, TemplateView):
    template_name = 'orders/customer_order_detail.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        order = get_object_or_404(
            Order.objects.prefetch_related('items__product', 'returns').filter(user=user),
            pk=kwargs['pk']
        )

        # User reviews map for these products
        order_product_ids = [item.product_id for item in order.items.all() if item.product_id]
        user_reviews = {
            rev.product_id: rev for rev in ProductReview.objects.filter(user=user, product_id__in=order_product_ids)
        }

        tracking_settings = OrderTrackingSettings.get_solo()
        visible_event_stages = [
            stage for stage in tracking_settings.visible_event_stages
            if stage in CUSTOMER_FRIENDLY_EVENT_STAGES
        ]
        if order.shipping_country == 'US':
            customer_steps = get_customer_five_step_tracking(order)
        else:
            customer_steps = get_customer_visible_tracking_steps(order, tracking_settings)
        context.update({
            'order': order,
            'tracking_events': order.tracking_events.filter(
                show_to_customer=True,
                stage__in=visible_event_stages,
            ).select_related('created_by'),
            'customer_tracking_steps': customer_steps,
            'is_usa_customer_order': order.shipping_country == 'US',
            'user_reviews': user_reviews,
            **get_order_tracking_context(order),
            'cancel_form': OrderCancelForm(),
            'return_form': OrderReturnForm(),
            'active_menu': 'customer-orders',
        })
        return context


class PublicOrderTrackingLookupView(TemplateView):
    """Find an order by its public order number and verify the checkout contact."""
    template_name = 'orders/track_order_lookup.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(get_frontend_layout_context(self.request, context))
        context['title'] = 'Track your order'
        return context

    def post(self, request, *args, **kwargs):
        order_id = request.POST.get('order_id', '').strip()
        contact = request.POST.get('contact', '').strip()
        order = Order.objects.filter(order_id__iexact=order_id).select_related('user').first() if order_id else None
        matched = False
        if order and contact:
            if '@' in contact:
                matched = bool(
                    (order.email and order.email.casefold() == contact.casefold())
                    or (order.user and order.user.email and order.user.email.casefold() == contact.casefold())
                )
            else:
                entered_phone = re.sub(r'\D', '', contact)
                saved_phone = re.sub(r'\D', '', order.phone_number or '')
                matched = bool(entered_phone and saved_phone and entered_phone == saved_phone)
        if matched:
            return redirect('public_order_tracking', token=order.public_tracking_token)
        context = self.get_context_data(**kwargs)
        context.update({'lookup_error': True, 'entered_order_id': order_id})
        return render(request, self.template_name, context, status=200)


class PublicOrderTrackingView(TemplateView):
    """Shareable, login-free tracking page protected by an unguessable order token."""
    template_name = 'orders/public_order_tracking.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        order = get_object_or_404(
            Order.objects.prefetch_related('tracking_events'),
            public_tracking_token=kwargs['token'],
        )
        tracking_settings = OrderTrackingSettings.get_solo()
        visible_event_stages = tracking_settings.visible_event_stages
        context.update(get_frontend_layout_context(self.request, context))
        customer_steps = get_customer_visible_tracking_steps(order, tracking_settings)
        completed_count = sum(1 for step in customer_steps if step['done'])
        progress_percent = round(completed_count * 100 / len(customer_steps)) if customer_steps else 0
        visible_events = order.tracking_events.filter(
            show_to_customer=True, stage__in=visible_event_stages,
        ).order_by('-created_at', '-id')
        context.update({
            'order': order,
            'tracking_events': visible_events,
            'latest_tracking_event': visible_events.first(),
            'customer_tracking_steps': customer_steps,
            'tracking_progress_percent': progress_percent,
            **get_order_tracking_context(order),
            'title': f'Track order {order.order_id}',
        })
        return context


class CustomerOrderCancelView(CustomerRoleRequiredMixin, View):
    """Customer order cancellation handler"""
    def post(self, request, pk):
        order = get_object_or_404(Order, pk=pk, user=request.user)
        if not order.can_cancel:
            messages.error(request, "This order is already being processed or in transit, so it cannot be cancelled.")
            return redirect('customer_order_detail', pk=order.pk)

        reason = request.POST.get('cancel_reason', 'changed_mind')
        note = request.POST.get('cancel_note', '').strip()

        reason_labels = dict(OrderCancelForm.REASON_CHOICES)
        order.status = Order.StatusChoice.CANCELLED
        order.cancel_reason = reason_labels.get(reason, reason)
        order.cancel_note = note
        order.cancelled_at = timezone.now()
        order.save()
        create_tracking_event(
            order=order, stage=OrderTrackingEvent.Stage.ORDER_STATUS,
            title='Order cancelled',
            message=f'Your order was cancelled. Reason: {order.cancel_reason}.',
            actor=request.user, request=request,
        )

        messages.success(request, f"Order #{order.order_id} has been cancelled successfully.")
        return redirect(request.META.get('HTTP_REFERER') or reverse('customer_orders'))


class CustomerOrderReorderView(CustomerRoleRequiredMixin, View):
    """Handler to re-add all items from an order back into the cart"""
    def post(self, request, pk):
        order = get_object_or_404(Order.objects.prefetch_related('items__product'), pk=pk, user=request.user)
        cart = get_or_create_cart(request)

        added_count = 0
        for item in order.items.all():
            if item.product and item.product.is_active:
                cart_item, created = CartItem.objects.get_or_create(cart=cart, product=item.product)
                if not created:
                    cart_item.quantity += item.quantity
                else:
                    cart_item.quantity = item.quantity
                cart_item.save()
                added_count += 1

        if added_count > 0:
            messages.success(request, f"Items from Order #{order.order_id} have been added to your cart!")
            return redirect('cart')
        else:
            messages.error(request, "The items from this order are currently out of stock or unavailable.")
            return redirect('customer_order_detail', pk=order.pk)


class CustomerOrderReturnView(CustomerRoleRequiredMixin, View):
    """Handler for customer return and refund requests"""
    def post(self, request, pk):
        order = get_object_or_404(Order, pk=pk, user=request.user)
        if not order.can_return:
            messages.error(request, "Return requests can only be submitted for delivered orders.")
            return redirect('customer_order_detail', pk=order.pk)

        reason = request.POST.get('reason')
        details = request.POST.get('details', '').strip()
        refund_method = request.POST.get('refund_method', 'bKash')
        refund_account = request.POST.get('refund_account', '').strip()
        product_id = request.POST.get('product_id')

        product = None
        if product_id:
            product = Product.objects.filter(pk=product_id).first()

        if not details or not refund_account:
            messages.error(request, "Please provide the detailed return reason and your refund account number.")
            return redirect('customer_order_detail', pk=order.pk)

        OrderReturn.objects.create(
            order=order,
            user=request.user,
            product=product,
            reason=reason,
            details=details,
            refund_method=refund_method,
            refund_account=refund_account,
            status=OrderReturn.ReturnStatus.PENDING,
        )

        order.status = Order.StatusChoice.RETURNED
        order.save()
        create_tracking_event(
            order=order, stage=OrderTrackingEvent.Stage.ORDER_STATUS,
            title='Return requested',
            message=f'Your return request was received. {details}',
            actor=request.user, request=request,
        )

        messages.success(request, f"Return & refund request for Order #{order.order_id} has been submitted successfully. Our team will contact you shortly.")
        return redirect('customer_returns')


class CustomerOrderInvoiceView(LoginRequiredMixin, TemplateView):
    def get(self, request, *args, **kwargs):
        orders = Order.objects.prefetch_related('items__product')
        if not is_admin_user(request.user):
            orders = orders.filter(user=request.user)
        order = get_object_or_404(orders, pk=kwargs['pk'])

        invoice_html = render_to_string('orders/invoice.html', {'order': order}, request=request)
        response = HttpResponse(invoice_html, content_type='text/html; charset=utf-8')
        response['Content-Disposition'] = f'inline; filename="invoice-{order.order_id}.html"'
        return response














# ======================================================
# AJAX COUPON & CART API VIEWS
# ======================================================
@require_POST
def apply_coupon_view(request):
    """à¦•à§à¦ªà¦¨ à¦•à§‹à¦¡ à¦ªà§à¦°à§Ÿà§‹à¦— à¦•à¦°à¦¾à¦° AJAX à¦à¦¨à§à¦¡à¦ªà¦¯à¦¼à§‡à¦¨à§à¦Ÿ"""
    try:
        data = json.loads(request.body)
        coupon_code = data.get('coupon_code', '').strip().upper()
        requested_zone = data.get('delivery_zone', '')
    except Exception:
        coupon_code = request.POST.get('coupon_code', '').strip().upper()
        requested_zone = request.POST.get('delivery_zone', '')

    if not coupon_code:
        return JsonResponse({'status': 'error', 'message': 'Please enter a coupon code.'}, status=400)

    cart = get_or_create_cart(request)
    location = get_delivery_location(request)
    delivery_zone = requested_zone if requested_zone in ('inside', 'outside', 'usa_domestic', 'bd_to_usa') else delivery_zone_for_district(location.get('district'))
    totals = calculate_cart_totals(cart, delivery_zone=delivery_zone, coupon_code=coupon_code)

    if totals['coupon_valid']:
        request.session['applied_coupon_code'] = coupon_code
        return JsonResponse({
            'status': 'success',
            'delivery_zone': delivery_zone,
            'message': totals['coupon_message'],
            'discount_amount': float(totals['discount_amount']),
            'discount_amount_usd': float(totals['discount_amount_usd']),
            'delivery_charge': float(totals['delivery_charge']),
            'delivery_charge_usd': float(totals['delivery_charge_usd']),
            'shipping_label': totals['shipping_label'],
            'subtotal': float(totals['subtotal']),
            'subtotal_usd': float(totals['subtotal_usd']),
            'grand_total': float(totals['grand_total']),
            'grand_total_usd': float(totals['grand_total_usd']),
            'is_free_delivery': totals['is_free_delivery'],
            'free_delivery_messages': totals['free_delivery_messages'],
            'coupon_code': coupon_code,
        })
    else:
        return JsonResponse({
            'status': 'error',
            'message': totals['coupon_message'] or 'Invalid or expired coupon code.',
        })


@require_POST
def remove_coupon_view(request):
    """à¦•à§à¦ªà¦¨ à¦•à§‹à¦¡ à¦®à§à¦›à§‡ à¦«à§‡à¦²à¦¾à¦° AJAX à¦à¦¨à§à¦¡à¦ªà¦¯à¦¼à§‡à¦¨à§à¦Ÿ"""
    request.session.pop('applied_coupon_code', None)
    cart = get_or_create_cart(request)
    location = get_delivery_location(request)
    delivery_zone = delivery_zone_for_district(location.get('district'))
    totals = calculate_cart_totals(cart, delivery_zone=delivery_zone, coupon_code=None)

    return JsonResponse({
        'status': 'success',
        'message': 'Coupon removed.',
        'delivery_zone': delivery_zone,
        'discount_amount': 0.0,
        'discount_amount_usd': 0.0,
        'delivery_charge': float(totals['delivery_charge']),
        'delivery_charge_usd': float(totals['delivery_charge_usd']),
        'shipping_label': totals['shipping_label'],
        'subtotal': float(totals['subtotal']),
        'subtotal_usd': float(totals['subtotal_usd']),
        'grand_total': float(totals['grand_total']),
        'grand_total_usd': float(totals['grand_total_usd']),
        'is_free_delivery': totals['is_free_delivery'],
        'free_delivery_messages': totals['free_delivery_messages'],
    })


def shipping_quote_api(request):
    """AJAX quote returning BD->USA + USA Zone (A/B/C) shipping + weight in lbs."""
    cart = get_or_create_cart(request)
    us_state = request.GET.get('us_state', '').strip().upper()
    delivery_zone = 'usa_domestic'
    coupon_code = request.session.get('applied_coupon_code')
    totals = calculate_cart_totals(cart, delivery_zone=delivery_zone, coupon_code=coupon_code, us_state=us_state)
    return JsonResponse({
        'success': True,
        'us_state': us_state,
        'total_weight_lbs': f"{totals['total_weight_lbs']:.2f}",
        'subtotal_usd': f"{totals['subtotal_usd']:.2f}",
        'bd_to_usa_shipping_usd': f"{totals['bd_to_usa_shipping_usd']:.2f}",
        'usa_zone_shipping_usd': f"{totals['usa_zone_shipping_usd']:.2f}",
        'usa_zone_label': totals['usa_zone_label'],
        'usa_tax_rate': f"{totals['usa_tax_rate']:.2f}",
        'tax_amount_usd': f"{totals['tax_amount_usd']:.2f}",
        'delivery_charge_usd': f"{totals['delivery_charge_usd']:.2f}",
        'discount_amount_usd': f"{totals['discount_amount_usd']:.2f}",
        'grand_total_usd': f"{totals['grand_total_usd']:.2f}",
    })


def cart_summary_api(request):
    """à¦•à¦¾à¦°à§à¦Ÿà§‡à¦° à¦†à¦ªà¦¡à§‡à¦Ÿ à¦¤à¦¥à§à¦¯ (à¦¡à§‡à¦²à¦¿à¦­à¦¾à¦°à¦¿ à¦šà¦¾à¦°à§à¦œ à¦“ à¦•à§à¦ªà¦¨ à¦¸à¦¹) à¦ªà¦¾à¦“à§Ÿà¦¾à¦° API"""
    cart = get_or_create_cart(request)
    location = get_delivery_location(request)
    requested_zone = request.GET.get('delivery_zone', '')
    delivery_zone = requested_zone if requested_zone in ('inside', 'outside', 'usa_domestic', 'bd_to_usa') else delivery_zone_for_district(location.get('district'))
    coupon_code = request.session.get('applied_coupon_code')
    us_state = request.GET.get('us_state', '').strip().upper()
    totals = calculate_cart_totals(cart, delivery_zone=delivery_zone, coupon_code=coupon_code, us_state=us_state)

    return JsonResponse({
        'status': 'success',
        'item_count': cart.items.count(),
        'us_state': us_state,
        'delivery_zone': delivery_zone,
        'subtotal': float(totals['subtotal']),
        'subtotal_usd': float(totals['subtotal_usd']),
        'delivery_charge': float(totals['delivery_charge']),
        'delivery_charge_usd': float(totals['delivery_charge_usd']),
        'usa_zone_shipping_usd': float(totals['usa_zone_shipping_usd']),
        'usa_zone_label': totals['usa_zone_label'],
        'usa_tax_rate': float(totals['usa_tax_rate']),
        'tax_amount_usd': float(totals['tax_amount_usd']),
        'shipping_label': totals['shipping_label'],
        'is_free_delivery': totals['is_free_delivery'],
        'free_delivery_messages': totals['free_delivery_messages'],
        'discount_amount': float(totals['discount_amount']),
        'discount_amount_usd': float(totals['discount_amount_usd']),
        'total_savings': float(totals['total_savings']),
        'total_savings_usd': float(totals['total_savings_usd']),
        'total_savings_percent': int(totals['total_savings_percent']),
        'coupon_code': totals['coupon_code'],
        'coupon_valid': totals['coupon_valid'],
        'coupon_message': totals['coupon_message'],
        'grand_total': float(totals['grand_total']),
        'grand_total_usd': float(totals['grand_total_usd']),
    })


# ======================================================
# SELLER & ADMIN DASHBOARD: COUPON & DELIVERY CONTROLS
# ======================================================
class SellerOrAdminRequiredMixin:
    """à¦¸à§‡à¦²à¦¾à¦° à¦¬à¦¾ à¦…à§à¦¯à¦¾à¦¡à¦®à¦¿à¦¨ à¦°à§‹à¦² à¦­à§‡à¦°à¦¿à¦«à¦¾à¦‡ à¦•à¦°à¦¾à¦° à¦¸à¦¿à¦•à¦¿à¦‰à¦°à¦¿à¦Ÿà¦¿ à¦®à¦¿à¦•à§à¦¸à¦¿à¦¨"""
    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            messages.error(request, "Please sign in first.")
            return redirect('login')
        user_role = getattr(request.user, 'role', None)
        is_seller = is_vendor_role(user_role)
        if not (is_seller or is_admin_user(request.user)):
            messages.error(request, "You do not have permission to view this page.")
            return redirect('dashboard_redirect')
        return super().dispatch(request, *args, **kwargs)


class CouponListView(SellerOrAdminRequiredMixin, VuxyVerticalLayoutMixin, ListView):
    model = Coupon
    template_name = 'dashboards/coupon_list.html'
    context_object_name = 'coupons'
    paginate_by = 15

    def get_queryset(self):
        user = self.request.user
        if is_admin_user(user):
            return Coupon.objects.select_related('seller', 'seller__store').all().order_by('-created_at')
        return Coupon.objects.filter(seller=user).order_by('-created_at')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['is_admin'] = is_admin_user(self.request.user)
        context['active_menu'] = 'coupon_list'
        return context


class CouponCreateView(SellerOrAdminRequiredMixin, VuxyVerticalLayoutMixin, TemplateView):
    template_name = 'dashboards/coupon_form.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        if 'form' not in context:
            context['form'] = CouponForm(user=self.request.user)
        context['title'] = 'Create New Coupon'
        context['is_admin'] = is_admin_user(self.request.user)
        context['active_menu'] = 'coupon_create'
        return context

    def post(self, request, *args, **kwargs):
        form = CouponForm(request.POST, user=request.user)
        if form.is_valid():
            coupon = form.save(commit=False)
            if not is_admin_user(request.user):
                coupon.seller = request.user
            coupon.save()
            messages.success(request, f"Coupon '{coupon.code}' created successfully!")
            return redirect('coupon_list')

        context = self.get_context_data(form=form)
        return self.render_to_response(context)


class CouponUpdateView(SellerOrAdminRequiredMixin, VuxyVerticalLayoutMixin, TemplateView):
    template_name = 'dashboards/coupon_form.html'

    def get_coupon(self, request, pk):
        if is_admin_user(request.user):
            return get_object_or_404(Coupon, pk=pk)
        return get_object_or_404(Coupon, pk=pk, seller=request.user)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        coupon = self.get_coupon(self.request, kwargs['pk'])
        context['coupon'] = coupon
        if 'form' not in context:
            context['form'] = CouponForm(instance=coupon, user=self.request.user)
        context['title'] = f"à¦•à§à¦ªà¦¨ à¦¸à¦®à§à¦ªà¦¾à¦¦à¦¨à¦¾: {coupon.code}"
        context['is_admin'] = is_admin_user(self.request.user)
        context['active_menu'] = 'coupon_list'
        return context

    def post(self, request, *args, **kwargs):
        coupon = self.get_coupon(request, kwargs['pk'])
        form = CouponForm(request.POST, instance=coupon, user=request.user)
        if form.is_valid():
            coupon = form.save(commit=False)
            if not is_admin_user(request.user):
                coupon.seller = request.user
            coupon.save()
            messages.success(request, f"Coupon '{coupon.code}' updated successfully!")
            return redirect('coupon_list')

        context = self.get_context_data(form=form, **kwargs)
        return self.render_to_response(context)


class CouponDeleteView(SellerOrAdminRequiredMixin, View):
    def post(self, request, pk):
        if is_admin_user(request.user):
            coupon = get_object_or_404(Coupon, pk=pk)
        else:
            coupon = get_object_or_404(Coupon, pk=pk, seller=request.user)
        code = coupon.code
        coupon.delete()
        messages.success(request, f"Coupon '{code}' deleted successfully!")
        return redirect('coupon_list')


class CouponToggleActiveView(SellerOrAdminRequiredMixin, View):
    def post(self, request, pk):
        if is_admin_user(request.user):
            coupon = get_object_or_404(Coupon, pk=pk)
        else:
            coupon = get_object_or_404(Coupon, pk=pk, seller=request.user)
        coupon.is_active = not coupon.is_active
        coupon.save(update_fields=['is_active'])
        status_text = "active" if coupon.is_active else "inactive"
        messages.success(request, f"Coupon '{coupon.code}' is now {status_text}.")
        return redirect('coupon_list')


class SellerDeliverySettingsView(SellerOrAdminRequiredMixin, VuxyVerticalLayoutMixin, TemplateView):
    """à¦¸à§‡à¦²à¦¾à¦° à¦¬à¦¾ à¦…à§à¦¯à¦¾à¦¡à¦®à¦¿à¦¨ à¦•à¦°à§à¦¤à§ƒà¦• à¦¸à§‡à¦²à¦¾à¦° à¦«à§à¦°à¦¿ à¦¡à§‡à¦²à¦¿à¦­à¦¾à¦°à¦¿ à¦…à¦ªà¦¶à¦¨ à¦•à¦¨à¦«à¦¿à¦—à¦¾à¦°à§‡à¦¶à¦¨"""
    template_name = 'dashboards/seller_delivery_settings.html'

    def get_store(self, request):
        from django.utils.text import slugify

        from apps.vendor.models import VendorStore
        seller_id = request.GET.get('seller_id')
        if is_admin_user(request.user) and seller_id:
            return get_object_or_404(VendorStore, owner_id=seller_id)
        elif is_admin_user(request.user):
            store = VendorStore.objects.first()
            if not store:
                base_slug = slugify(request.user.username) or f"store-{request.user.id}"
                store, _ = VendorStore.objects.get_or_create(
                    owner=request.user,
                    defaults={'name': 'Main Store', 'slug': f"{base_slug}-{request.user.id}"}
                )
            return store
        else:
            base_slug = slugify(request.user.username) or f"store-{request.user.id}"
            store, _ = VendorStore.objects.get_or_create(
                owner=request.user,
                defaults={'name': request.user.username, 'slug': f"{base_slug}-{request.user.id}"}
            )
            return store

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['active_menu'] = 'seller_delivery_settings'
        return context

    def post(self, request, *args, **kwargs):
        messages.info(request, 'Bangladesh delivery charges and free-delivery offers are not configurable here; use the Steadfast pickup workflow.')
        return redirect('seller_delivery_settings')


# ======================================================
# ADMIN & VENDOR ORDER MANAGEMENT CONTROLLERS
# ======================================================
from apps.accounts.views import AdminRoleRequiredMixin, VendorRoleRequiredMixin
from apps.orders.forms import OrderStatusUpdateForm


class SteadfastPickupRequestView(LoginRequiredMixin, VuxyVerticalLayoutMixin, TemplateView):
    """Submit and audit rider pickup requests through the Steadfast merchant API."""
    template_name = 'dashboards/steadfast_pickup_request.html'

    def dispatch(self, request, *args, **kwargs):
        from apps.accounts.rbac import has_role_permission
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        if not has_role_permission(request.user, 'orders.manage'):
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        config = SteadfastConfig.get_solo()
        context.update({
            'title': 'Steadfast rider pickup',
            'pickup_requests': SteadfastPickupRequest.objects.select_related('created_by')[:50],
            'api_configured': config.credentials_configured,
            'initial_address_id': config.pickup_address_id,
            'initial_station_id': config.police_station_id,
            'initial_address': config.pickup_address,
            'initial_contact': config.pickup_contact_number,
        })
        return context

    def post(self, request, *args, **kwargs):
        config = SteadfastConfig.get_solo()
        if not config.credentials_configured:
            messages.error(request, 'Save your Steadfast API key and secret in the Steadfast dashboard first.')
            return redirect('steadfast_pickup_request')

        address_id_raw = request.POST.get('address_id', '').strip()
        station_id_raw = request.POST.get('police_station_id', '').strip()
        address = request.POST.get('address', '').strip()
        contact = re.sub(r'[^0-9+]', '', request.POST.get('contact_number', ''))
        note = request.POST.get('note', '').strip()
        try:
            station_id = int(station_id_raw)
            quantity = int(request.POST.get('estimated_quantity', '1'))
            address_id = int(address_id_raw) if address_id_raw else None
        except ValueError:
            messages.error(request, 'Pickup address ID, thana ID, and parcel count must be valid numbers.')
            return redirect('steadfast_pickup_request')
        phone_digits = contact.lstrip('+')
        if phone_digits.startswith('88') and len(phone_digits) == 13:
            phone_digits = phone_digits[2:]
        if not (address and len(address) <= 255 and station_id > 0 and quantity > 0
                and re.fullmatch(r'01[3-9]\d{8}', phone_digits)
                and len(note) <= 500 and (address_id is None or address_id > 0)):
            messages.error(request, 'Check the pickup address, thana, Bangladesh mobile number, parcel count, and note.')
            return redirect('steadfast_pickup_request')

        pickup = SteadfastPickupRequest.objects.create(
            address_id=address_id,
            police_station_id=station_id,
            address=address,
            contact_number=phone_digits,
            estimated_quantity=quantity,
            note=note,
            created_by=request.user,
        )
        payload = {
            'police_station_id': station_id,
            'address': address,
            'contact_number': phone_digits,
            'estim_qty': quantity,
        }
        if address_id is not None:
            payload['address_id'] = address_id
        if note:
            payload['note'] = note
        headers = {
            'Api-Key': config.get_api_key(),
            'Secret-Key': config.get_secret_key(),
            'Content-Type': 'application/json',
            'Accept': 'application/json',
        }
        try:
            response = requests.post(
                f"{settings.STEADFAST_API_BASE_URL}/create_pickup_request",
                json=payload, headers=headers, timeout=(5, 20),
            )
            try:
                response_data = response.json()
            except ValueError:
                response_data = {'message': response.text[:1000]}
            pickup.response_data = response_data if isinstance(response_data, dict) else {'data': response_data}
            if response.status_code in (200, 201):
                data = pickup.response_data.get('data') or {}
                pickup.steadfast_request_id = str(data.get('id') or pickup.response_data.get('id') or '')
                pickup.status = SteadfastPickupRequest.Status.ACCEPTED
                pickup.save(update_fields=['response_data', 'steadfast_request_id', 'status'])
                messages.success(request, f"Steadfast accepted the pickup request{f' (ID {pickup.steadfast_request_id})' if pickup.steadfast_request_id else ''}.")
            else:
                pickup.status = SteadfastPickupRequest.Status.FAILED
                pickup.error_message = str(pickup.response_data.get('message') or f'Steadfast returned HTTP {response.status_code}')[:2000]
                pickup.save(update_fields=['response_data', 'error_message', 'status'])
                messages.error(request, f'Pickup request was not accepted: {pickup.error_message}')
        except requests.Timeout:
            pickup.status = SteadfastPickupRequest.Status.UNKNOWN
            pickup.error_message = 'Request timed out; check the Steadfast merchant panel before sending another request.'
            pickup.save(update_fields=['status', 'error_message'])
            messages.warning(request, pickup.error_message)
        except requests.RequestException as exc:
            pickup.status = SteadfastPickupRequest.Status.UNKNOWN
            pickup.error_message = f'Could not confirm the API result ({exc.__class__.__name__}). Check the Steadfast panel before retrying.'
            pickup.save(update_fields=['status', 'error_message'])
            messages.error(request, pickup.error_message)
        return redirect('steadfast_pickup_request')


class OrderSteadfastPickupRequestView(LoginRequiredMixin, View):
    """Request one Steadfast rider pickup for a single order in Pickup stage."""

    def post(self, request, pk):
        from apps.accounts.rbac import has_role_permission
        if not has_role_permission(request.user, 'orders.manage'):
            raise PermissionDenied
        order = get_object_or_404(Order, pk=pk)
        back = reverse('admin_order_detail', kwargs={'pk': order.pk})
        if order.status != Order.StatusChoice.PICKUP:
            messages.error(request, 'Set this order to Pickup before requesting a Steadfast rider.')
            return redirect(back)
        config = SteadfastConfig.get_solo()
        if not config.credentials_configured:
            messages.error(request, 'Configure the Steadfast API key and secret first.')
            return redirect(back)
        if not config.pickup_address_id or not config.police_station_id or not config.pickup_address or not config.pickup_contact_number:
            messages.error(request, 'Complete the saved Steadfast pickup address ID, address, thana, and contact details first.')
            return redirect('steadfast_dashboard')

        existing = order.steadfast_pickup_requests.filter(
            status__in=[SteadfastPickupRequest.Status.SENDING, SteadfastPickupRequest.Status.ACCEPTED,
                        SteadfastPickupRequest.Status.UNKNOWN]
        ).first()
        if existing:
            messages.warning(request, 'A pickup request for this order already exists or needs checking. Check the Steadfast pickup history before retrying.')
            return redirect(back)

        phone = re.sub(r'[^0-9+]', '', config.pickup_contact_number)
        phone_digits = phone.lstrip('+')
        if phone_digits.startswith('88') and len(phone_digits) == 13:
            phone_digits = phone_digits[2:]
        if not re.fullmatch(r'01[3-9]\d{8}', phone_digits):
            messages.error(request, 'The saved Steadfast pickup contact must be a valid Bangladesh mobile number.')
            return redirect('steadfast_dashboard')

        pickup = SteadfastPickupRequest.objects.create(
            order=order, address_id=config.pickup_address_id,
            police_station_id=config.police_station_id, address=config.pickup_address,
            contact_number=phone_digits, estimated_quantity=1,
            note=f'Pickup for order {order.order_id}', created_by=request.user,
        )
        payload = {
            'police_station_id': config.police_station_id,
            'address': config.pickup_address,
            'contact_number': phone_digits,
            'estim_qty': 1,
            'note': f'Pickup for order {order.order_id}',
        }
        if config.pickup_address_id:
            payload['address_id'] = config.pickup_address_id
        headers = {
            'Api-Key': config.get_api_key(), 'Secret-Key': config.get_secret_key(),
            'Content-Type': 'application/json', 'Accept': 'application/json',
        }
        try:
            response = requests.post(
                f"{settings.STEADFAST_API_BASE_URL}/create_pickup_request",
                json=payload, headers=headers, timeout=(5, 20),
            )
            try:
                response_data = response.json()
            except ValueError:
                response_data = {'message': response.text[:1000]}
            pickup.response_data = response_data if isinstance(response_data, dict) else {'data': response_data}
            if response.status_code in (200, 201):
                data = pickup.response_data.get('data') or {}
                pickup.steadfast_request_id = str(data.get('id') or pickup.response_data.get('id') or '')
                pickup.status = SteadfastPickupRequest.Status.ACCEPTED
                pickup.save(update_fields=['response_data', 'steadfast_request_id', 'status'])
                create_tracking_event(
                    order=order, stage=OrderTrackingEvent.Stage.STEADFAST_PICKUP_REQUESTED,
                    title='Steadfast rider pickup requested',
                    message='A Steadfast rider pickup request was sent for this order.',
                    location=config.pickup_address,
                    tracking_code=pickup.steadfast_request_id,
                    actor=request.user, request=request,
                )
                messages.success(request, 'Steadfast accepted the rider pickup request for this order.')
            else:
                pickup.status = SteadfastPickupRequest.Status.FAILED
                pickup.error_message = str(pickup.response_data.get('message') or f'Steadfast returned HTTP {response.status_code}')[:2000]
                pickup.save(update_fields=['response_data', 'error_message', 'status'])
                messages.error(request, f'Pickup request was not accepted: {pickup.error_message}')
        except requests.Timeout:
            pickup.status = SteadfastPickupRequest.Status.UNKNOWN
            pickup.error_message = 'Request timed out; check Steadfast pickup history before retrying.'
            pickup.save(update_fields=['status', 'error_message'])
            messages.warning(request, pickup.error_message)
        except requests.RequestException as exc:
            pickup.status = SteadfastPickupRequest.Status.UNKNOWN
            pickup.error_message = f'Could not confirm API result ({exc.__class__.__name__}); check Steadfast before retrying.'
            pickup.save(update_fields=['status', 'error_message'])
            messages.error(request, pickup.error_message)
        return redirect(back)


class SteadfastDashboardView(LoginRequiredMixin, VuxyVerticalLayoutMixin, TemplateView):
    template_name = 'dashboards/steadfast_dashboard.html'

    def dispatch(self, request, *args, **kwargs):
        from apps.accounts.rbac import has_role_permission
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        if not has_role_permission(request.user, 'orders.manage'):
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        config = SteadfastConfig.get_solo()
        orders = Order.objects.filter(courier_name__icontains='steadfast').exclude(
            tracking_number__isnull=True
        ).exclude(tracking_number='').order_by('-created_at')[:100]
        context.update({
            'title': 'Steadfast dashboard',
            'config': config,
            'credentials_configured': config.credentials_configured,
            'steadfast_orders': orders,
        })
        return context

    def post(self, request, *args, **kwargs):
        action = request.POST.get('action')
        config = SteadfastConfig.get_solo()
        if action != 'save':
            messages.error(request, 'Unknown Steadfast dashboard action.')
            return redirect('steadfast_dashboard')
        api_key = request.POST.get('api_key', '').strip()
        secret_key = request.POST.get('secret_key', '').strip()
        clear_api_key = request.POST.get('clear_api_key') == 'on'
        clear_secret_key = request.POST.get('clear_secret_key') == 'on'
        if clear_api_key:
            config.api_key_encrypted = ''
        if clear_secret_key:
            config.secret_key_encrypted = ''
        config.set_credentials(api_key, secret_key)
        try:
            address_id = request.POST.get('pickup_address_id', '').strip()
            station_id = request.POST.get('police_station_id', '').strip()
            config.pickup_address_id = int(address_id) if address_id else None
            config.police_station_id = int(station_id) if station_id else None
        except ValueError:
            messages.error(request, 'Pickup address ID and thana ID must be whole numbers.')
            return redirect('steadfast_dashboard')
        config.pickup_address = request.POST.get('pickup_address', '').strip()[:255]
        config.pickup_contact_number = request.POST.get('pickup_contact_number', '').strip()[:20]
        config.updated_by = request.user
        config.save()
        messages.success(request, 'Steadfast settings saved. API credentials are encrypted in the database.')
        return redirect('steadfast_dashboard')


class SteadfastBalanceView(LoginRequiredMixin, View):
    def post(self, request):
        from apps.accounts.rbac import has_role_permission
        if not has_role_permission(request.user, 'orders.manage'):
            raise PermissionDenied
        config = SteadfastConfig.get_solo()
        if not config.credentials_configured:
            messages.error(request, 'Save the Steadfast API key and secret first.')
            return redirect('steadfast_dashboard')
        try:
            response = requests.get(
                f"{settings.STEADFAST_API_BASE_URL}/get_balance",
                headers={'Api-Key': config.get_api_key(), 'Secret-Key': config.get_secret_key(), 'Accept': 'application/json'},
                timeout=(5, 20),
            )
            response.raise_for_status()
            data = response.json()
            config.last_balance = Decimal(str(data['current_balance']))
            config.balance_checked_at = timezone.now()
            config.balance_error = ''
            config.save(update_fields=['last_balance', 'balance_checked_at', 'balance_error', 'updated_at'])
            messages.success(request, f"Steadfast balance: ৳{config.last_balance}.")
        except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
            config.balance_error = f'Balance check failed ({exc.__class__.__name__}).'
            config.balance_checked_at = timezone.now()
            config.save(update_fields=['balance_error', 'balance_checked_at', 'updated_at'])
            messages.error(request, config.balance_error)
        return redirect('steadfast_dashboard')


class SteadfastOrderStatusSyncView(LoginRequiredMixin, View):
    def post(self, request, pk):
        from urllib.parse import quote

        from apps.accounts.rbac import has_role_permission
        if not has_role_permission(request.user, 'orders.manage'):
            raise PermissionDenied
        order = get_object_or_404(Order, pk=pk, courier_name__icontains='steadfast')
        if not order.tracking_number:
            messages.error(request, f'{order.order_id} has no Steadfast tracking code.')
            return redirect('steadfast_dashboard')
        if order.courier_status_synced_at and (timezone.now() - order.courier_status_synced_at).total_seconds() < 60:
            messages.warning(request, 'Status was synced in the last 60 seconds; wait before checking again.')
            return redirect('steadfast_dashboard')
        config = SteadfastConfig.get_solo()
        if not config.credentials_configured:
            messages.error(request, 'Save the Steadfast API key and secret first.')
            return redirect('steadfast_dashboard')
        try:
            response = requests.get(
                f"{settings.STEADFAST_API_BASE_URL}/status_by_trackingcode/{quote(order.tracking_number, safe='')}",
                headers={'Api-Key': config.get_api_key(), 'Secret-Key': config.get_secret_key(), 'Accept': 'application/json'},
                timeout=(5, 20),
            )
            response.raise_for_status()
            data = response.json()
            delivery_status = str(data.get('delivery_status') or '').strip().lower()
            if not delivery_status:
                raise ValueError('Steadfast response did not include delivery_status.')
            previous_delivery_status = order.steadfast_delivery_status
            order.steadfast_delivery_status = delivery_status[:80]
            order.courier_status_synced_at = timezone.now()
            status_map = {
                'delivered': Order.StatusChoice.DELIVERED,
                'in_transit': Order.StatusChoice.SHIPPED,
                'out_for_delivery': Order.StatusChoice.SHIPPED,
                'picked_up': Order.StatusChoice.PICKUP,
                'pending': Order.StatusChoice.PICKUP,
                'cancelled': Order.StatusChoice.CANCELLED,
            }
            if 'return' in delivery_status:
                order.status = Order.StatusChoice.RETURNED
            elif delivery_status in status_map:
                order.status = status_map[delivery_status]
            order.save(update_fields=['steadfast_delivery_status', 'courier_status_synced_at', 'status', 'updated_at'])
            if delivery_status != previous_delivery_status:
                create_tracking_event(
                    order=order,
                    stage=OrderTrackingEvent.Stage.COURIER_STATUS,
                    title=f"Steadfast: {delivery_status.replace('_', ' ').title()}",
                    message=f"Steadfast updated your parcel status to {delivery_status.replace('_', ' ')}.",
                    tracking_code=order.tracking_number,
                    actor=request.user,
                    request=request,
                )
            messages.success(request, f'{order.order_id}: Steadfast status is {delivery_status}.')
        except (requests.RequestException, ValueError, TypeError) as exc:
            messages.error(request, f'Status sync failed ({exc.__class__.__name__}).')
        return redirect('steadfast_dashboard')


class AdminOrderListView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, ListView):
    """à¦…à§à¦¯à¦¾à¦¡à¦®à¦¿à¦¨ à¦ªà§à¦¯à¦¾à¦¨à§‡à¦²à§‡ à¦¸à¦•à¦² à¦…à¦°à§à¦¡à¦¾à¦°à§‡à¦° à¦¤à¦¾à¦²à¦¿à¦•à¦¾ à¦à¦¬à¦‚ à¦¸à§à¦Ÿà§à¦¯à¦¾à¦Ÿà¦¾à¦¸ à¦«à¦¿à¦²à§à¦Ÿà¦¾à¦°à¦¿à¦‚"""
    model = Order
    template_name = 'dashboards/admin_orders.html'
    context_object_name = 'orders'
    paginate_by = 20

    def get_queryset(self):
        qs = Order.objects.prefetch_related('items__product', 'items__product__vendor__store').select_related('user').order_by('-created_at')

        # Status tab filter
        status_filter = self.request.GET.get('status', 'all').strip().lower()
        if status_filter == 'pending':
            qs = qs.filter(status=Order.StatusChoice.PENDING)
        elif status_filter == 'confirmed':
            qs = qs.filter(status=Order.StatusChoice.CONFIRMED)
        elif status_filter == 'processing':
            qs = qs.filter(status=Order.StatusChoice.PROCESSING)
        elif status_filter == 'packaging':
            qs = qs.filter(status=Order.StatusChoice.PACKAGING)
        elif status_filter == 'ready_for_admin':
            qs = qs.filter(status=Order.StatusChoice.READY_FOR_ADMIN)
        elif status_filter == 'pickup':
            qs = qs.filter(status=Order.StatusChoice.PICKUP)
        elif status_filter == 'shipped':
            qs = qs.filter(status=Order.StatusChoice.SHIPPED)
        elif status_filter == 'delivered':
            qs = qs.filter(status=Order.StatusChoice.DELIVERED)
        elif status_filter == 'cancelled':
            qs = qs.filter(status=Order.StatusChoice.CANCELLED)
        elif status_filter == 'returned':
            qs = qs.filter(status=Order.StatusChoice.RETURNED)

        # Search query
        q = self.request.GET.get('q', '').strip()
        if q:
            qs = qs.filter(
                Q(order_id__icontains=q) |
                Q(full_name__icontains=q) |
                Q(phone_number__icontains=q) |
                Q(email__icontains=q) |
                Q(tracking_number__icontains=q) |
                Q(courier_name__icontains=q) |
                Q(items__product__title__icontains=q)
            ).distinct()

        return qs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        all_orders = Order.objects.all()

        context['total_orders_count'] = all_orders.count()
        context['count_all'] = all_orders.count()
        context['count_pending'] = all_orders.filter(status=Order.StatusChoice.PENDING).count()
        context['count_confirmed'] = all_orders.filter(status=Order.StatusChoice.CONFIRMED).count()
        context['count_processing'] = all_orders.filter(status=Order.StatusChoice.PROCESSING).count()
        context['count_packaging'] = all_orders.filter(status=Order.StatusChoice.PACKAGING).count()
        context['count_ready_for_admin'] = all_orders.filter(status=Order.StatusChoice.READY_FOR_ADMIN).count()
        context['count_pickup'] = all_orders.filter(status=Order.StatusChoice.PICKUP).count()
        context['count_shipped'] = all_orders.filter(status=Order.StatusChoice.SHIPPED).count()
        context['count_delivered'] = all_orders.filter(status=Order.StatusChoice.DELIVERED).count()
        context['count_cancelled'] = all_orders.filter(status=Order.StatusChoice.CANCELLED).count()
        context['count_returned'] = all_orders.filter(status=Order.StatusChoice.RETURNED).count()

        # Financials
        context['total_revenue'] = all_orders.filter(status=Order.StatusChoice.DELIVERED).aggregate(Sum('total_amount'))['total_amount__sum'] or Decimal('0.00')

        context['current_status'] = self.request.GET.get('status', 'all').lower()
        context['search_query'] = self.request.GET.get('q', '')
        context['active_menu'] = 'admin_order_list'
        context['title'] = 'All Orders Management'
        return context


class AdminOrderDetailView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, TemplateView):
    """à¦…à§à¦¯à¦¾à¦¡à¦®à¦¿à¦¨ à¦ªà§à¦¯à¦¾à¦¨à§‡à¦²à§‡ à¦¨à¦¿à¦°à§à¦¦à¦¿à¦·à§à¦Ÿ à¦…à¦°à§à¦¡à¦¾à¦°à§‡à¦° à¦ªà§‚à¦°à§à¦£à¦¾à¦™à§à¦— à¦¬à¦¿à¦¬à¦°à¦£ à¦“ à¦¸à§à¦Ÿà§à¦¯à¦¾à¦Ÿà¦¾à¦¸ à¦šà§‡à¦žà§à¦œà¦¾à¦°"""
    template_name = 'dashboards/admin_order_detail.html'

    def post(self, request, *args, **kwargs):
        order = get_object_or_404(Order, pk=kwargs['pk'])
        action = request.POST.get('action')
        if action == 'save_order':
            previous_status = order.status
            previous_tracking_number = order.tracking_number
            form = AdminOrderEditForm(request.POST, instance=order)
            if form.is_valid():
                form.save()
                order.total_amount = order.subtotal + order.delivery_charge + order.tax_amount - order.discount_amount
                order.save(update_fields=['total_amount', 'updated_at'])
                if order.status != previous_status or order.tracking_number != previous_tracking_number:
                    status_changed = order.status != previous_status
                    default_title = order.get_status_display() if status_changed else 'Courier tracking updated'
                    default_message = (
                        f"Your order status is now {order.get_status_display()}."
                        if status_changed else f"Your courier tracking code is {order.tracking_number or 'not available yet'}."
                    )
                    create_tracking_event(
                        order=order,
                        stage=OrderTrackingEvent.Stage.ORDER_STATUS if status_changed else OrderTrackingEvent.Stage.COURIER_STATUS,
                        title=default_title,
                        message=request.POST.get('customer_notice', '').strip() or default_message,
                        tracking_code=order.tracking_number or '',
                        actor=request.user,
                        request=request,
                    )
                messages.success(request, 'Order and customer information saved.')
            else:
                messages.error(request, 'Please correct the invalid order details and try again.')
        elif action == 'add_item':
            product = get_object_or_404(Product, pk=request.POST.get('product_id'))
            try:
                quantity = int(request.POST.get('quantity', '1'))
                price = Decimal(request.POST.get('price') or product.price)
                if quantity < 1 or price < 0:
                    raise ValueError
            except (TypeError, ValueError, InvalidOperation):
                messages.error(request, 'Enter a valid quantity and price.')
                return redirect('admin_order_detail', pk=order.pk)
            existing = order.items.filter(product=product).first()
            if existing:
                existing.quantity += quantity
                existing.price = price
                existing.save(update_fields=['quantity', 'price'])
            else:
                OrderItem.objects.create(order=order, product=product, quantity=quantity, price=price)
            messages.success(request, f'{product.title} added to the order.')
        elif action in ('update_item', 'delete_item'):
            item = get_object_or_404(OrderItem, pk=request.POST.get('item_id'), order=order)
            if action == 'delete_item':
                item.delete()
                messages.success(request, 'Product removed from the order.')
            else:
                try:
                    quantity = int(request.POST.get('quantity', '1'))
                    price = Decimal(request.POST.get('price', '0'))
                    if quantity < 1 or price < 0:
                        raise ValueError
                except (TypeError, ValueError, InvalidOperation):
                    messages.error(request, 'Enter a valid quantity and price.')
                    return redirect('admin_order_detail', pk=order.pk)
                item.quantity, item.price = quantity, price
                item.save(update_fields=['quantity', 'price'])
                messages.success(request, 'Order item updated.')
        else:
            messages.error(request, 'Unknown order action.')
            return redirect('admin_order_detail', pk=order.pk)

        if action in ('add_item', 'update_item', 'delete_item'):
            order.subtotal = sum((item.total_price for item in order.items.all()), Decimal('0.00'))
            order.total_amount = order.subtotal + order.delivery_charge + order.tax_amount - order.discount_amount
            order.save(update_fields=['subtotal', 'total_amount', 'updated_at'])
        return redirect('admin_order_detail', pk=order.pk)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        order = get_object_or_404(
            Order.objects.prefetch_related('items__product', 'items__product__vendor__store', 'returns').select_related('user'),
            pk=kwargs['pk']
        )

        initial_data = {
            'status': order.status,
            'payment_status': order.payment_status,
            'courier_name': order.courier_name,
            'tracking_number': order.tracking_number,
            'estimated_delivery_date': order.estimated_delivery_date,
            'cancel_reason': order.cancel_reason,
            'cancel_note': order.cancel_note,
        }

        context.update({
            'order': order,
            'tracking_events': order.tracking_events.select_related('created_by').all(),
            'latest_steadfast_pickup': order.steadfast_pickup_requests.first(),
            'tracking_event_choices': OrderTrackingEvent.Stage.choices,
            'can_add_tracking': True,
            'tracking_timeline': get_order_tracking_timeline(order),
            'status_form': OrderStatusUpdateForm(instance=order, initial=initial_data),
            **get_order_tracking_context(order),
            'active_menu': 'admin_order_list',
            'title': f'Order Details #{order.order_id}',
            'products': Product.objects.filter(is_active=True).order_by('title'),
            'payment_choices': Order.PaymentStatus.choices,
        })
        return context


class AdminOrderDeleteView(AdminRoleRequiredMixin, View):
    """Allow an admin to permanently delete an order from the admin orders table."""

    def post(self, request, pk):
        order = get_object_or_404(Order, pk=pk)
        order_label = order.order_id
        order.delete()
        messages.success(request, f'Order #{order_label} has been deleted.')
        return redirect('admin_order_list')


class VendorOrdersListView(VendorRoleRequiredMixin, VuxyVerticalLayoutMixin, ListView):
    """à¦¸à§‡à¦²à¦¾à¦° / à¦­à§‡à¦¨à§à¦¡à¦° à¦¡à§à¦¯à¦¾à¦¶à¦¬à§‹à¦°à§à¦¡à§‡ à¦…à¦°à§à¦¡à¦¾à¦°à§‡à¦° à¦¤à¦¾à¦²à¦¿à¦•à¦¾ à¦à¦¬à¦‚ à¦¸à§à¦Ÿà§à¦¯à¦¾à¦Ÿà¦¾à¦¸ à¦«à¦¿à¦²à§à¦Ÿà¦¾à¦°à¦¿à¦‚"""
    model = Order
    template_name = 'dashboards/vendor_orders.html'
    context_object_name = 'orders'
    paginate_by = 15

    def get_queryset(self):
        user = self.request.user
        qs = Order.objects.filter(
            items__product__vendor=user
        ).exclude(
            status=Order.StatusChoice.PENDING
        ).prefetch_related('items__product', 'items__product__vendor__store').select_related('user').distinct().order_by('-created_at')

        status_filter = self.request.GET.get('status', 'all').strip().lower()
        if status_filter == 'pending':
            qs = qs.filter(status=Order.StatusChoice.PENDING)
        elif status_filter == 'confirmed':
            qs = qs.filter(status=Order.StatusChoice.CONFIRMED)
        elif status_filter == 'processing':
            qs = qs.filter(status=Order.StatusChoice.PROCESSING)
        elif status_filter == 'packaging':
            qs = qs.filter(status=Order.StatusChoice.PACKAGING)
        elif status_filter == 'ready_for_admin':
            qs = qs.filter(status=Order.StatusChoice.READY_FOR_ADMIN)
        elif status_filter == 'pickup':
            qs = qs.filter(status=Order.StatusChoice.PICKUP)
        elif status_filter == 'shipped':
            qs = qs.filter(status=Order.StatusChoice.SHIPPED)
        elif status_filter == 'delivered':
            qs = qs.filter(status=Order.StatusChoice.DELIVERED)
        elif status_filter == 'cancelled':
            qs = qs.filter(status=Order.StatusChoice.CANCELLED)
        elif status_filter == 'returned':
            qs = qs.filter(status=Order.StatusChoice.RETURNED)

        q = self.request.GET.get('q', '').strip()
        if q:
            qs = qs.filter(
                Q(order_id__icontains=q) |
                Q(items__product__title__icontains=q)
            ).distinct()

        return qs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        vendor_orders = Order.objects.filter(items__product__vendor=user).exclude(status=Order.StatusChoice.PENDING).distinct()

        counts = vendor_orders.aggregate(
            all=Count('id'),
            pending=Count('id', filter=Q(status=Order.StatusChoice.PENDING)),
            confirmed=Count('id', filter=Q(status=Order.StatusChoice.CONFIRMED)),
            processing=Count('id', filter=Q(status=Order.StatusChoice.PROCESSING)),
            packaging=Count('id', filter=Q(status=Order.StatusChoice.PACKAGING)),
            ready_for_admin=Count('id', filter=Q(status=Order.StatusChoice.READY_FOR_ADMIN)),
            pickup=Count('id', filter=Q(status=Order.StatusChoice.PICKUP)),
            shipped=Count('id', filter=Q(status=Order.StatusChoice.SHIPPED)),
            delivered=Count('id', filter=Q(status=Order.StatusChoice.DELIVERED)),
            cancelled=Count('id', filter=Q(status=Order.StatusChoice.CANCELLED)),
            returned=Count('id', filter=Q(status=Order.StatusChoice.RETURNED)),
        )

        context['count_all'] = counts['all'] or 0
        context['count_pending'] = counts['pending'] or 0
        context['count_confirmed'] = counts['confirmed'] or 0
        context['count_processing'] = counts['processing'] or 0
        context['count_packaging'] = counts['packaging'] or 0
        context['count_ready_for_admin'] = counts['ready_for_admin'] or 0
        context['count_pickup'] = counts['pickup'] or 0
        context['count_shipped'] = counts['shipped'] or 0
        context['count_delivered'] = counts['delivered'] or 0
        context['count_cancelled'] = counts['cancelled'] or 0
        context['count_returned'] = counts['returned'] or 0

        context['current_status'] = self.request.GET.get('status', 'all').lower()
        context['search_query'] = self.request.GET.get('q', '')
        vendor_role = getattr(user, 'role', None)
        context['vendor_is_usa'] = vendor_role == Account.Role.USA_VENDOR
        context['vendor_is_bd'] = vendor_role == Account.Role.BD_VENDOR
        context['active_menu'] = 'vendor-orders'
        context['title'] = 'Seller Orders'
        return context


class VendorOrderDetailView(VendorRoleRequiredMixin, VuxyVerticalLayoutMixin, TemplateView):
    """à¦¸à§‡à¦²à¦¾à¦° à¦¡à§à¦¯à¦¾à¦¶à¦¬à§‹à¦°à§à¦¡à§‡ à¦¨à¦¿à¦°à§à¦¦à¦¿à¦·à§à¦Ÿ à¦…à¦°à§à¦¡à¦¾à¦°à§‡à¦° à¦¬à¦¿à¦¸à§à¦¤à¦¾à¦°à¦¿à¦¤ à¦“ à¦Ÿà§à¦°à§à¦¯à¦¾à¦•à¦¿à¦‚ à¦¸à§à¦Ÿà§à¦¯à¦¾à¦Ÿà¦¾à¦¸ à¦†à¦ªà¦¡à§‡à¦Ÿ"""
    template_name = 'dashboards/vendor_order_detail.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        order = get_object_or_404(
            Order.objects.filter(items__product__vendor=user).exclude(status=Order.StatusChoice.PENDING).prefetch_related('items__product').distinct(),
            pk=kwargs['pk']
        )

        role = getattr(user, 'role', None)
        is_usa_vendor = role == Account.Role.USA_VENDOR
        is_bd_vendor = role == Account.Role.BD_VENDOR
        tracking_events = order.tracking_events.select_related('created_by').all()
        if is_usa_vendor:
            tracking_events = tracking_events.exclude(stage__in=USA_VENDOR_HIDDEN_EVENT_STAGES)
        elif is_bd_vendor:
            tracking_events = tracking_events.exclude(stage__in=BD_VENDOR_HIDDEN_EVENT_STAGES)
        context.update({
            'order': order,
            'vendor_items': order.items.filter(product__vendor=user),
            'tracking_events': tracking_events,
            'tracking_event_choices': self.get_tracking_event_choices(user),
            'can_add_tracking': True,
            'vendor_is_usa': is_usa_vendor,
            'vendor_is_bd': is_bd_vendor,
            'vendor_tracking_steps': get_vendor_tracking_steps(order, role),
            **get_order_tracking_context(order),
            'active_menu': 'vendor-orders',
            'title': f'Seller Order #{order.order_id}',
        })
        return context

    @staticmethod
    def get_tracking_event_choices(user):
        role = getattr(user, 'role', None)
        if role == Account.Role.BD_VENDOR:
            allowed = {OrderTrackingEvent.Stage.BD_VENDOR_PREPARING, OrderTrackingEvent.Stage.BD_VENDOR_PACKED}
        elif role == Account.Role.USA_VENDOR:
            allowed = {OrderTrackingEvent.Stage.USA_VENDOR_PREPARING, OrderTrackingEvent.Stage.USA_VENDOR_PACKED}
        else:
            allowed = {OrderTrackingEvent.Stage.BD_VENDOR_PREPARING, OrderTrackingEvent.Stage.BD_VENDOR_PACKED, OrderTrackingEvent.Stage.USA_VENDOR_PREPARING, OrderTrackingEvent.Stage.USA_VENDOR_PACKED}
        return [(value, label) for value, label in OrderTrackingEvent.Stage.choices if value in allowed]


class OrderTrackingEventCreateView(LoginRequiredMixin, View):
    """Add a logistics milestone and its customer-facing notice to an order."""

    def post(self, request, pk):
        user = request.user
        is_admin = is_admin_user(user)
        is_vendor = is_vendor_role(getattr(user, 'role', None))
        from apps.accounts.rbac import has_role_permission
        is_warehouse = has_role_permission(user, 'wms.access') and not (is_admin or is_vendor)
        if is_admin:
            order = get_object_or_404(Order, pk=pk)
            allowed_stages = {choice for choice, _ in OrderTrackingEvent.Stage.choices}
        elif is_vendor:
            order = get_object_or_404(
                Order.objects.filter(items__product__vendor=user).distinct(), pk=pk
            )
            role = getattr(user, 'role', None)
            if role == Account.Role.BD_VENDOR:
                allowed_stages = {
                    OrderTrackingEvent.Stage.BD_VENDOR_PREPARING,
                    OrderTrackingEvent.Stage.BD_VENDOR_PACKED,
                }
            elif role == Account.Role.USA_VENDOR:
                allowed_stages = {OrderTrackingEvent.Stage.USA_VENDOR_PREPARING, OrderTrackingEvent.Stage.USA_VENDOR_PACKED}
            else:
                allowed_stages = {
                    OrderTrackingEvent.Stage.BD_VENDOR_PREPARING,
                    OrderTrackingEvent.Stage.BD_VENDOR_PACKED,
                    OrderTrackingEvent.Stage.USA_VENDOR_PREPARING,
                    OrderTrackingEvent.Stage.USA_VENDOR_PACKED,
                }
        elif is_warehouse:
            order = get_object_or_404(Order, pk=pk)
            allowed_stages = {
                OrderTrackingEvent.Stage.STEADFAST_PICKED_UP,
                OrderTrackingEvent.Stage.BD_WAREHOUSE_RECEIVED,
                OrderTrackingEvent.Stage.QC_COMPLETED,
                OrderTrackingEvent.Stage.QC_DAMAGED,
                OrderTrackingEvent.Stage.INTERNATIONAL_MANIFESTED,
                OrderTrackingEvent.Stage.INTERNATIONAL_DISPATCHED,
                OrderTrackingEvent.Stage.INTERNATIONAL_IN_TRANSIT,
                OrderTrackingEvent.Stage.CUSTOMS_CLEARANCE,
                OrderTrackingEvent.Stage.ARRIVED_USA,
                OrderTrackingEvent.Stage.USA_WAREHOUSE_RECEIVED,
                OrderTrackingEvent.Stage.USA_COURIER_PICKUP,
                OrderTrackingEvent.Stage.OUT_FOR_DELIVERY,
                OrderTrackingEvent.Stage.DELIVERED,
                OrderTrackingEvent.Stage.CUSTOM,
            }
        else:
            messages.error(request, 'You do not have permission to add tracking updates.')
            return redirect('dashboard_redirect')

        stage = request.POST.get('stage', '')
        stage_map = dict(OrderTrackingEvent.Stage.choices)
        message = request.POST.get('message', '').strip()
        if stage not in allowed_stages or not message:
            messages.error(request, 'Choose an allowed tracking stage and enter a customer notice.')
            if is_warehouse:
                return redirect('wms_dashboard')
            return redirect('vendor_order_detail' if is_vendor else 'admin_order_detail', pk=order.pk)
        title = request.POST.get('title', '').strip() or stage_map[stage]
        location = request.POST.get('location', '').strip()
        tracking_code = request.POST.get('tracking_code', '').strip()
        show_to_customer = request.POST.get('show_to_customer') == 'on'
        notify_customer = show_to_customer and request.POST.get('notify_customer') == 'on'
        create_tracking_event(
            order=order,
            stage=stage,
            title=title,
            message=message,
            location=location,
            tracking_code=tracking_code,
            actor=user,
            show_to_customer=show_to_customer,
            notify_customer=notify_customer,
            request=request,
        )
        messages.success(request, 'Tracking update was added to the order timeline.')
        if is_warehouse:
            return redirect('wms_dashboard')
        return redirect('vendor_order_detail' if is_vendor else 'admin_order_detail', pk=order.pk)


class OrderStatusUpdateView(LoginRequiredMixin, View):
    """à¦…à§à¦¯à¦¾à¦¡à¦®à¦¿à¦¨ à¦“ à¦¸à§‡à¦²à¦¾à¦° à¦•à¦°à§à¦¤à§ƒà¦• à¦…à¦°à§à¦¡à¦¾à¦° à¦¸à§à¦Ÿà§à¦¯à¦¾à¦Ÿà¦¾à¦¸ à¦à¦¬à¦‚ à¦Ÿà§à¦°à§à¦¯à¦¾à¦•à¦¿à¦‚ à¦¤à¦¥à§à¦¯ à¦ªà¦°à¦¿à¦¬à¦°à§à¦¤à¦¨à§‡à¦° à¦¸à¦¾à¦°à§à¦¬à¦œà¦¨à§€à¦¨ à¦à¦¨à§à¦¡à¦ªà¦¯à¦¼à§‡à¦¨à§à¦Ÿ"""
    def post(self, request, pk):
        is_admin = is_admin_user(request.user)
        user_role = getattr(request.user, 'role', None)
        is_seller = is_vendor_role(user_role)

        if not (is_admin or is_seller):
            messages.error(request, "Permission denied.")
            return redirect('dashboard_redirect')

        if is_admin:
            order = get_object_or_404(Order, pk=pk)
        else:
            order = get_object_or_404(Order.objects.filter(items__product__vendor=request.user).exclude(status=Order.StatusChoice.PENDING).distinct(), pk=pk)

        new_status = request.POST.get('status')
        previous_status = order.status
        previous_tracking_number = order.tracking_number
        new_payment_status = request.POST.get('payment_status')
        courier_name = request.POST.get('courier_name') or request.POST.get('courier_select')
        tracking_number = request.POST.get('tracking_number')
        estimated_delivery_date = request.POST.get('estimated_delivery_date')
        cancel_reason = request.POST.get('cancel_reason')
        cancel_note = request.POST.get('cancel_note')

        if new_status and new_status in dict(Order.StatusChoice.choices):
            seller_transitions = {
                Order.StatusChoice.PROCESSING: Order.StatusChoice.PACKAGING,
                Order.StatusChoice.PACKAGING: Order.StatusChoice.READY_FOR_ADMIN,
            }
            admin_transitions = {
                Order.StatusChoice.PENDING: Order.StatusChoice.PROCESSING,
                Order.StatusChoice.READY_FOR_ADMIN: Order.StatusChoice.CONFIRMED,
                Order.StatusChoice.CONFIRMED: Order.StatusChoice.PICKUP,
                Order.StatusChoice.PICKUP: Order.StatusChoice.SHIPPED,
                Order.StatusChoice.SHIPPED: Order.StatusChoice.DELIVERED,
            }
            allowed_next = seller_transitions.get(order.status) if is_seller and not is_admin else admin_transitions.get(order.status)
            can_cancel = is_admin and new_status == Order.StatusChoice.CANCELLED and order.status in {
                Order.StatusChoice.PENDING, Order.StatusChoice.PROCESSING,
                Order.StatusChoice.PACKAGING, Order.StatusChoice.READY_FOR_ADMIN,
                Order.StatusChoice.CONFIRMED,
            }
            if new_status != order.status and new_status != allowed_next and not can_cancel:
                messages.error(request, 'This order stage cannot be set by your role at this point.')
                return redirect('vendor_order_detail' if is_seller else 'admin_order_detail', pk=order.pk)
            order.status = new_status
            if new_status == Order.StatusChoice.CANCELLED:
                order.cancelled_at = timezone.now()
                if cancel_reason:
                    order.cancel_reason = cancel_reason
                if cancel_note:
                    order.cancel_note = cancel_note

        if is_admin and new_payment_status and new_payment_status in dict(Order.PaymentStatus.choices):
            order.payment_status = new_payment_status

        if is_admin and courier_name is not None:
            order.courier_name = courier_name.strip()

        if is_admin and tracking_number is not None:
            order.tracking_number = tracking_number.strip()

        if is_admin and estimated_delivery_date:
            try:
                order.estimated_delivery_date = estimated_delivery_date
            except Exception:
                pass

        order.save()

        status_changed = bool(new_status and new_status in dict(Order.StatusChoice.choices) and new_status != previous_status)
        tracking_changed = order.tracking_number != previous_tracking_number
        if status_changed or tracking_changed:
            notice = request.POST.get('customer_notice', '').strip()
            if not notice:
                notice = (
                    f"Your order status is now {order.get_status_display()}."
                    if status_changed else f"Your courier tracking code is {order.tracking_number or 'not available yet'}."
                )
            create_tracking_event(
                order=order,
                stage=OrderTrackingEvent.Stage.ORDER_STATUS if status_changed else OrderTrackingEvent.Stage.COURIER_STATUS,
                title=order.get_status_display() if status_changed else 'Courier tracking updated',
                message=notice,
                tracking_code=order.tracking_number or '',
                actor=request.user,
                request=request,
            )

        # à¦¸à§à¦¬à§Ÿà¦‚à¦•à§à¦°à¦¿à§Ÿ à¦•à¦®à¦¿à¦¶à¦¨ à¦¹à¦¿à¦¸à¦¾à¦¬ (Delivered à¦…à¦¥à¦¬à¦¾ Confirmed à¦…à¦°à§à¦¡à¦¾à¦°à§‡à¦° à¦œà¦¨à§à¦¯)
        if new_status in [Order.StatusChoice.DELIVERED, Order.StatusChoice.CONFIRMED]:
            try:
                from apps.vendor.utils import process_order_commissions
                process_order_commissions(order)
            except Exception:
                pass

        # SMS Notification trigger on milestone stages (optional/graceful)
        if order.shipping_country == 'BD' and new_status in [Order.StatusChoice.CONFIRMED, Order.StatusChoice.SHIPPED, Order.StatusChoice.DELIVERED] and order.phone_number:
            try:
                status_msg_map = {
                    Order.StatusChoice.CONFIRMED: f"Your order #{order.order_id} has been confirmed.",
                    Order.StatusChoice.SHIPPED: f"Your order #{order.order_id} has been shipped.",
                    Order.StatusChoice.DELIVERED: f"Your order #{order.order_id} has been delivered. Thank you!",
                }
                # If custom SMS is configured, it will send; otherwise fails silently
                send_custom_sms(order.phone_number, 'order_status', {'msg': status_msg_map.get(new_status, '')})
            except Exception:
                pass

        is_ajax = request.headers.get('x-requested-with') == 'XMLHttpRequest'
        if is_ajax:
            return JsonResponse({
                'success': True,
                'message': f"Order #{order.order_id} status updated to {order.get_status_display()}.",
                'status': order.status,
                'status_display': order.get_status_display(),
                'payment_status': order.payment_status,
            })

        next_url = request.POST.get('next') or request.META.get('HTTP_REFERER')
        if next_url:
            return redirect(next_url)
        if is_admin:
            return redirect('admin_order_detail', pk=order.pk)
        return redirect('vendor_order_detail', pk=order.pk)


class OrderTrackingDisplaySettingsView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, TemplateView):
    template_name = 'dashboards/admin_order_tracking_settings.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update({
            'tracking_settings': OrderTrackingSettings.get_solo(),
            'order_status_choices': [choice for choice in Order.StatusChoice.choices
                                     if choice[0] in [Order.StatusChoice.PENDING, Order.StatusChoice.PROCESSING,
                                        Order.StatusChoice.PACKAGING, Order.StatusChoice.READY_FOR_ADMIN,
                                        Order.StatusChoice.CONFIRMED, Order.StatusChoice.PICKUP,
                                        Order.StatusChoice.DELIVERED]],
            'event_stage_choices': OrderTrackingEvent.Stage.choices,
            'title': 'Customer Tracking Page Settings',
        })
        return context

    def post(self, request, *args, **kwargs):
        allowed_statuses = {value for value, _ in Order.StatusChoice.choices}
        allowed_stages = {value for value, _ in OrderTrackingEvent.Stage.choices}
        statuses = [value for value in request.POST.getlist('visible_order_statuses') if value in allowed_statuses]
        stages = [value for value in request.POST.getlist('visible_event_stages') if value in allowed_stages]
        config = OrderTrackingSettings.get_solo()
        config.visible_order_statuses = statuses
        config.visible_event_stages = stages
        config.updated_by = request.user
        config.save()
        messages.success(request, 'Customer tracking page visibility settings saved.')
        return redirect('order_tracking_settings')


class AdminDeliverySettingsView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, TemplateView):
    """Admin Dashboard control for Global Delivery Charges & Weight/Carton Surcharge."""
    template_name = 'dashboards/admin_delivery_settings.html'

    def get_context_data(self, **kwargs):
        from apps.products.models import ShippingRatePlan
        context = super().get_context_data(**kwargs)
        d_settings, _ = DeliverySettings.objects.get_or_create(pk=1)
        context.update({
            'd_settings': d_settings,
            'rate_plans': ShippingRatePlan.objects.all(),
            'title': 'Delivery & Weight Settings',
        })
        return context

    def post(self, request, *args, **kwargs):
        from apps.products.models import ShippingRatePlan

        action = request.POST.get('action', 'save_global')
        if action == 'create_plan':
            name = request.POST.get('plan_name', '').strip()
            zone = request.POST.get('shipping_zone', 'bd_to_usa')
            try:
                weight_from = Decimal(request.POST.get('weight_from_kg', '0').strip())
                weight_to = Decimal(request.POST.get('weight_to_kg', '1').strip())
                base = Decimal(request.POST.get('base_charge_usd', '15').strip())
            except Exception:
                messages.error(request, 'Please enter valid numbers.')
                return redirect('admin_delivery_settings')
            if not name:
                messages.error(request, 'Please enter a rate plan name (e.g. 10kg Bulk Rate).')
                return redirect('admin_delivery_settings')
            if weight_to <= weight_from or weight_to <= 0:
                messages.error(request, 'Ending weight must be more than starting weight.')
                return redirect('admin_delivery_settings')
            ShippingRatePlan.objects.create(
                name=name,
                shipping_zone=zone if zone in ('bd_to_usa', 'usa_domestic') else 'bd_to_usa',
                weight_from_kg=weight_from,
                weight_to_kg=weight_to,
                base_charge_usd=base,
            )
            messages.success(request, f"Shipping rate plan '{name}' created! Now available in product upload.")
            return redirect('admin_delivery_settings')

        if action == 'delete_plan':
            plan = ShippingRatePlan.objects.filter(pk=request.POST.get('plan_id')).first()
            if plan:
                plan.delete()
                messages.info(request, 'Shipping rate plan deleted.')
            return redirect('admin_delivery_settings')

        d_settings, _ = DeliverySettings.objects.get_or_create(pk=1)

        def _dec(name, default):
            raw = request.POST.get(name, '').strip()
            try:
                return Decimal(raw) if raw != '' else default
            except Exception:
                return default

        d_settings.inside_dhaka_charge = _dec('inside_dhaka_charge', d_settings.inside_dhaka_charge)
        d_settings.outside_dhaka_charge = _dec('outside_dhaka_charge', d_settings.outside_dhaka_charge)
        d_settings.free_weight_limit_kg = _dec('free_weight_limit_kg', d_settings.free_weight_limit_kg)
        d_settings.extra_per_kg_inside_dhaka = _dec('extra_per_kg_inside_dhaka', d_settings.extra_per_kg_inside_dhaka)
        d_settings.extra_per_kg_outside_dhaka = _dec('extra_per_kg_outside_dhaka', d_settings.extra_per_kg_outside_dhaka)
        d_settings.bdt_per_usd_rate = _dec('bdt_per_usd_rate', d_settings.bdt_per_usd_rate)
        d_settings.usa_domestic_base_charge_usd = _dec('usa_domestic_base_charge_usd', d_settings.usa_domestic_base_charge_usd)
        d_settings.usa_domestic_per_kg_usd = _dec('usa_domestic_per_kg_usd', d_settings.usa_domestic_per_kg_usd)
        d_settings.bd_to_usa_base_charge_usd = _dec('bd_to_usa_base_charge_usd', d_settings.bd_to_usa_base_charge_usd)
        d_settings.bd_to_usa_per_kg_usd = _dec('bd_to_usa_per_kg_usd', d_settings.bd_to_usa_per_kg_usd)
        d_settings.save()
        messages.success(request, 'Delivery & weight/carton settings saved successfully.')
        return redirect('admin_delivery_settings')



class AdminUSAZoneRatesView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, TemplateView):
    """Admin view to inspect and edit USA Zone A/B/C shipping rates."""
    template_name = 'dashboards/usa_zone_rates.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        rates = get_usa_zone_rates()
        state_taxes = rates.get('state_taxes', {})
        context.update({
            'title': 'USA Zone Shipping Rates',
            'active_menu': 'usa_zone_rates',
            'zones_list': [
                {'code': 'A', **rates['A']},
                {'code': 'B', **rates['B']},
                {'code': 'C', **rates['C']},
            ],
            'state_taxes_list': [
                {'state': k, 'rate': v}
                for k, v in sorted(state_taxes.items())
            ],
        })
        return context

    def post(self, request, *args, **kwargs):
        import copy
        if request.POST.get('action') == 'reset':
            defaults = copy.deepcopy(DEFAULT_USA_ZONE_RATES)
            defaults['state_taxes'] = {}
            save_usa_zone_rates(defaults)
            messages.success(request, 'USA Zone shipping rates reset to defaults.')
            return redirect('usa_zone_rates')

        rates = get_usa_zone_rates()
        for code in ('A', 'B', 'C'):
            rates[code]['states'] = request.POST.get(f'states_{code}', rates[code]['states']).strip().upper()
            rates[code]['eta'] = request.POST.get(f'eta_{code}', rates[code]['eta']).strip()
            for field in ('under_1lb', 'up_to_3lb', 'over_3lb'):
                raw = request.POST.get(f'{field}_{code}', '').strip()
                try:
                    val = Decimal(raw)
                    if val < 0:
                        raise ValueError()
                    rates[code][field] = f'{val:.2f}'
                except Exception:
                    messages.error(request, f'Invalid dollar amount for Zone {code} ({field}).')
                    return redirect('usa_zone_rates')
            raw_tax = request.POST.get(f'tax_rate_{code}', rates[code].get('tax_rate', '0.00')).strip() or '0.00'
            try:
                tax_val = Decimal(raw_tax)
                if tax_val < 0 or tax_val > 15:
                    raise ValueError()
            except Exception:
                messages.error(request, f'Tax rate for Zone {code} must be between 0.00 and 15.00.')
                return redirect('usa_zone_rates')
            rates[code]['tax_rate'] = f'{tax_val:.2f}'

        state_codes = request.POST.getlist('state_tax_code')
        state_rates = request.POST.getlist('state_tax_rate')
        parsed_state_taxes = {}
        for sc, sr in zip(state_codes, state_rates):
            st_code = (sc or '').strip().upper()
            st_rate_raw = (sr or '').strip()
            if not st_code and not st_rate_raw:
                continue
            if not st_code or len(st_code) > 10:
                messages.error(request, f'Invalid US state code "{sc}". Use 2-letter codes like NY, NJ, CA.')
                return redirect('usa_zone_rates')
            try:
                st_rate_val = Decimal(st_rate_raw or '0.00')
                if st_rate_val < 0 or st_rate_val > 15:
                    raise ValueError()
            except Exception:
                messages.error(request, f'Tax rate for {st_code} must be between 0.00 and 15.00.')
                return redirect('usa_zone_rates')
            parsed_state_taxes[st_code] = f'{st_rate_val:.2f}'
        rates['state_taxes'] = parsed_state_taxes

        save_usa_zone_rates(rates)
        messages.success(request, 'USA Zone shipping rates updated successfully!')
        return redirect('usa_zone_rates')


class AdminUnitConverterView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, TemplateView):
    """Admin Dashboard tool: USD <-> BDT and kg <-> lbs converter."""

    template_name = 'dashboards/admin_unit_converter.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        d_settings, _ = DeliverySettings.objects.get_or_create(pk=1)
        context.update({
            'title': 'Currency & Weight Converter',
            'active_menu': 'admin_unit_converter',
            'bdt_per_usd_rate': d_settings.bdt_per_usd_rate,
        })
        return context

    def post(self, request, *args, **kwargs):
        d_settings, _ = DeliverySettings.objects.get_or_create(pk=1)
        raw = request.POST.get('bdt_per_usd_rate', '').strip()
        try:
            rate = Decimal(raw)
            if rate <= 0:
                raise ValueError()
        except Exception:
            messages.error(request, 'Please enter a valid USD rate greater than 0.')
            return redirect('admin_unit_converter')
        d_settings.bdt_per_usd_rate = rate
        d_settings.save()
        messages.success(request, f'USD rate updated to 1 USD = {rate} BDT.')
        return redirect('admin_unit_converter')
