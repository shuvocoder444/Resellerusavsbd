import json
import os
import re
import requests
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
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
from django.views.decorators.http import require_http_methods, require_POST
from django.views.generic import ListView, TemplateView

from apps.accounts.models import Account, PhoneOTP
from apps.accounts.rbac import is_vendor_role
from apps.accounts.views import VuxyVerticalLayoutMixin, is_admin_user
from apps.orders.forms import (
    AdminOrderEditForm,
    CheckoutForm,
    CouponForm,
    GlobalDeliverySettingsForm,
    SellerDeliverySettingsForm,
)
from apps.orders.models import (Cart, CartItem, Coupon, Order, OrderItem,
                                OrderTrackingEvent, OrderTrackingSettings, SteadfastConfig,
                                SteadfastPickupRequest)
from apps.orders.tracking import create_tracking_event
from apps.products.models import Category, DeliverySettings, Product, ProductVariant
from apps.setting.utils import clean_bangladeshi_phone, generate_and_send_otp, send_custom_sms
from web_project.template_helpers.theme import TemplateHelper


def get_frontend_layout_context(request=None, base_context=None):
    """
    গ্লোবাল লেআউট কনটেক্সট তৈরি করার ফাংশন (TemplateLayout ছাড়া)
    """
    if base_context is None:
        base_context = {}

    context = base_context.copy()

    # ফ্রন্টএন্ড লেআউটের জন্য প্রয়োজনীয় প্যারামিটারগুলো যুক্ত করা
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
            fulfillment_route = 'BD & USA vendors → warehouse/QC → international cargo → USA warehouse → USA courier → customer'
        elif 'BD' in vendor_countries:
            fulfillment_route = 'BD vendor → BD warehouse/QC → BD-to-USA cargo → USA warehouse → USA courier → customer'
        else:
            fulfillment_route = 'USA vendor / USA warehouse → USA courier → customer'
    else:
        fulfillment_route = 'Vendor → local warehouse / courier → customer'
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
    status_steps = [
        ('pending', 'Order Placed', 'Order received'),
        ('processing', 'Processing', 'Sent to seller'),
        ('packaging', 'Seller Packaging', 'Seller prepares products'),
        ('ready_for_admin', 'Sent to Admin', 'Seller completed fulfillment'),
        ('confirmed', 'Admin Confirmed', 'Order verified by admin'),
        ('pickup', 'Pickup', 'Ready for Steadfast rider pickup'),
    ]
    stage = OrderTrackingEvent.Stage
    vendor_countries = set(order.items.filter(product__vendor__store__isnull=False).values_list(
        'product__vendor__store__country', flat=True
    ))
    is_bd_to_usa = order.shipping_country == 'US' and 'BD' in vendor_countries
    event_codes = ([
        stage.STEADFAST_PICKUP_REQUESTED,
        stage.STEADFAST_PICKED_UP,
        stage.BD_WAREHOUSE_RECEIVED,
        stage.QC_COMPLETED,
        stage.INTERNATIONAL_MANIFESTED,
        stage.INTERNATIONAL_DISPATCHED,
        stage.INTERNATIONAL_IN_TRANSIT,
        stage.CUSTOMS_CLEARANCE,
        stage.ARRIVED_USA,
        stage.USA_WAREHOUSE_RECEIVED,
        stage.USA_COURIER_PICKUP,
        stage.OUT_FOR_DELIVERY,
    ] if is_bd_to_usa else [
        stage.USA_VENDOR_PACKED,
        stage.USA_COURIER_PICKUP,
        stage.OUT_FOR_DELIVERY,
    ])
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

    status_order = [code for code, _, _ in status_steps] + ['shipped', 'delivered']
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
        if step['kind'] == 'status' and step['code'] in tracking_settings.visible_order_statuses:
            visible_steps.append(step)
        elif step['kind'] == 'event' and step['code'] in tracking_settings.visible_event_stages:
            visible_steps.append(step)
    return visible_steps


