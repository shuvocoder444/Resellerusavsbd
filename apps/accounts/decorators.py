# apps/accounts/decorators.py

from functools import wraps

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect


def role_required(allowed_roles=None):
    """
    মাল্টি-রোল অ্যাক্সেস কন্ট্রোলের জন্য কাস্টম ডেকোরেটর।
    ব্যবহারকারীর ভূমিকা (role) অনুযায়ী পেজে প্রবেশের অনুমতি দেয়।
    """
    allowed_roles = set(allowed_roles or [])

    def decorator(view_func):
        @wraps(view_func)  # Django URL resolving এবং view metadata ঠিক রাখার জন্য জরুরি
        def wrap(request, *args, **kwargs):
            # ১. ইউজার যদি একেবারেই লগইন করা না থাকে -> লগইন পেজে রিডাইরেক্ট করবে
            if not request.user.is_authenticated:
                messages.warning(request, "অনুগ্রহ করে প্রথমে লগইন করুন।")
                return redirect('login')

            # ২. ইউজারের রোল যদি অনুমোদিত তালিকার মধ্যে থাকে -> ভিউ রেন্ডার হবে
            if getattr(request.user, 'role', None) in allowed_roles:
                return view_func(request, *args, **kwargs)

            # ৩. লগইন করা আছে কিন্তু প্রয়োজনীয় রোল নেই -> 403 Forbidden এরর দিবে
            raise PermissionDenied

        return wrap
    return decorator
