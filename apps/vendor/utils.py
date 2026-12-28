from decimal import Decimal

from django.db.models import Sum
from django.utils import timezone

from .models import (
    CommissionSetting,
    SellerOrderCommission,
    SellerSubscription,
    SellerWithdrawalRequest,
    SubscriptionPlan,
)


def get_effective_commission(product, seller=None):
    """Platform takes 0% commission on product sales; 100% goes to the seller.

    Admin revenue comes from seller subscriptions and delivery/shipping charges.
    """
    return 'percentage', Decimal('0.00'), 'global_default'


def calculate_item_commission(order_item):
    """
    একটি নির্দিষ্ট OrderItem-এর জন্য কমিশন এবং সেলার নেট আর্নিংস হিসাব করে রেকর্ড সংরক্ষণ করে।
    """
    product = order_item.product
    if not product or not product.vendor:
        return None

    seller = product.vendor
    item_price = Decimal(str(order_item.price))
    quantity = order_item.quantity
    total_item_amount = Decimal(str(order_item.total_price))

    # Seller earnings use only the seller's product base price. Any BD-to-USA
    # shipping merged into the customer-facing item price belongs to Admin.
    variant = getattr(order_item, 'variant', None)
    if variant and getattr(variant, 'price', None):
        base_unit_price = Decimal(str(variant.price))
    elif getattr(product, 'price', None):
        base_unit_price = Decimal(str(product.price))
    else:
        base_unit_price = item_price
    seller_base_total = round(base_unit_price * Decimal(str(quantity or 1)), 2)
    seller_base_total = min(seller_base_total, total_item_amount)

    comm_type, applied_rate, source = get_effective_commission(product, seller)

    if comm_type == 'percentage':
        admin_commission = (seller_base_total * applied_rate) / Decimal('100.00')
    else:  # fixed
        admin_commission = applied_rate * Decimal(str(quantity))
        admin_commission = min(admin_commission, seller_base_total)

    admin_commission = round(admin_commission, 2)
    seller_earning = round(seller_base_total - admin_commission, 2)

    commission_record, _ = SellerOrderCommission.objects.update_or_create(
        order=order_item.order,
        order_item=order_item,
        defaults={
            'seller': seller,
            'item_price': item_price,
            'quantity': quantity,
            'total_item_amount': total_item_amount,
            'commission_source': source,
            'commission_type': comm_type,
            'applied_rate': applied_rate,
            'admin_commission_amount': admin_commission,
            'seller_earning_amount': seller_earning,
        }
    )
    return commission_record


def process_order_commissions(order):
    """
    অর্ডারের অন্তর্ভুক্ত সকল সেলার পণ্যের কমিশন হিসাব করে।
    """
    records = []
    for item in order.items.select_related('product', 'product__vendor', 'product__category').all():
        if item.product and item.product.vendor:
            rec = calculate_item_commission(item)
            if rec:
                records.append(rec)
    return records


def check_seller_product_upload_limit(seller):
    """
    চেক করে সেলার নতুন প্রোডাক্ট আপলোড করতে পারবে কি না।
    রিটার্ন করে: (allowed: bool, current_count: int, limit: int, message: str)
    """
    if not seller or not getattr(seller, 'is_authenticated', False):
        return False, 0, 0, "সেলার একাউন্ট ভেরিফাইড নয়।"

    # বর্তমান মোট আপলোড করা প্রোডাক্ট সংখ্যা
    current_count = seller.products.count()

    subscription = SellerSubscription.objects.filter(seller=seller).select_related('plan').first()

    if not subscription:
        # কোনো সাবস্ক্রিপশন প্ল্যান না থাকলে প্ল্যাটফর্মের ডিফল্ট ফ্রি প্ল্যান চেক
        free_plan = SubscriptionPlan.objects.filter(is_active=True, price=0).first()
        if free_plan:
            limit = free_plan.product_limit
        else:
            limit = 10  # Fallback basic limit

        if limit > 0 and current_count >= limit:
            return False, current_count, limit, f"আপনার ফ্রি লিমিট ({limit}টি পণ্য) পূর্ণ হয়েছে। নতুন পণ্য যুক্ত করতে একটি সাবস্ক্রিপশন প্ল্যান বেছে নিন।"
        return True, current_count, limit, "নতুন পণ্য যুক্ত করতে পারবেন।"

    # সাবস্ক্রিপশন মেয়াদ চেক
    if not subscription.is_valid:
        if subscription.status == 'expired' or (subscription.end_date and subscription.end_date < timezone.now()):
            return False, current_count, 0, "আপনার সাবস্ক্রিপশন প্ল্যানের মেয়াদ শেষ হয়ে গেছে। দয়া করে প্ল্যানটি রিনিউ করুন।"
        elif subscription.status in ['suspended', 'cancelled']:
            return False, current_count, 0, f"আপনার সাবস্ক্রিপশনটি {subscription.get_status_display()} অবস্থায় রয়েছে।"

    # লিমিট চেক
    limit = subscription.effective_product_limit
    if limit == 0:  # 0 মানে আনলিমিটেড
        return True, current_count, 0, "আনলিমিটেড পণ্য আপলোড সুবিধা।"

    if current_count >= limit:
        return False, current_count, limit, f"আপনার সাবস্ক্রিপশন প্ল্যানের সর্বোচ্চ সীমা ({limit}টি পণ্য) পৌঁছে গেছে। আরও পণ্য আপলোড করতে প্ল্যান আপগ্রেড করুন।"

    return True, current_count, limit, f"আপনি আরও {limit - current_count}টি পণ্য আপলোড করতে পারবেন।"