def calculate_cart_totals(cart, delivery_zone='inside', coupon_code=None):
    """
    ২ স্তরের ফ্রি ডেলিভারি (প্রোডাক্ট-লেভেল এবং সেলার-লেভেল)
    এবং কুপন ডিসকাউন্ট হিসাব করার কেন্দ্রীয় ফাংশন।
    """
    items = list(cart.items.select_related('product', 'product__vendor', 'product__vendor__store', 'variant').all())
    subtotal = sum(item.total_price for item in items)

    # সেলার অনুযায়ী আইটেম গ্রুপ করা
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
    for seller_id, s_data in seller_items.items():
        seller = s_data['seller']
        s_subtotal = s_data['seller_subtotal']
        store = getattr(seller, 'store', None) if seller else None

        # ১. প্রোডাক্ট-লেভেল ফ্রি ডেলিভারি চেক
        non_free_item_charges = []
        for item in s_data['items']:
            prod = item.product
            threshold = prod.free_delivery_threshold or Decimal('0.00')
            item_is_free = prod.is_free_delivery or (
                threshold > 0 and item.total_price >= threshold
            )
            if not item_is_free:
                charge = (
                    prod.effective_delivery_charge_inside_dhaka
                    if delivery_zone == 'inside'
                    else prod.effective_delivery_charge_outside_dhaka
                )
                non_free_item_charges.append(charge or Decimal('0.00'))

        # ২. সেলার/স্টোর-লেভেল ফ্রি ডেলিভারি চেক (যেমন: সেলার থেকে ২০০ টাকার অর্ডার)
        seller_free = False
        if store and store.free_delivery_enabled:
            min_amount = store.free_delivery_min_order_amount or Decimal('0.00')
            if min_amount <= 0 or s_subtotal >= min_amount:
                seller_free = True
            else:
                needed = min_amount - s_subtotal
                seller_name = store.name or (seller.username if seller else "Seller")
                free_delivery_messages.append(f"Spend ৳{needed:,.2f} more from {seller_name} to get free delivery!")

        if not non_free_item_charges or seller_free:
            s_data['delivery_fee'] = Decimal('0.00')
            s_data['is_free'] = True
        else:
            # A seller's products are treated as one shipment; use its highest item rate.
            s_delivery = max(non_free_item_charges)
            s_data['delivery_fee'] = s_delivery
            s_data['is_free'] = False
            total_delivery_charge += s_delivery

    if not items:
        total_delivery_charge = Decimal('0.00')

    # শিপিং ওজন ও কার্টনের মাপ হিসাব (Actual Weight vs Volumetric Weight)
    from apps.products.models import DeliverySettings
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
        total_actual_weight_kg += (unit_actual * qty)
        total_volumetric_weight_kg += (unit_vol * qty)

    total_actual_weight_kg = total_actual_weight_kg.quantize(Decimal('0.001'))
    total_volumetric_weight_kg = total_volumetric_weight_kg.quantize(Decimal('0.001'))
    total_chargeable_weight_kg = max(total_actual_weight_kg, total_volumetric_weight_kg)
    carton_summary = ", ".join(carton_parts[:6])[:255]

    weight_surcharge = Decimal('0.00')
    d_settings = DeliverySettings.objects.first()
    bdt_per_usd = (d_settings.bdt_per_usd_rate if d_settings and d_settings.bdt_per_usd_rate else Decimal('120.00'))

    if items and delivery_zone in ('usa_domestic', 'bd_to_usa'):
        limit_kg = (d_settings.free_weight_limit_kg if d_settings else None) or Decimal('1.00')
        if delivery_zone == 'usa_domestic':
            base_usd = (d_settings.usa_domestic_base_charge_usd if d_settings else Decimal('8.00'))
            per_kg_usd = (d_settings.usa_domestic_per_kg_usd if d_settings else Decimal('2.50'))
        else:
            base_usd = (d_settings.bd_to_usa_base_charge_usd if d_settings else Decimal('15.00'))
            per_kg_usd = (d_settings.bd_to_usa_per_kg_usd if d_settings else Decimal('12.00'))

        # If product(s) have a custom ShippingRatePlan selected, use the plan matching the product
        custom_plan = next(
            (
                item.product.shipping_rate_plan
                for item in items
                if getattr(item.product, 'shipping_rate_plan', None) and item.product.shipping_rate_plan.is_active
            ),
            None,
        )
        if custom_plan:
            limit_kg = custom_plan.weight_slab_kg
            base_usd = custom_plan.base_charge_usd
            per_kg_usd = custom_plan.extra_per_kg_usd

        extra_kg = max(Decimal('0.000'), total_chargeable_weight_kg - limit_kg)
        surcharge_usd = (extra_kg * per_kg_usd).quantize(Decimal('0.01'))
        total_delivery_usd = (base_usd + surcharge_usd).quantize(Decimal('0.01'))
        weight_surcharge = (surcharge_usd * bdt_per_usd).quantize(Decimal('0.01'))
        total_delivery_charge = (total_delivery_usd * bdt_per_usd).quantize(Decimal('0.01'))
    elif items and total_delivery_charge > 0 and d_settings:
        limit_kg = d_settings.free_weight_limit_kg or Decimal('1.00')
        per_kg = (
            d_settings.extra_per_kg_inside_dhaka
            if delivery_zone == 'inside'
            else d_settings.extra_per_kg_outside_dhaka
        ) or Decimal('0.00')
        if per_kg > 0 and total_chargeable_weight_kg > limit_kg:
            extra_kg = total_chargeable_weight_kg - limit_kg
            weight_surcharge = (extra_kg * per_kg).quantize(Decimal('0.01'))
            total_delivery_charge += weight_surcharge

    # কুপন ডিসকাউন্ট হিসাব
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

    grand_total = max(Decimal('0.00'), subtotal + total_delivery_charge - discount_amount)

    # পণ্যের রেগুলার মূল্য ও মোট সেভিংস হিসাব (প্রোডাক্ট ছাড় + কুপন ছাড়)
    total_regular_amount = sum(
        ((item.unit_old_price or item.unit_price) * item.quantity)
        for item in items
    )
    total_item_savings = sum(item.total_discount_amount for item in items)
    total_savings = total_item_savings + discount_amount
    total_savings_percent = 0
    if total_regular_amount > 0 and total_savings > 0:
        total_savings_percent = int(round((total_savings / total_regular_amount) * 100))

    subtotal_usd = (subtotal / bdt_per_usd).quantize(Decimal('0.01')) if bdt_per_usd > 0 else Decimal('0.00')
    delivery_charge_usd = (total_delivery_charge / bdt_per_usd).quantize(Decimal('0.01')) if bdt_per_usd > 0 else Decimal('0.00')
    grand_total_usd = (grand_total / bdt_per_usd).quantize(Decimal('0.01')) if bdt_per_usd > 0 else Decimal('0.00')

    return {
        'items': items,
        'subtotal': subtotal,
        'subtotal_usd': subtotal_usd,
        'delivery_charge': total_delivery_charge,
        'delivery_charge_usd': delivery_charge_usd,
        'weight_surcharge': weight_surcharge,
        'total_actual_weight_kg': total_actual_weight_kg,
        'total_volumetric_weight_kg': total_volumetric_weight_kg,
        'total_chargeable_weight_kg': total_chargeable_weight_kg,
        'carton_summary': carton_summary,
        'bdt_per_usd_rate': bdt_per_usd,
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

def add_to_cart(request, product_id):
    product = get_object_or_404(Product, pk=product_id, is_active=True)
    cart = get_or_create_cart(request)

    qty = 1
    if request.method == 'POST':
        try:
            qty = max(1, int(request.POST.get('quantity', 1)))
        except (ValueError, TypeError):
            qty = 1

    # ভ্যারিয়েন্ট নির্ণয় (Color / Size)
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

    # স্টক চেক: ভ্যারিয়েন্ট স্টক অগ্রাধিকার পাবে
    effective_stock = variant.stock if (variant and variant.stock is not None) else product.stock_qty
    is_in_stock = (variant.stock is None or variant.stock > 0) if variant else product.is_in_stock

    if not is_in_stock or (effective_stock is not None and effective_stock < 1):
        messages.error(request, "This product/variant is currently out of stock.")
        return redirect(request.META.get('HTTP_REFERER') or reverse('public_product_list'))
    if effective_stock is not None and qty > effective_stock:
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

    with transaction.atomic():
        cart_item, created = CartItem.objects.get_or_create(
            cart=cart,
            product=product,
            variant=variant,
            size_name=selected_size,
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

    is_ajax = (
        request.headers.get('x-requested-with') == 'XMLHttpRequest'
        or 'application/json' in request.headers.get('Accept', '')
    )
    if is_ajax:
        return JsonResponse({
            'success': True,
            'message': f'{product.title} added to cart.',
            'product_title': product.title,
            'cart_count': total_cart_qty,
            'cart_url': cart_url,
        })

    # কার্ট পেজের সঠিক লিংকের জন্য 'cart' নেম ব্যবহার করা হয়েছে (আপনার urls.py অনুযায়ী নাম মিলবে)
    success_msg = mark_safe(f'{product.title} added to cart. <a href="{cart_url}" class="btn btn-sm btn-outline-success ms-3 fw-bold px-3 py-1">View Cart</a>')
    messages.success(request, success_msg)

    next_url = request.POST.get('next') or request.GET.get('next') or request.META.get('HTTP_REFERER') or reverse_lazy('cart')
    return redirect(next_url)


def remove_from_cart(request, item_id):
    cart_item = get_object_or_404(CartItem, pk=item_id, cart=get_or_create_cart(request))
    cart_item.delete()
    messages.success(request, "Item removed from cart.")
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
        totals = calculate_cart_totals(
            cart,
            delivery_zone=delivery_zone_for_district(location.get('district')),
            coupon_code=request.session.get('applied_coupon_code'),
        )
        return JsonResponse({
            'status': 'success',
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







def send_checkout_otp_view(request):
    """চেকআউটে ফোন নাম্বারে রিয়েল SMS গেটওয়ে দিয়ে OTP পাঠানো"""
    if request.method != 'POST':
        return JsonResponse({'status': 'error', 'message': 'Invalid request method.'}, status=400)

    try:
        data = json.loads(request.body)
        raw_phone = data.get('phone', '')
        clean_11, _ = clean_bangladeshi_phone(raw_phone)

        if len(clean_11) != 11 or not clean_11.startswith('01'):
            return JsonResponse({'status': 'error', 'message': 'Please enter a valid 11-digit phone number.'})

        success, response_msg, otp = generate_and_send_otp(clean_11)

        if success:
            request.session['checkout_phone'] = clean_11
            return JsonResponse({'status': 'success', 'message': 'OTP sent successfully.'})
        else:
            return JsonResponse({'status': 'error', 'message': f"Failed to send SMS: {response_msg}"})

    except Exception as e:
        return JsonResponse({'status': 'error', 'message': f"Error: {e!s}"}, status=500)


def verify_checkout_otp_view(request):
    """PhoneOTP মডেলের সাথে ওটিপি ভ্যালিডেশন"""
    if request.method != 'POST':
        return JsonResponse({'status': 'error', 'message': 'Invalid request method.'}, status=400)

    try:
        data = json.loads(request.body)
        clean_11, _ = clean_bangladeshi_phone(data.get('phone', ''))
        entered_otp = str(data.get('otp', '')).strip()

        # PhoneOTP ডাটাবেজ থেকে চেক
        otp_record = PhoneOTP.objects.filter(phone=clean_11, otp=entered_otp).first()

        if otp_record:
            request.session['checkout_otp_verified'] = True
            request.session['checkout_verified_phone'] = clean_11
            return JsonResponse({'status': 'success', 'message': 'OTP verified successfully.'})

        return JsonResponse({'status': 'error', 'message': 'Invalid or expired OTP code!'})

    except Exception as e:
        return JsonResponse({'status': 'error', 'message': f"Error: {e!s}"}, status=500)

def checkout_view(request):
    from apps.accounts.models import EmailVerificationOTP
    from apps.setting.models import EmailOTPSettings

    cart = get_or_create_cart(request)
    if not cart.items.exists():
        messages.error(request, "Your cart is empty.")
        return redirect('public_product_list')

    email_otp_settings = EmailOTPSettings.get_solo()
    require_checkout_email_otp = (
        not request.user.is_authenticated and email_otp_settings.email_otp_enabled
    )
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

            # ইউজার লগইন না থাকলে ওটিপি ভেরিফিকেশন যাচাই ও অটো একাউন্ট তৈরি
            if not user:
                is_verified = request.session.get('checkout_otp_verified', False)
                verified_phone = request.session.get('checkout_verified_phone')

                if not (is_verified and verified_phone == clean_11):
                    messages.error(request, "Phone number was not verified. Please try again.")
                    return redirect('checkout')

                full_name = form.cleaned_data.get('full_name', '').strip()
                email = form.cleaned_data.get('email', '').strip()

                with transaction.atomic():
                    # ফোন নাম্বার দিয়ে পূর্বে ইউজার আছে কিনা দেখা
                    existing_user = Account.objects.filter(phone_number=clean_11).first() or \
                                    Account.objects.filter(username=clean_11).first()

                    if require_checkout_email_otp and existing_user:
                        if existing_user.is_active:
                            user = existing_user
                            login(request, user, backend='django.contrib.auth.backends.ModelBackend')
                        elif (
                            (existing_user.email or '').casefold() == email.casefold()
                            and EmailVerificationOTP.objects.filter(user=existing_user).exists()
                        ):
                            user = existing_user
                            pending_email_user = existing_user
                        else:
                            user = None
                    elif require_checkout_email_otp and Account.objects.filter(email__iexact=email).exists():
                        # Do not silently link a verified email to a different phone account.
                        user = None
                    elif existing_user:
                        user = existing_user
                        login(request, user, backend='django.contrib.auth.backends.ModelBackend')
                    else:
                        generated_password = get_random_string(10)
                        first_name = full_name.split(' ')[0] if full_name else ''
                        last_name = ' '.join(full_name.split(' ')[1:]) if len(full_name.split(' ')) > 1 else ''

                        user = Account.objects.create_user(
                            username=clean_11,
                            email=email,
                            password=generated_password,
                            role=getattr(Account.Role, 'CUSTOMER', 'CUSTOMER'),
                            phone_number=clean_11,
                            first_name=first_name,
                            last_name=last_name,
                            is_active=not require_checkout_email_otp,
                        )
                        if require_checkout_email_otp:
                            pending_email_user = user
                            new_email_otp_user = True

                        # নতুন ইউজারকে রেজিস্ট্রেশন এসএমএস পাঠানো
                        try:
                            send_custom_sms(clean_11, 'reg', {'name': full_name or clean_11, 'phone': clean_11})
                        except Exception:
                            pass

                        if not require_checkout_email_otp:
                            # ইউজারকে সরাসরি লগইন করানো
                            login(request, user, backend='django.contrib.auth.backends.ModelBackend')

                # সেশন ডাটা রিসেট ও OTP রেকর্ড ডিলিট
                PhoneOTP.objects.filter(phone=clean_11).delete()
                request.session.pop('checkout_otp_verified', None)
                request.session.pop('checkout_verified_phone', None)
                request.session.pop('checkout_phone', None)

            # ডেলিভারি জোন ও টোটাল হিসাব
            shipping_country = form.cleaned_data.get('shipping_country') or 'US'
            if shipping_country == 'US':
                delivery_zone = form.cleaned_data.get('shipping_zone_type') or 'usa_domestic'
                if delivery_zone not in ('usa_domestic', 'bd_to_usa'):
                    delivery_zone = 'usa_domestic'
            else:
                delivery_zone = delivery_zone_for_district(form.cleaned_data.get('district'))
            totals = calculate_cart_totals(cart, delivery_zone=delivery_zone, coupon_code=coupon_code)

            # অর্ডার তৈরি (USA / BD ঠিকানা ও ওজনসহ)
            with transaction.atomic():
                order = Order.objects.create(
                    user=user,
                    shipping_country=shipping_country,
                    shipping_zone_type=delivery_zone,
                    us_state=form.cleaned_data.get('us_state', '').strip(),
                    us_city=form.cleaned_data.get('us_city', '').strip(),
                    us_zip_code=form.cleaned_data.get('us_zip_code', '').strip(),
                    district=form.cleaned_data.get('district'),
                    thana=form.cleaned_data.get('thana'),
                    shipping_address=form.cleaned_data.get('shipping_address'),
                    phone_number=clean_11 or raw_phone,
                    email=form.cleaned_data.get('email') or (user.email if user else None),
                    subtotal=totals['subtotal'],
                    delivery_charge=totals['delivery_charge'],
                    weight_surcharge=totals['weight_surcharge'],
                    total_actual_weight_kg=totals['total_actual_weight_kg'],
                    total_volumetric_weight_kg=totals['total_volumetric_weight_kg'],
                    total_chargeable_weight_kg=totals['total_chargeable_weight_kg'],
                    carton_summary=totals['carton_summary'],
                    currency_code='USD' if shipping_country == 'US' else 'BDT',
                    exchange_rate_bdt=totals['bdt_per_usd_rate'],
                    total_amount_usd=totals['grand_total_usd'],
                    discount_amount=totals['discount_amount'],
                    coupon=totals['coupon'],
                    coupon_code=totals['coupon_code'] or '',
                    total_amount=totals['grand_total'],
                )

                for item in cart.items.select_related('product', 'variant', 'variant__size').all():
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
                    )

                # স্বয়ংক্রিয়ভাবে প্রতিটি সেলারের অর্ডার কমিশন হিসাব করে সংরক্ষণ
                try:
                    from apps.vendor.utils import process_order_commissions
                    process_order_commissions(order)
                except Exception as comm_err:
                    import logging
                    logging.getLogger(__name__).error(f"Commission calculation error for order {order.id}: {comm_err}")

                if totals['coupon']:
                    totals['coupon'].used_count += 1
                    totals['coupon'].save(update_fields=['used_count'])
                    request.session.pop('applied_coupon_code', None)

                cart.items.all().delete()

            create_tracking_event(
                order=order,
                stage=OrderTrackingEvent.Stage.ORDER_STATUS,
                title='Order placed',
                message=f'We received your order {order.order_id} and will update you as it moves through fulfillment.',
                actor=user,
                request=request,
            )

            # কনফার্মেশন এসএমএস পাঠানো
            try:
                customer_name = user.get_full_name() if user else full_name
                send_custom_sms(clean_11, 'order', {'name': customer_name or clean_11, 'phone': clean_11, 'order_id': order.id})
            except Exception:
                pass

            messages.success(request, f"Order #{order.id} placed successfully!")
            if pending_email_user:
                request.session['pending_email_verification_user_id'] = pending_email_user.pk
                if new_email_otp_user:
                    from apps.accounts.views import registration_success_response

                    return registration_success_response(
                        request,
                        pending_email_user,
                        "Order সফল হয়েছে। Email verify করে account চালু করুন।",
                    )
                return redirect('verify_email')
            if require_checkout_email_otp and not user:
                messages.info(
                    request,
                    "আপনার order guest হিসেবে নেওয়া হয়েছে। Order update SMS-এ পাঠানো হবে।",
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
        visible_event_stages = tracking_settings.visible_event_stages
        context.update({
            'order': order,
            'tracking_events': order.tracking_events.filter(
                show_to_customer=True,
                stage__in=visible_event_stages,
            ).select_related('created_by'),
            'customer_tracking_steps': get_customer_visible_tracking_steps(order, tracking_settings),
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

        invoice_html = render_to_string('orders/invoice.html', {'order': order})
        response = HttpResponse(invoice_html, content_type='text/html; charset=utf-8')
        response['Content-Disposition'] = f'inline; filename="invoice-{order.order_id}.html"'
        return response














# ======================================================
# AJAX COUPON & CART API VIEWS
# ======================================================
@require_POST
def apply_coupon_view(request):
    """কুপন কোড প্রয়োগ করার AJAX এন্ডপয়েন্ট"""
    try:
        data = json.loads(request.body)
        coupon_code = data.get('coupon_code', '').strip().upper()
    except Exception:
        coupon_code = request.POST.get('coupon_code', '').strip().upper()

    if not coupon_code:
        return JsonResponse({'status': 'error', 'message': 'Please enter a coupon code.'}, status=400)

    cart = get_or_create_cart(request)
    location = get_delivery_location(request)
    delivery_zone = delivery_zone_for_district(location.get('district'))
    totals = calculate_cart_totals(cart, delivery_zone=delivery_zone, coupon_code=coupon_code)

    if totals['coupon_valid']:
        request.session['applied_coupon_code'] = coupon_code
        return JsonResponse({
            'status': 'success',
            'message': totals['coupon_message'],
            'discount_amount': float(totals['discount_amount']),
            'delivery_charge': float(totals['delivery_charge']),
            'subtotal': float(totals['subtotal']),
            'grand_total': float(totals['grand_total']),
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
    """কুপন কোড মুছে ফেলার AJAX এন্ডপয়েন্ট"""
    request.session.pop('applied_coupon_code', None)
    cart = get_or_create_cart(request)
    location = get_delivery_location(request)
    delivery_zone = delivery_zone_for_district(location.get('district'))
    totals = calculate_cart_totals(cart, delivery_zone=delivery_zone, coupon_code=None)

    return JsonResponse({
        'status': 'success',
        'message': 'Coupon removed.',
        'discount_amount': 0.0,
        'delivery_charge': float(totals['delivery_charge']),
        'subtotal': float(totals['subtotal']),
        'grand_total': float(totals['grand_total']),
        'is_free_delivery': totals['is_free_delivery'],
        'free_delivery_messages': totals['free_delivery_messages'],
    })


def cart_summary_api(request):
    """কার্টের আপডেট তথ্য (ডেলিভারি চার্জ ও কুপন সহ) পাওয়ার API"""
    cart = get_or_create_cart(request)
    location = get_delivery_location(request)
    delivery_zone = delivery_zone_for_district(location.get('district'))
    coupon_code = request.session.get('applied_coupon_code')
    totals = calculate_cart_totals(cart, delivery_zone=delivery_zone, coupon_code=coupon_code)

    return JsonResponse({
        'status': 'success',
        'item_count': cart.items.count(),
        'subtotal': float(totals['subtotal']),
        'delivery_charge': float(totals['delivery_charge']),
        'is_free_delivery': totals['is_free_delivery'],
        'free_delivery_messages': totals['free_delivery_messages'],
        'discount_amount': float(totals['discount_amount']),
        'total_savings': float(totals['total_savings']),
        'total_savings_percent': int(totals['total_savings_percent']),
        'coupon_code': totals['coupon_code'],
        'coupon_valid': totals['coupon_valid'],
        'coupon_message': totals['coupon_message'],
        'grand_total': float(totals['grand_total']),
    })


# ======================================================
# SELLER & ADMIN DASHBOARD: COUPON & DELIVERY CONTROLS
# ======================================================
class SellerOrAdminRequiredMixin:
    """সেলার বা অ্যাডমিন রোল ভেরিফাই করার সিকিউরিটি মিক্সিন"""
    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            messages.error(request, "Please sign in first.")
            return redirect('login')
        user_role = getattr(request.user, 'role', None)
        is_seller = is_vendor_role(user_role)
        if not (is_seller or is_admin_user(request.user)):
            messages.error(request, "আপনার এই পেজটি দেখার অনুমতি নেই।")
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
        context['title'] = 'নতুন কুপন তৈরি করুন'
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
            messages.success(request, f"কুপন '{coupon.code}' সফলভাবে তৈরি হয়েছে!")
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
        context['title'] = f"কুপন সম্পাদনা: {coupon.code}"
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
            messages.success(request, f"কুপন '{coupon.code}' সফলভাবে আপডেট হয়েছে!")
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
        messages.success(request, f"কুপন '{code}' সফলভাবে মুছে ফেলা হয়েছে!")
        return redirect('coupon_list')


class CouponToggleActiveView(SellerOrAdminRequiredMixin, View):
    def post(self, request, pk):
        if is_admin_user(request.user):
            coupon = get_object_or_404(Coupon, pk=pk)
        else:
            coupon = get_object_or_404(Coupon, pk=pk, seller=request.user)
        coupon.is_active = not coupon.is_active
        coupon.save(update_fields=['is_active'])
        status_text = "সক্রিয়" if coupon.is_active else "নিষ্ক্রিয়"
        messages.success(request, f"কুপন '{coupon.code}' এখন {status_text}।")
        return redirect('coupon_list')


class SellerDeliverySettingsView(SellerOrAdminRequiredMixin, VuxyVerticalLayoutMixin, TemplateView):
    """সেলার বা অ্যাডমিন কর্তৃক সেলার ফ্রি ডেলিভারি অপশন কনফিগারেশন"""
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
        from apps.vendor.models import VendorStore
        context = super().get_context_data(**kwargs)
        store = self.get_store(self.request)
        context['store'] = store
        if 'form' not in context:
            context['form'] = SellerDeliverySettingsForm(instance=store)
        if is_admin_user(self.request.user) and 'global_delivery_form' not in context:
            delivery_settings, _ = DeliverySettings.objects.get_or_create(pk=1)
            context['global_delivery_form'] = GlobalDeliverySettingsForm(instance=delivery_settings)
        context['stores'] = VendorStore.objects.select_related('owner').all() if is_admin_user(self.request.user) else None
        context['is_admin'] = is_admin_user(self.request.user)
        context['active_menu'] = 'seller_delivery_settings'
        return context

    def post(self, request, *args, **kwargs):
        if 'save_global_delivery' in request.POST:
            if not is_admin_user(request.user):
                messages.error(request, "গ্লোবাল ডেলিভারি চার্জ পরিবর্তনের অনুমতি আপনার নেই।")
                return redirect('seller_delivery_settings')

            delivery_settings, _ = DeliverySettings.objects.get_or_create(pk=1)
            global_form = GlobalDeliverySettingsForm(request.POST, instance=delivery_settings)
            if global_form.is_valid():
                global_form.save()
                messages.success(request, "গ্লোবাল ডেলিভারি চার্জ সফলভাবে আপডেট হয়েছে।")
                return redirect('seller_delivery_settings')

            context = self.get_context_data(global_delivery_form=global_form)
            return self.render_to_response(context)

        store = self.get_store(request)
        form = SellerDeliverySettingsForm(request.POST, instance=store)
        if form.is_valid():
            form.save()
            messages.success(request, f"'{store.name}'-এর ফ্রি ডেলিভারি সেটিংস সফলভাবে সংরক্ষিত হয়েছে!")
            if is_admin_user(request.user) and request.GET.get('seller_id'):
                return redirect(f"{reverse('seller_delivery_settings')}?seller_id={store.owner_id}")
            return redirect('seller_delivery_settings')

        context = self.get_context_data(form=form, **kwargs)
        return self.render_to_response(context)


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
    """অ্যাডমিন প্যানেলে সকল অর্ডারের তালিকা এবং স্ট্যাটাস ফিল্টারিং"""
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
    """অ্যাডমিন প্যানেলে নির্দিষ্ট অর্ডারের পূর্ণাঙ্গ বিবরণ ও স্ট্যাটাস চেঞ্জার"""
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
                order.total_amount = order.subtotal + order.delivery_charge - order.discount_amount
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
            order.total_amount = order.subtotal + order.delivery_charge - order.discount_amount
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


class VendorOrdersListView(VendorRoleRequiredMixin, VuxyVerticalLayoutMixin, ListView):
    """সেলার / ভেন্ডর ড্যাশবোর্ডে অর্ডারের তালিকা এবং স্ট্যাটাস ফিল্টারিং"""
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
        context['active_menu'] = 'vendor-orders'
        context['title'] = 'Seller Orders'
        return context


class VendorOrderDetailView(VendorRoleRequiredMixin, VuxyVerticalLayoutMixin, TemplateView):
    """সেলার ড্যাশবোর্ডে নির্দিষ্ট অর্ডারের বিস্তারিত ও ট্র্যাকিং স্ট্যাটাস আপডেট"""
    template_name = 'dashboards/vendor_order_detail.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        order = get_object_or_404(
            Order.objects.filter(items__product__vendor=user).exclude(status=Order.StatusChoice.PENDING).prefetch_related('items__product').distinct(),
            pk=kwargs['pk']
        )

        context.update({
            'order': order,
            'vendor_items': order.items.filter(product__vendor=user),
            'tracking_events': order.tracking_events.select_related('created_by').all(),
            'tracking_event_choices': self.get_tracking_event_choices(user),
            'can_add_tracking': True,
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
    """অ্যাডমিন ও সেলার কর্তৃক অর্ডার স্ট্যাটাস এবং ট্র্যাকিং তথ্য পরিবর্তনের সার্বজনীন এন্ডপয়েন্ট"""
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

        # স্বয়ংক্রিয় কমিশন হিসাব (Delivered অথবা Confirmed অর্ডারের জন্য)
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
                    Order.StatusChoice.CONFIRMED: f"আপনার অর্ডার #{order.order_id} কনফার্ম ও ভেরিফাই করা হয়েছে।",
                    Order.StatusChoice.SHIPPED: f"আপনার অর্ডার #{order.order_id} কুরিয়ারে পাঠানো হয়েছে। কুরিয়ার: {order.courier_name or 'Courier'}, ট্র্যাকিং: {order.tracking_number or '-'}",
                    Order.StatusChoice.DELIVERED: f"আপনার অর্ডার #{order.order_id} সফলভাবে ডেলিভারি হয়েছে। ধন্যবাদ!",
                }
                # If custom SMS is configured, it will send; otherwise fails silently
                send_custom_sms(order.phone_number, 'order_status', {'msg': status_msg_map.get(new_status, '')})
            except Exception:
                pass

        messages.success(request, f"অর্ডার #{order.order_id} এর স্ট্যাটাস সফলভাবে আপডেট হয়ে '{order.get_status_display()}' করা হয়েছে।")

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
        from apps.products.models import DeliverySettings, ShippingRatePlan
        context = super().get_context_data(**kwargs)
        d_settings, _ = DeliverySettings.objects.get_or_create(pk=1)
        context.update({
            'd_settings': d_settings,
            'rate_plans': ShippingRatePlan.objects.all(),
            'title': 'Delivery & Weight Settings',
        })
        return context

    def post(self, request, *args, **kwargs):
        from apps.products.models import DeliverySettings, ShippingRatePlan

        action = request.POST.get('action', 'save_global')
        if action == 'create_plan':
            name = request.POST.get('plan_name', '').strip()
            zone = request.POST.get('shipping_zone', 'bd_to_usa')
            try:
                slab = Decimal(request.POST.get('weight_slab_kg', '1').strip())
                base = Decimal(request.POST.get('base_charge_usd', '15').strip())
                extra = Decimal(request.POST.get('extra_per_kg_usd', '10').strip())
            except Exception:
                messages.error(request, 'সঠিক সংখ্যা দিন।')
                return redirect('admin_delivery_settings')
            if not name:
                messages.error(request, 'রেট প্ল্যানের নাম দিন (যেমন: 10kg Bulk Rate)।')
                return redirect('admin_delivery_settings')
            ShippingRatePlan.objects.create(
                name=name,
                shipping_zone=zone if zone in ('bd_to_usa', 'usa_domestic') else 'bd_to_usa',
                weight_slab_kg=slab,
                base_charge_usd=base,
                extra_per_kg_usd=extra,
            )
            messages.success(request, f"শিপিং রেট প্ল্যান '{name}' তৈরি হয়েছে! এখন প্রোডাক্ট আপলোড ড্রপডাউনে দেখাবে।")
            return redirect('admin_delivery_settings')

        if action == 'delete_plan':
            plan = ShippingRatePlan.objects.filter(pk=request.POST.get('plan_id')).first()
            if plan:
                plan.delete()
                messages.info(request, 'শিপিং রেট প্ল্যান ডিলিট করা হয়েছে।')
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
        messages.success(request, 'ডেলিভারি চার্জ ও ওজন/কার্টন সেটিংস সফলভাবে সংরক্ষিত হয়েছে!')
        return redirect('admin_delivery_settings')
