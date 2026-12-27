from decimal import Decimal

from django.db.models import Q, Sum
from django.utils import timezone

from apps.orders.models import Order
from apps.vendor.models import SellerSubscription, SellerWithdrawalRequest

from .models import CashDeposit, OperatingExpense, OwnerWithdrawal

ZERO = Decimal('0.00')


def get_usd_bdt_rate():
    from apps.products.models import DeliverySettings
    rate = Decimal(str(DeliverySettings.get_bdt_per_usd_rate() or 120))
    return rate if rate > 0 else Decimal('120')


def _collectable_orders():
    """Paid or delivered orders, excluding cancelled / returned / refunded."""
    return (
        Order.objects
        .filter(Q(payment_status=Order.PaymentStatus.PAID) | Q(status=Order.StatusChoice.DELIVERED))
        .exclude(status__in=[Order.StatusChoice.CANCELLED, Order.StatusChoice.RETURNED])
        .exclude(payment_status=Order.PaymentStatus.REFUNDED)
    )


def _sum(qs, field):
    return qs.aggregate(s=Sum(field))['s'] or ZERO


def _paid_payout_totals(qs=None):
    """Return (usd_total, bdt_total) for paid seller withdrawal requests."""
    if qs is None:
        qs = SellerWithdrawalRequest.objects.filter(status=SellerWithdrawalRequest.Status.PAID)
    usd = _sum(qs.filter(currency=SellerWithdrawalRequest.Currency.USD), 'amount')
    bdt = _sum(qs.filter(currency=SellerWithdrawalRequest.Currency.BDT), 'amount')
    return usd, bdt


def _orders_by_channel(orders):
    """Split order collections into payment channel buckets (USD)."""
    stripe = _sum(orders.filter(
        Q(payment_method__icontains='stripe')
        | Q(payment_method__icontains='card')
    ), 'total_amount')
    cash = _sum(orders.filter(
        Q(payment_method__icontains='cash')
        | Q(payment_method__icontains='cod')
    ), 'total_amount')
    bank = _sum(orders.filter(
        Q(payment_method__icontains='bank')
        | Q(payment_method__icontains='mfs')
        | Q(payment_method__icontains='bkash')
        | Q(payment_method__icontains='nagad')
    ), 'total_amount')
    other = _sum(orders, 'total_amount') - stripe - cash - bank
    return {
        'stripe_card': stripe,
        'cash_cod': cash,
        'bank_mfs_other': max(bank + other, ZERO),
    }


def get_cash_overview():
    """Compute the full Cash & Accounts overview in USD."""
    today = timezone.localdate()
    rate = get_usd_bdt_rate()

    orders = _collectable_orders()
    order_collections = _sum(orders, 'total_amount')
    product_sales = _sum(orders, 'subtotal')
    delivery_collected = _sum(orders, 'delivery_charge')

    active_subscriptions = SellerSubscription.objects.filter(
        status='active', plan__isnull=False,
    )
    subscription_collections = _sum(active_subscriptions, 'plan__price')

    total_deposits = _sum(CashDeposit.objects.all(), 'amount')

    total_inflow = order_collections + subscription_collections + total_deposits

    payout_usd, payout_bdt = _paid_payout_totals()
    seller_payouts = payout_usd + (payout_bdt / rate)

    courier_costs = _sum(
        OperatingExpense.objects.filter(expense_category=OperatingExpense.ExpenseCategory.COURIER_SHIPPING),
        'amount',
    )
    operating_expenses = _sum(
        OperatingExpense.objects.exclude(expense_category=OperatingExpense.ExpenseCategory.COURIER_SHIPPING),
        'amount',
    )
    owner_withdrawals = _sum(OwnerWithdrawal.objects.all(), 'amount')

    total_outflow = seller_payouts + courier_costs + operating_expenses + owner_withdrawals
    in_hand = total_inflow - total_outflow

    # --- Today's figures -----------------------------------------------------
    today_orders = orders.filter(
        Q(paid_at__date=today) | Q(created_at__date=today)
    )
    today_order_collections = _sum(today_orders, 'total_amount')
    today_product_sales = _sum(today_orders, 'subtotal')
    today_delivery = _sum(today_orders, 'delivery_charge')
    today_subscriptions = _sum(
        active_subscriptions.filter(Q(start_date__date=today) | Q(created_at__date=today)),
        'plan__price',
    )
    today_deposits = _sum(CashDeposit.objects.filter(deposit_date=today), 'amount')
    today_inflow = today_order_collections + today_subscriptions + today_deposits

    today_payout_usd, today_payout_bdt = _paid_payout_totals(
        SellerWithdrawalRequest.objects.filter(
            status=SellerWithdrawalRequest.Status.PAID,
            processed_at__date=today,
        )
    )
    today_seller_payouts = today_payout_usd + (today_payout_bdt / rate)
    today_courier = _sum(
        OperatingExpense.objects.filter(
            expense_category=OperatingExpense.ExpenseCategory.COURIER_SHIPPING,
            expense_date=today,
        ),
        'amount',
    )
    today_operating = _sum(
        OperatingExpense.objects.filter(expense_date=today).exclude(
            expense_category=OperatingExpense.ExpenseCategory.COURIER_SHIPPING
        ),
        'amount',
    )
    today_owner = _sum(OwnerWithdrawal.objects.filter(withdrawal_date=today), 'amount')
    today_outflow = today_seller_payouts + today_courier + today_operating + today_owner

    channels = _orders_by_channel(orders)

    return {
        'today': today,
        'exchange_rate': rate,
        # Order collections
        'order_collections': order_collections,
        'product_sales': product_sales,
        'delivery_collected': delivery_collected,
        'subscription_collections': subscription_collections,
        'total_deposits': total_deposits,
        # Totals
        'total_inflow': total_inflow,
        'seller_payouts': seller_payouts,
        'seller_payouts_usd': payout_usd,
        'seller_payouts_bdt': payout_bdt,
        'courier_costs': courier_costs,
        'operating_expenses': operating_expenses,
        'owner_withdrawals': owner_withdrawals,
        'total_outflow': total_outflow,
        'in_hand_cash': in_hand,
        # Today
        'today_inflow': today_inflow,
        'today_order_collections': today_order_collections,
        'today_product_sales': today_product_sales,
        'today_delivery': today_delivery,
        'today_subscriptions': today_subscriptions,
        'today_deposits': today_deposits,
        'today_outflow': today_outflow,
        'today_seller_payouts': today_seller_payouts,
        'today_courier': today_courier,
        'today_operating': today_operating,
        'today_owner': today_owner,
        # Channels
        'channel_stripe_card': channels['stripe_card'],
        'channel_cash_cod': channels['cash_cod'],
        'channel_bank_mfs_other': channels['bank_mfs_other'],
    }