# ==============================================================================
# SELLER BALANCE, WITHDRAWAL & PAYOUT HELPERS
# ==============================================================================

EXCLUDED_ORDER_STATUSES = ('cancelled', 'returned')


def get_seller_balance_summary(seller, store=None):
    """Return the seller's earnings balance breakdown.

    Shipping/delivery charges belong to Admin, so seller earnings come only
    from ``SellerOrderCommission.seller_earning_amount`` (net seller amount).
    """
    from apps.orders.models import Order

    if store is None:
        store = getattr(seller, 'store', None)

    commissions = SellerOrderCommission.objects.filter(seller=seller)
    active_qs = commissions.exclude(order__status__in=EXCLUDED_ORDER_STATUSES).exclude(
        order__payment_status=Order.PaymentStatus.REFUNDED
    )
    delivered_qs = active_qs.filter(order__status=Order.StatusChoice.DELIVERED)
    pending_qs = active_qs.exclude(order__status=Order.StatusChoice.DELIVERED)

    zero = Decimal('0.00')
    total_delivered_sales = delivered_qs.aggregate(s=Sum('total_item_amount'))['s'] or zero
    total_delivered_earnings = delivered_qs.aggregate(s=Sum('seller_earning_amount'))['s'] or zero
    pending_balance = pending_qs.aggregate(s=Sum('seller_earning_amount'))['s'] or zero

    withdrawals = SellerWithdrawalRequest.objects.filter(seller=seller)
    total_withdrawn = withdrawals.filter(status=SellerWithdrawalRequest.Status.PAID).aggregate(
        s=Sum('amount')
    )['s'] or zero
    pending_withdrawal_amount = withdrawals.filter(status=SellerWithdrawalRequest.Status.PENDING).aggregate(
        s=Sum('amount')
    )['s'] or zero

    available_balance = total_delivered_earnings - total_withdrawn - pending_withdrawal_amount
    available_balance = max(available_balance, zero)

    setting = CommissionSetting.get_solo()
    payout_currency = getattr(store, 'payout_currency', None) or 'BDT'
    if payout_currency == 'USD':
        minimum_withdrawal = setting.min_withdrawal_usd
        currency_symbol = '$'
    else:
        minimum_withdrawal = setting.min_withdrawal_bdt
        currency_symbol = '৳'

    return {
        'total_delivered_sales': total_delivered_sales,
        'total_delivered_earnings': total_delivered_earnings,
        'pending_balance': pending_balance,
        'total_withdrawn': total_withdrawn,
        'pending_withdrawal_amount': pending_withdrawal_amount,
        'available_balance': available_balance,
        'minimum_withdrawal': minimum_withdrawal,
        'payout_currency': payout_currency,
        'currency_symbol': currency_symbol,
    }


def build_payout_details_snapshot(store):
    """Return an exact copy of the seller's payout gateway details."""
    method = store.preferred_payout_method or ''
    data = {
        'payout_method': method,
        'payout_method_label': dict(store.PayoutMethod.choices).get(method, method or 'Not set'),
        'country': store.country,
        'payout_currency': store.payout_currency,
    }
    if method == store.PayoutMethod.BANK:
        data.update({
            'account_holder_name': store.account_holder_name,
            'bank_name': store.bank_name,
            'bank_account_number': store.bank_account_number,
            'bank_branch_name': store.bank_branch_name,
            'bank_routing_number': store.bank_routing_number,
        })
    elif method == store.PayoutMethod.MFS:
        data.update({
            'account_holder_name': store.account_holder_name,
            'mobile_banking_provider': store.mobile_banking_provider,
            'mobile_banking_number': store.mobile_banking_number,
        })
    elif method == store.PayoutMethod.ACH:
        data.update({
            'account_holder_name': store.us_street_address and store.owner.get_full_name() or store.owner.username,
            'ach_routing_number': store.ach_routing_number,
            'ach_account_number': store.ach_account_number,
            'us_bank_name': store.bank_name,
            'us_payout_email': store.us_payout_email,
        })
    elif method == store.PayoutMethod.PAYPAL_STRIPE:
        data.update({
            'account_holder_name': store.owner.get_full_name() or store.owner.username,
            'us_payout_email': store.us_payout_email,
        })
    return data


def has_configured_payout_gateway(store):
    """Return True when the selected payout method has all required details."""
    method = store.preferred_payout_method
    if method == store.PayoutMethod.BANK:
        return bool(store.account_holder_name and store.bank_name and store.bank_account_number)
    if method == store.PayoutMethod.MFS:
        return bool(store.mobile_banking_provider and store.mobile_banking_number)
    if method == store.PayoutMethod.ACH:
        return bool(store.ach_routing_number and store.ach_account_number)
    if method == store.PayoutMethod.PAYPAL_STRIPE:
        return bool(store.us_payout_email)
    return False
