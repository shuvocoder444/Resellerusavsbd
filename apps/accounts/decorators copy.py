from functools import wraps

from django.contrib import messages
from django.shortcuts import redirect

from apps.accounts.models import Account


def is_admin_user(user):
    """সুপারইউজার বা অ্যাডমিন স্টাফ কিনা যাচাই করার ফাংশন"""
    return user.is_authenticated and (
        user.is_superuser or (user.is_staff and getattr(user, 'role', None) == Account.Role.ADMIN)
    )

def role_required(allowed_roles=None):
    """
    মাল্টি-ভেন্ডর ইকমাসার্সের জন্য সর্বোচ্চ নিরাপদ কাস্টম ডেকোরেটর।
    """
    allowed_roles = set(allowed_roles or [])

    def decorator(view_func):
        @wraps(view_func)
        def wrap(request, *args, **kwargs):
            # ১. ইউজার লগইন করা না থাকলে
            if not request.user.is_authenticated:
                messages.warning(request, "অনুগ্রহ করে প্রথমে লগইন করুন।")
                return redirect('login')

            user = request.user
            user_role = getattr(user, 'role', None)

            # ২. ইউজার যদি অ্যাডমিন হন, তবে সব পেজে প্রবেশের অনুমতি পাবেন
            if is_admin_user(user):
                return view_func(request, *args, **kwargs)

            # ৩. ইউজার যদি ভেন্ডর হন
            if user_role == Account.Role.VENDOR:
                # ভেন্ডরের স্ট্যাটাস অবশ্যই APPROVED হতে হবে, নতুবা আটকে দেওয়া হবে
                if getattr(user, 'vendor_status', None) != Account.VendorStatus.APPROVED:
                    messages.error(request, "আপনার ভেন্ডর অ্যাকাউন্টটি এখনও অনুমোদিত নয়।")
                    return redirect('vendor_pending')

                # ভেন্ডরকে এই ভিউতে প্রবেশের অনুমতি দেওয়া হয়েছে কি না চেক করা
                if Account.Role.VENDOR in allowed_roles:
                    return view_func(request, *args, **kwargs)

            # ৪. সাধারণ কাস্টমার বা অন্য রোলের জন্য রোল মিলে গেলে
            if user_role in allowed_roles:
                return view_func(request, *args, **kwargs)

            # ৫. কোনো শর্ত না মিললে 403 Forbidden এরর বা রিডাইরেক্ট
            messages.error(request, "এই পেজে প্রবেশের অনুমতি আপনার নেই।")
            return redirect('dashboard_redirect')

        return wrap
    return decorator
