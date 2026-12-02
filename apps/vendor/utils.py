from decimal import Decimal
from django.utils import timezone
from .models import (
    CommissionSetting,
    CategoryCommission,
    SellerCommissionOverride,
    SellerSubscription,
    SubscriptionPlan,
    SellerOrderCommission
)


def get_effective_commission(product, seller=None):
    """
    নির্ধারণ করে নির্দিষ্ট প্রোডাক্ট বা সেলারের জন্য কোন কমিশন রেট কার্যকর হবে।
    অগ্রাধিকার ক্রম (Priority Order):
    1. সেলার কাস্টম ওভাররাইড (Seller Specific Override)
    2. ক্যাটাগরি কমিশন (Category Commission)
    3. সেলার অ্যাক্টিভ সাবস্ক্রিপশন প্ল্যানের কমিশন (Subscription Plan Rate)
    4. গ্লোবাল প্ল্যাটফর্ম ডিফল্ট কমিশন (Global Default Rate)
    """
    if seller is None and product and hasattr(product, 'vendor'):
        seller = product.vendor

    # ১. সেলার কাস্টম ওভাররাইড চেক
    if seller:
        override = SellerCommissionOverride.objects.filter(seller=seller, is_active=True).first()
        if override:
            return override.commission_type, Decimal(str(override.rate)), 'seller_override'

    # ২. ক্যাটাগরি কমিশন চেক
    if product and getattr(product, 'category', None):
        category = product.category
        # সরাসরি ক্যাটাগরিতে চেক
        cat_comm = CategoryCommission.objects.filter(category=category, is_active=True).first()
        # যদি সাবক্যাটাগরি হয় এবং নিজের কমিশন না থাকে, প্যারেন্ট ক্যাটাগরি চেক
        if not cat_comm and category.parent:
            cat_comm = CategoryCommission.objects.filter(category=category.parent, is_active=True).first()

        if cat_comm:
            return cat_comm.commission_type, Decimal(str(cat_comm.rate)), 'category'

    # ৩. সাবস্ক্রিপশন প্ল্যান কমিশন চেক
    if seller:
        subscription = SellerSubscription.objects.filter(seller=seller).select_related('plan').first()
        if subscription and subscription.is_valid and subscription.plan:
            return 'percentage', Decimal(str(subscription.plan.commission_rate)), 'subscription_plan'

    # ৪. গ্লোবাল ডিফল্ট কমিশন
    global_setting = CommissionSetting.get_solo()
    return global_setting.default_type, Decimal(str(global_setting.default_rate)), 'global_default'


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

    comm_type, applied_rate, source = get_effective_commission(product, seller)

    if comm_type == 'percentage':
        admin_commission = (total_item_amount * applied_rate) / Decimal('100.00')
    else:  # fixed
        admin_commission = applied_rate * Decimal(str(quantity))
        if admin_commission > total_item_amount:
            admin_commission = total_item_amount

    admin_commission = round(admin_commission, 2)
    seller_earning = round(total_item_amount - admin_commission, 2)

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
