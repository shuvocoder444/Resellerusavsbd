"""Stripe payment gateway helpers for DeshDoor checkout."""

import json
import logging
from decimal import Decimal

import stripe
from django.conf import settings
from django.contrib import messages
from django.http import HttpResponse, HttpResponseBadRequest
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .models import Order

logger = logging.getLogger(__name__)


def get_stripe_config():
    """Stripe keys and mode. Admin dashboard settings win, .env is the fallback."""
    config = {
        'enabled': bool(getattr(settings, 'STRIPE_SECRET_KEY', '')),
        'mode': 'test',
        'publishable_key': getattr(settings, 'STRIPE_PUBLISHABLE_KEY', ''),
        'secret_key': getattr(settings, 'STRIPE_SECRET_KEY', ''),
        'webhook_secret': getattr(settings, 'STRIPE_WEBHOOK_SECRET', ''),
        'currency': getattr(settings, 'STRIPE_CURRENCY', 'usd'),
    }

    try:
        from apps.setting.models import StripeSettings

        admin_settings = StripeSettings.objects.filter(pk=1).first()
    except Exception:  # noqa: BLE001 - settings table may not exist yet
        admin_settings = None

    if admin_settings and (admin_settings.has_secret_key or admin_settings.publishable_key):
        config.update(
            enabled=admin_settings.is_enabled,
            mode=admin_settings.mode,
            publishable_key=admin_settings.publishable_key or config['publishable_key'],
            secret_key=admin_settings.get_secret_key() or config['secret_key'],
            webhook_secret=admin_settings.get_webhook_secret() or config['webhook_secret'],
            currency=(admin_settings.currency or config['currency']).lower(),
        )
    return config


def stripe_is_configured():
    """True when card payments are enabled and both keys are present."""
    config = get_stripe_config()
    return bool(config['enabled'] and config['secret_key'] and config['publishable_key'])


def _stripe_client():
    stripe.api_key = get_stripe_config()['secret_key']
    return stripe


def _amount_in_cents(order):
    amount = Decimal(str(order.total_amount_usd or '0'))
    if amount <= 0:
        return 0
    return int((amount * 100).to_integral_value())


def create_checkout_session(request, orders):
    """Create a hosted Stripe Checkout Session for the given orders.

    Returns the Stripe hosted payment URL. Card data never touches this
    server; the buyer pays on Stripe's own page.
    """
    if not orders:
        raise ValueError('No orders to pay for.')

    line_items = []
    for order in orders:
        amount = _amount_in_cents(order)
        if amount <= 0:
            continue
        title = order.order_id
        first_item = order.items.first()
        if first_item:
            title = f"{first_item.product.title[:60]} (#{order.order_id})"
        line_items.append({
            'quantity': 1,
            'price_data': {
                'currency': get_stripe_config()['currency'],
                'unit_amount': amount,
                'product_data': {'name': title},
            },
        })

    if not line_items:
        raise ValueError('Order total is zero, nothing to charge.')

    client = _stripe_client()
    order_ids = ','.join(str(o.pk) for o in orders)
    session = client.checkout.Session.create(
        mode='payment',
        line_items=line_items,
        success_url=request.build_absolute_uri(reverse('stripe_success')) + '?session_id={CHECKOUT_SESSION_ID}',
        cancel_url=request.build_absolute_uri(reverse('stripe_cancel')),
        client_reference_id=str(orders[0].pk),
        customer_email=(orders[0].email or None),
        metadata={'order_ids': order_ids},
    )

    for order in orders:
        order.payment_method = 'stripe'
        order.stripe_checkout_session_id = session.id
        order.save(update_fields=['payment_method', 'stripe_checkout_session_id'])
    return session.url


def mark_orders_paid(session_id, payment_intent_id=''):
    """Set PAID status for every order linked to a Stripe Checkout Session."""
    if not session_id:
        return 0
    return Order.objects.filter(stripe_checkout_session_id=session_id).update(
        payment_status=Order.PaymentStatus.PAID,
        paid_at=timezone.now(),
        stripe_payment_intent_id=payment_intent_id or '',
    )


def stripe_success(request):
    """Landing page after Stripe payment. Confirms the session and marks orders paid."""
    session_id = request.GET.get('session_id', '').strip()
    if stripe_is_configured() and session_id:
        try:
            session = _stripe_client().checkout.Session.retrieve(session_id)
            if session['payment_status'] == 'paid':
                mark_orders_paid(session_id, session['payment_intent'] or '')
                messages.success(request, 'Payment received. Your order is confirmed.')
            else:
                messages.info(request, 'Payment is still processing. We will update your order shortly.')
        except Exception as exc:  # noqa: BLE001
            logger.error('Stripe success check failed for %s: %s', session_id, exc)
            messages.warning(request, 'We could not confirm the payment yet. Please check your orders.')
    else:
        messages.info(request, 'Payment page reached without a payment session.')

    if request.user.is_authenticated:
        return redirect('customer_orders')
    return redirect('public_product_list')


def stripe_cancel(request):
    """Buyer closed or cancelled the Stripe payment page."""
    messages.warning(request, 'Payment was cancelled. Your order is saved as unpaid.')
    if request.user.is_authenticated:
        return redirect('customer_orders')
    return redirect('public_product_list')


@csrf_exempt
@require_POST
def stripe_webhook(request):
    """Stripe server callback. Marks orders paid when checkout completes."""
    payload = request.body
    webhook_secret = get_stripe_config()['webhook_secret']

    try:
        if webhook_secret:
            event = _stripe_client().Webhook.construct_event(
                payload, request.META.get('HTTP_STRIPE_SIGNATURE', ''), webhook_secret
            )
        else:
            event = json.loads(payload.decode('utf-8') or '{}')
    except (ValueError, stripe.error.SignatureVerificationError) as exc:
        logger.warning('Stripe webhook rejected: %s', exc)
        return HttpResponseBadRequest('invalid payload')

    event_type = event['type']
    if event_type == 'checkout.session.completed':
        session = event['data']['object']
        mark_orders_paid(session['id'], session.get('payment_intent') or '')
    return HttpResponse(status=200)
