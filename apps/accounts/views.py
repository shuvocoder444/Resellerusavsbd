import json
import logging
import re
import smtplib

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.tokens import default_token_generator
from django.contrib.auth.views import LoginView, LogoutView
from django.core.exceptions import ImproperlyConfigured, PermissionDenied, ValidationError
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from django.utils.text import slugify
from django.views import View
from django.views.decorators.http import require_POST
from django.views.generic import CreateView, DetailView, ListView, TemplateView, UpdateView

from apps.setting.emailing import send_dynamic_email
from apps.setting.models import EmailOTPSettings
from apps.setting.utils import clean_bangladeshi_phone, generate_and_send_otp, send_custom_sms
from apps.vendor.models import VendorStore

# VUXY Template Helper Imports (হেডার, ফুটার এবং লেআউট ঠিক রাখার জন্য)
from web_project import TemplateLayout
from web_project.template_helpers.theme import TemplateHelper

from .email_verification import send_registration_email_otp, verify_registration_email_otp
from .forms import (
    AdminProfileForm,
    AdminUserCreateForm,
    AdminUserEditForm,
    CustomerRegistrationForm,
    LoginForm,
    PasswordResetRequestForm,
    RegisterForm,
    SetNewPasswordForm,
    VendorRegistrationForm,
    VendorStoreProfileForm,
)
from .models import Account, PhoneOTP
from .rbac import has_role_permission, is_vendor_role

logger = logging.getLogger(__name__)


def registration_success_response(request, user, success_message, force_email_otp=False):
    email_settings = EmailOTPSettings.get_solo()
    if not email_settings.email_otp_enabled and not force_email_otp:
        messages.success(request, success_message)
        return redirect('login')

    user.is_active = False
    user.save(update_fields=['is_active'])
    request.session['pending_email_verification_user_id'] = user.pk

    try:
        send_registration_email_otp(user, force=force_email_otp)
    except (OSError, smtplib.SMTPException, ImproperlyConfigured, ValidationError, ValueError):
        logger.exception("Could not send registration email OTP for account %s", user.pk)
        messages.error(
            request,
            "Account created, but verification email could not be sent. "
            "Please request another OTP from the email verification page shortly.",
        )
    else:
        messages.success(request, "An OTP has been sent to your email. Please verify your OTP to activate your account.")

    return redirect('verify_email')


def get_menu_file_by_role(role, is_superuser=False):
    if is_superuser or role == Account.Role.SUPER_ADMIN:
        return 'layout/partials/menu/vertical/json/vertical_menu_admin.json'

    role_menu_map = {
        Account.Role.SUPER_ADMIN: 'layout/partials/menu/vertical/json/vertical_menu_admin.json',
        Account.Role.ADMIN: 'layout/partials/menu/vertical/json/vertical_menu_admin.json',
        Account.Role.VENDOR: 'layout/partials/menu/vertical/json/vertical_menu_vendor.json',
        Account.Role.BD_VENDOR: 'layout/partials/menu/vertical/json/vertical_menu_vendor.json',
        Account.Role.USA_VENDOR: 'layout/partials/menu/vertical/json/vertical_menu_vendor.json',
        Account.Role.WMS: 'layout/partials/menu/vertical/json/vertical_menu_wms.json',
        Account.Role.CUSTOMER: 'layout/partials/menu/vertical/json/vertical_menu_customer.json',
    }
    return role_menu_map.get(role, 'layout/partials/menu/vertical/json/vertical_menu.json')



def is_admin_user(user):
    if not user or not user.is_authenticated:
        return False
    return has_role_permission(user, 'admin.access')


class VuxyVerticalLayoutMixin:
    """Class-Based Views (CBV)-এর জন্য সঠিক VUXY ভার্টিক্যাল লেআউট মিক্সিন"""
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update({"user": self.request.user})

        # ১. ইউজারের রোল অনুযায়ী সঠিক জেসন ফাইলের নাম নির্ধারণ করুন
        user_role = getattr(self.request.user, 'role', None)

        if self.request.user.is_superuser or user_role in [Account.Role.SUPER_ADMIN, Account.Role.ADMIN]:
            menu_file = 'vertical_menu_admin.json'
        elif is_vendor_role(user_role):
            menu_file = 'vertical_menu_vendor.json'
        elif user_role == Account.Role.WMS:
            menu_file = 'vertical_menu_wms.json'
        elif user_role == Account.Role.CUSTOMER:
            menu_file = 'vertical_menu_customer.json'
        else:
            menu_file = 'vertical_menu.json'

        full_menu_path = f"layout/partials/menu/vertical/json/{menu_file}"

        # জেসন ফাইলটি আসলেই কাজ করছে কি না বা খালি কি না তা সেফলি চেক করার জন্য
        # (যদি VUXY টেমপ্লেট মেকানিজম নিজে ফাইল রিড করে থাকে, তবে ফাইল ফিজিক্যালি চেক করুন)

        context.update({
            "menu_file": full_menu_path,
        })

        # ৩. টেমপ্লেট লেআউট ইনিশিয়ালাইজ করুন
        context = TemplateLayout.init(self, context)

        context.update({
            "layout": "vertical",
            "layout_path": TemplateHelper.set_layout("layout_vertical.html", context),
            "menu_file": full_menu_path,
        })

        context["menu_file"] = full_menu_path

        TemplateHelper.map_context(context)
        return context



class AdminRoleRequiredMixin:
    """শুধুমাত্র অ্যাডমিন রোল ভেরিফাই করার জন্য সিকিউরিটি মিক্সিন"""
    def dispatch(self, request, *args, **kwargs):
        if not has_role_permission(request.user, 'admin.access'):
            messages.error(request, "You are not authorized to view this page.")
            return redirect('/')
        return super().dispatch(request, *args, **kwargs)


class VendorRoleRequiredMixin:
    """শুধুমাত্র ভেন্ডর/সেলার ভেরিফাই করার জন্য সিকিউরিটি মিক্সিন"""
    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            messages.error(request, "Please sign in first.")
            return redirect('/')

        user_role = getattr(request.user, 'role', None)
        is_vendor = is_vendor_role(user_role)

        if not is_vendor:
            messages.error(request, "Access denied. Vendor account required.")
            return redirect('/')

        if request.user.vendor_status != Account.VendorStatus.APPROVED:
            return redirect('vendor_pending')

        return super().dispatch(request, *args, **kwargs)


class CustomerRoleRequiredMixin:
    """শুধুমাত্র কাস্টমার রোল ভেরিফাই করার জন্য সিকিউরিটি মিক্সিন"""
    def dispatch(self, request, *args, **kwargs):
        if not has_role_permission(request.user, 'customer.access'):
            messages.error(request, "Access denied.")
            return redirect('/')

        return super().dispatch(request, *args, **kwargs)






# ==========================================
# AUTHENTICATION & REGISTRATION VIEWS
# ==========================================
class UserLoginView(LoginView):
    form_class = LoginForm
    template_name = 'auth/login.html'

    def get_context_data(self, **kwargs):
        context = TemplateLayout.init(self, super().get_context_data(**kwargs))
        context.update({
            "layout": "front",
            "layout_path": TemplateHelper.set_layout("layout_front.html", context),
        })
        TemplateHelper.map_context(context)
        return context

    def get_success_url(self):
        return reverse_lazy('dashboard_redirect')

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and request.GET.get('switch') != '1':
            return redirect('dashboard_redirect')
        return super().dispatch(request, *args, **kwargs)

    def form_invalid(self, form):
        return super().form_invalid(form)



class RegisterView(CreateView):
    model = Account
    form_class = RegisterForm
    template_name = 'auth/register.html'
    success_url = reverse_lazy('login')

    def get_initial(self):
        initial = super().get_initial()
        country = self.request.GET.get('country', '').strip().upper()
        if country in ('BD', 'US'):
            initial['country'] = country
        return initial

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        if EmailOTPSettings.get_solo().email_otp_enabled:
            form.fields['email'].required = True
        return form

    def get_context_data(self, **kwargs):
        context = TemplateLayout.init(self, super().get_context_data(**kwargs))
        context.update({
            "layout": "front",
            "layout_path": TemplateHelper.set_layout("layout_front.html", context),
            "title": "Create an account",
            "email_verification_required": EmailOTPSettings.get_solo().email_otp_enabled,
        })
        TemplateHelper.map_context(context)
        return context

    def form_valid(self, form):
        user = form.save(commit=False)
        if EmailOTPSettings.get_solo().email_otp_enabled:
            user.is_active = False
        user.save()
        if is_vendor_role(user.role):
            shop_name = (form.cleaned_data.get('shop_name') or user.username).strip()
            VendorStore.objects.get_or_create(
                owner=user,
                defaults={'name': shop_name, 'slug': f'{slugify(shop_name)}-{user.pk}'},
            )
            success_message = "Seller registration submitted! Please verify your email and wait for admin approval."
        else:
            success_message = "Registration successful! Please login."
        return registration_success_response(self.request, user, success_message)


# class CustomerRegisterView(CreateView):
#     model = Account
#     form_class = CustomerRegistrationForm
#     template_name = 'auth/register_customer.html'
#     success_url = reverse_lazy('login')

#     def get_context_data(self, **kwargs):
#         context = TemplateLayout.init(self, super().get_context_data(**kwargs))
#         context.update({
#             "layout": "front",
#             "layout_path": TemplateHelper.set_layout("layout_front.html", context),
#             "title": "Customer Registration",
#         })
#         TemplateHelper.map_context(context)
#         return context

#     def form_valid(self, form):
#         user = form.save()
#         messages.success(self.request, "Registration successful! Please login.")
#         return super().form_valid(form)


# class VendorRegisterView(CreateView):
#     model = Account
#     form_class = VendorRegistrationForm
#     template_name = 'auth/register_vendor.html'
#     success_url = reverse_lazy('login')

#     def get_context_data(self, **kwargs):
#         context = TemplateLayout.init(self, super().get_context_data(**kwargs))
#         context.update({
#             "layout": "front",
#             "layout_path": TemplateHelper.set_layout("layout_front.html", context),
#             "title": "Vendor Registration",
#         })
#         TemplateHelper.map_context(context)
#         return context

#     def form_valid(self, form):
#         user = form.save()
#         shop_name = form.cleaned_data['shop_name'].strip()
#         VendorStore.objects.create(
#             owner=user,
#             name=shop_name,
#             slug=f'{slugify(shop_name)}-{user.pk}',
#         )
#         messages.success(self.request, "Vendor registration successful! Please wait for admin approval.")
#         return super().form_valid(form)


def _send_password_reset_email(request, user):
    """Send a secure password reset link. Never raises if SMTP is not configured."""
    uidb64 = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    reset_path = reverse('password_reset_confirm', kwargs={'uidb64': uidb64, 'token': token})
    reset_link = request.build_absolute_uri(reset_path)
    timeout_minutes = max(1, int(getattr(settings, 'PASSWORD_RESET_TIMEOUT', 259200) // 60))
    context_dict = {
        'name': user.get_full_name() or user.username,
        'reset_link': reset_link,
        'expiry': timeout_minutes,
    }
    try:
        send_dynamic_email(
            'password_reset',
            user.email,
            context_dict,
            fallback_subject="DeshDoor password reset request",
            fallback_body=(
                "Dear [name],\n\n"
                "We received a request to reset your password.\n\n"
                "Click the link below to reset your password: [reset_link]\n\n"
                "This link will expire in [expiry] minutes.\n\n"
                "If you did not request this, please ignore this email."
            ),
        )
    except Exception:
        logger.exception("Could not send password reset email for account %s", user.pk)


def _get_user_from_reset_link(uidb64, token):
    try:
        uid = force_str(urlsafe_base64_decode(uidb64))
        user = Account.objects.get(pk=uid)
    except (TypeError, ValueError, OverflowError, Account.DoesNotExist):
        return None
    if user.is_active and default_token_generator.check_token(user, token):
        return user
    return None


class PasswordResetRequestView(View):
    template_name = 'auth/password_reset.html'

    def get_context(self, form=None):
        context = TemplateLayout.init(self, {
            'layout': 'front',
            'title': 'Forgot Password',
            'form': form or PasswordResetRequestForm(),
        })
        context['layout_path'] = TemplateHelper.set_layout('layout_front.html', context)
        TemplateHelper.map_context(context)
        return context

    def get(self, request):
        return render(request, self.template_name, self.get_context())

    def post(self, request):
        form = PasswordResetRequestForm(request.POST)
        if form.is_valid():
            email = form.cleaned_data['email'].strip()
            user = Account.objects.filter(email__iexact=email, is_active=True).first()
            if user and user.email:
                _send_password_reset_email(request, user)
            return redirect('password_reset_done')
        return render(request, self.template_name, self.get_context(form))


class PasswordResetDoneView(TemplateView):
    template_name = 'auth/password_reset_done.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context = TemplateLayout.init(self, context)
        context.update({
            'layout': 'front',
            'layout_path': TemplateHelper.set_layout('layout_front.html', context),
            'title': 'Check Your Email',
        })
        TemplateHelper.map_context(context)
        return context


class PasswordResetConfirmView(View):
    template_name = 'auth/password_reset_confirm.html'

    def get_context(self, uidb64, token, form=None, validlink=True):
        context = TemplateLayout.init(self, {
            'layout': 'front',
            'title': 'Set New Password',
            'validlink': validlink,
            'uidb64': uidb64,
            'token': token,
            'form': form,
        })
        context['layout_path'] = TemplateHelper.set_layout('layout_front.html', context)
        TemplateHelper.map_context(context)
        return context

    def get(self, request, uidb64, token):
        user = _get_user_from_reset_link(uidb64, token)
        if not user:
            return render(
                request,
                self.template_name,
                self.get_context(uidb64, token, validlink=False),
            )
        return render(
            request,
            self.template_name,
            self.get_context(uidb64, token, form=SetNewPasswordForm(user=user)),
        )

    def post(self, request, uidb64, token):
        user = _get_user_from_reset_link(uidb64, token)
        if not user:
            return render(
                request,
                self.template_name,
                self.get_context(uidb64, token, validlink=False),
            )
        form = SetNewPasswordForm(request.POST, user=user)
        if form.is_valid():
            user.set_password(form.cleaned_data['new_password1'])
            user.save(update_fields=['password'])
            messages.success(
                request,
                "Your password has been reset successfully. Please sign in with your new password.",
            )
            return redirect('login')
        return render(
            request,
            self.template_name,
            self.get_context(uidb64, token, form=form),
        )


class UserLogoutView(LogoutView):
    next_page = reverse_lazy('login')

    def dispatch(self, request, *args, **kwargs):
        messages.info(request, "You have been logged out.")
        return super().dispatch(request, *args, **kwargs)





# ==========================================
# DASHBOARD REDIRECT ROUTER
# ==========================================

@login_required
def dashboard_redirect_view(request):
    if not request.user.is_authenticated:
        return redirect('login')

    user_role = getattr(request.user, 'role', None)

    if user_role == Account.Role.ADMIN and not request.user.is_staff and not request.user.is_superuser:
        return redirect('/')

    if is_admin_user(request.user):
        return redirect('admin_dashboard')

    elif is_vendor_role(user_role):
        if request.user.vendor_status != Account.VendorStatus.APPROVED:
            return redirect('vendor_pending')
        return redirect('vendor_dashboard')
    elif user_role == Account.Role.WMS and has_role_permission(request.user, 'wms.access'):
        return redirect('wms_dashboard')
    elif user_role == Account.Role.CUSTOMER and has_role_permission(request.user, 'customer.access'):
        return redirect('customer_dashboard')

    return redirect('/')


# ==========================================
# DASHBOARDS & PANEL VIEWS
# ==========================================



class AdminDashboardView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, TemplateView):
    template_name = 'dashboards/admin_dashboard_modern.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        from decimal import Decimal

        from django.db.models import Count, Q, Sum

        from apps.orders.models import Order
        from apps.products.models import Brand, Category, Product
        from apps.vendor.models import SellerOrderCommission, SellerSubscription

        # 1. Multi-Vendor Platform Financial & Order Metrics (Optimized into 1 aggregation query)
        order_metrics = Order.objects.aggregate(
            total_revenue=Sum('total_amount'),
            total_orders=Count('id'),
            pending_orders=Count('id', filter=Q(status='pending')),
            processing_orders=Count('id', filter=Q(status__in=['processing', 'confirmed'])),
            shipped_orders=Count('id', filter=Q(status='shipped')),
            delivered_orders=Count('id', filter=Q(status='delivered')),
            cancelled_orders=Count('id', filter=Q(status='cancelled')),
        )

        # 2. Multi-Vendor Catalog Metrics
        total_products_count = Product.objects.count()
        total_categories_count = Category.objects.count()
        total_brands_count = Brand.objects.count()

        # 3. Sellers & Vendors
        all_vendors_qs = Account.objects.filter(
            role__in=[Account.Role.SELLER, Account.Role.BD_VENDOR, Account.Role.USA_VENDOR, 'VENDOR', 'seller', 'vendor']
        ).select_related('store').order_by('-date_joined')

        pending_vendors_qs = all_vendors_qs.filter(
            vendor_status__in=[Account.VendorStatus.PENDING, 'PENDING', 'pending']
        )

        approved_vendors_qs = all_vendors_qs.filter(
            vendor_status__in=[Account.VendorStatus.APPROVED, 'APPROVED', 'approved']
        )

        top_sellers = Account.objects.filter(
            role__in=[Account.Role.SELLER, Account.Role.BD_VENDOR, Account.Role.USA_VENDOR, 'VENDOR', 'seller', 'vendor']
        ).annotate(product_count=Count('products')).select_related('store').order_by('-product_count')[:6]

        # 4. Customers & Users (Super Admin excluded)
        non_super_users = Account.objects.exclude(
            Q(role=Account.Role.SUPER_ADMIN) | Q(is_superuser=True)
        )
        customer_count = non_super_users.filter(role__in=[Account.Role.CUSTOMER, 'customer', 'CUSTOMER']).count()
        recent_users_qs = non_super_users.select_related('store').order_by('-date_joined')[:7]

        # 5. Recent Multi-Vendor Orders
        recent_orders = Order.objects.prefetch_related(
            'items__product__vendor__store'
        ).select_related('user').order_by('-created_at')[:7]

        # 6. Commission Metrics
        comm_stats = SellerOrderCommission.objects.aggregate(
            total_admin_commission=Sum('admin_commission_amount'),
            total_seller_earnings=Sum('seller_earning_amount'),
        )

        context.update({
            'title': 'Multi-Vendor Admin Control Center',
            # Revenue & Orders
            'total_revenue': order_metrics['total_revenue'] or Decimal('0.00'),
            'total_orders_count': order_metrics['total_orders'] or 0,
            'pending_orders_count': order_metrics['pending_orders'] or 0,
            'processing_orders_count': order_metrics['processing_orders'] or 0,
            'shipped_orders_count': order_metrics['shipped_orders'] or 0,
            'delivered_orders_count': order_metrics['delivered_orders'] or 0,
            'cancelled_orders_count': order_metrics['cancelled_orders'] or 0,
            'recent_orders': recent_orders,
            # Multi-Vendor Catalog
            'total_products_count': total_products_count,
            'total_categories_count': total_categories_count,
            'total_brands_count': total_brands_count,
            # Sellers
            'vendor_count': all_vendors_qs.count(),
            'approved_vendors_count': approved_vendors_qs.count(),
            'pending_vendors': pending_vendors_qs,
            'pending_vendors_count': pending_vendors_qs.count(),
            'top_sellers': top_sellers,
            # Users (Excluding Super Admin)
            'customer_count': customer_count,
            'total_users_count': non_super_users.count(),
            'recent_users': recent_users_qs,
            # Subscriptions & Commissions
            'total_admin_commission': comm_stats['total_admin_commission'] or Decimal('0.00'),
            'total_seller_earnings': comm_stats['total_seller_earnings'] or Decimal('0.00'),
            'active_subscriptions_count': SellerSubscription.objects.filter(status='active').count(),
            'access_roles': [
                {
                    'key': Account.Role.SUPER_ADMIN,
                    'label': 'Super Admin',
                    'description': 'Full platform access',
                    'scope': 'All modules and warehouses',
                    'icon': 'ti ti-crown',
                    'tone': 'violet',
                    'count': Account.objects.filter(role=Account.Role.SUPER_ADMIN).count(),
                    'filterable': False,
                    'capabilities': ['All permissions'],
                },
                {
                    'key': Account.Role.ADMIN,
                    'label': 'Admin',
                    'description': 'Platform operations',
                    'scope': 'Users, catalog, orders, vendors and WMS',
                    'icon': 'ti ti-shield-check',
                    'tone': 'blue',
                    'count': Account.objects.filter(role=Account.Role.ADMIN).count(),
                    'filterable': True,
                    'capabilities': ['Users', 'Catalog', 'Orders', 'Vendors', 'WMS'],
                },
                {
                    'key': Account.Role.SELLER,
                    'label': 'Seller accounts',
                    'description': 'Legacy and regional seller accounts',
                    'scope': 'Own products and orders; WMS access is not granted by default',
                    'icon': 'ti ti-building-store',
                    'tone': 'green',
                    'count': Account.objects.filter(role__in=[Account.Role.SELLER, Account.Role.BD_VENDOR, Account.Role.USA_VENDOR]).count(),
                    'filterable': True,
                    'capabilities': ['Own products', 'Own orders'],
                },
                {
                    'key': Account.Role.BD_VENDOR,
                    'label': 'BD Vendor',
                    'description': 'Bangladesh seller account',
                    'scope': 'Own products and orders; WMS access is blocked by default',
                    'icon': 'ti ti-building-store',
                    'tone': 'green',
                    'count': Account.objects.filter(role=Account.Role.BD_VENDOR).count(),
                    'filterable': True,
                    'capabilities': ['Own products', 'Own orders', 'BD scope if granted WMS'],
                },
                {
                    'key': Account.Role.USA_VENDOR,
                    'label': 'USA Vendor',
                    'description': 'United States seller account',
                    'scope': 'Own products and orders; WMS access is blocked by default',
                    'icon': 'ti ti-building-store',
                    'tone': 'cyan',
                    'count': Account.objects.filter(role=Account.Role.USA_VENDOR).count(),
                    'filterable': True,
                    'capabilities': ['Own products', 'Own orders', 'USA scope if granted WMS'],
                },
                {
                    'key': Account.Role.WMS,
                    'label': 'WMS',
                    'description': 'Warehouse operations',
                    'scope': 'Inventory across BD and USA warehouses',
                    'icon': 'ti ti-building-warehouse',
                    'tone': 'orange',
                    'count': Account.objects.filter(role=Account.Role.WMS).count(),
                    'filterable': True,
                    'capabilities': ['Warehouse stock', 'Transfers', 'Inventory ledger'],
                },
                {
                    'key': Account.Role.CUSTOMER,
                    'label': 'Customer',
                    'description': 'Marketplace buyer account',
                    'scope': 'Own profile, addresses and orders',
                    'icon': 'ti ti-user',
                    'tone': 'rose',
                    'count': Account.objects.filter(role=Account.Role.CUSTOMER).count(),
                    'filterable': True,
                    'capabilities': ['Own profile', 'Own addresses', 'Own orders'],
                },
            ],
            'vendor_stores_kyc': VendorStore.objects.select_related('owner').order_by('-updated_at')[:10],
            'pending_kyc_count': VendorStore.objects.filter(kyc_status=VendorStore.KYCStatus.PENDING).count(),
        })
        return context


class VendorApprovalView(AdminRoleRequiredMixin, TemplateView):
    def post(self, request, vendor_id, action):
        vendor = get_object_or_404(
            Account,
            Q(pk=vendor_id) & Q(role__in=[Account.Role.SELLER, Account.Role.BD_VENDOR, Account.Role.USA_VENDOR, 'VENDOR', 'seller', 'vendor'])
        )
        if action == 'approve':
            vendor.vendor_status = Account.VendorStatus.APPROVED
            message = f"Seller '{vendor.username}' has been approved."
        elif action == 'reject':
            vendor.vendor_status = Account.VendorStatus.REJECTED
            message = f"Seller '{vendor.username}' application has been rejected."
        else:
            raise PermissionDenied
        vendor.save(update_fields=['vendor_status'])
        from apps.setting.notifications import notify_user_email_and_sms
        if action == 'approve':
            notify_user_email_and_sms(
                vendor,
                'DeshDoor Seller Account Approved',
                f"Congratulations {vendor.username}! Your DeshDoor seller account has been approved. You can now upload products.",
                f"DeshDoor: Congratulations! Your seller account ({vendor.username}) is approved.",
                template_key='vendor_approved',
                context_dict={'name': vendor.username, 'store_name': getattr(vendor, 'store', None) and getattr(vendor.store, 'name', '') or vendor.username},
            )
        else:
            notify_user_email_and_sms(
                vendor,
                'DeshDoor Seller Application Update',
                f"Sorry {vendor.username}, your DeshDoor seller application was not approved.",
                f"DeshDoor: Your seller application ({vendor.username}) was rejected.",
                template_key='vendor_rejected',
                context_dict={'name': vendor.username, 'reason': 'Application not approved'},
            )
        messages.success(request, message)

        next_url = request.POST.get('next') or request.META.get('HTTP_REFERER') or reverse_lazy('admin_dashboard')
        return redirect(next_url)


class AdminUserListView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, ListView):
    model = Account
    template_name = 'dashboards/admin_user_list.html'
    context_object_name = 'users_list'
    paginate_by = 15
    view_mode = 'all'

    VENDOR_ROLES = [
        Account.Role.SELLER,
        Account.Role.BD_VENDOR,
        Account.Role.USA_VENDOR,
        'VENDOR',
        'seller',
        'vendor',
    ]

    def get_queryset(self):
        # Super Admin is excluded from All Users list
        qs = Account.objects.select_related('store').exclude(
            Q(role=Account.Role.SUPER_ADMIN) | Q(is_superuser=True)
        ).order_by('-date_joined')

        if self.view_mode == 'vendors':
            qs = qs.filter(role__in=self.VENDOR_ROLES)
        elif self.view_mode == 'customers':
            qs = qs.filter(role__in=[Account.Role.CUSTOMER, 'customer'])

        q = self.request.GET.get('q', '').strip()
        if q:
            qs = qs.filter(
                Q(username__icontains=q) |
                Q(email__icontains=q) |
                Q(phone_number__icontains=q) |
                Q(first_name__icontains=q) |
                Q(last_name__icontains=q) |
                Q(store__name__icontains=q)
            )

        role = self.request.GET.get('role', '').strip()
        if role and role != 'ALL':
            if role in ['VENDOR', 'SELLER']:
                qs = qs.filter(role__in=[Account.Role.SELLER, Account.Role.BD_VENDOR, Account.Role.USA_VENDOR, 'VENDOR', 'seller', 'vendor'])
                qs = qs.filter(role__in=self.VENDOR_ROLES)
            elif role == 'BD_VENDOR':
                qs = qs.filter(Q(role=Account.Role.BD_VENDOR) | (Q(store__country='BD') & ~Q(role=Account.Role.USA_VENDOR)))
            elif role == 'USA_VENDOR':
                qs = qs.filter(Q(role=Account.Role.USA_VENDOR) | (Q(store__country='US') & ~Q(role=Account.Role.BD_VENDOR)))
            elif role == 'ADMIN':
                qs = qs.filter(role=Account.Role.ADMIN)
            elif role == 'CUSTOMER':
                qs = qs.filter(role=Account.Role.CUSTOMER)
                qs = qs.filter(role__in=[Account.Role.CUSTOMER, 'customer'])
            else:
                qs = qs.filter(role=role)

        country = self.request.GET.get('country', '').strip().upper()
        if country in ('BD', 'US'):
            if country == 'BD':
                qs = qs.filter(Q(role=Account.Role.BD_VENDOR) | (Q(store__country='BD') & ~Q(role=Account.Role.USA_VENDOR)))
            else:
                qs = qs.filter(Q(role=Account.Role.USA_VENDOR) | (Q(store__country='US') & ~Q(role=Account.Role.BD_VENDOR)))

        status = self.request.GET.get('status', '').strip()
        if status == 'active':
            qs = qs.filter(is_active=True)
        elif status == 'inactive':
            qs = qs.filter(is_active=False)
        elif status == 'pending':
            qs = qs.filter(vendor_status__in=[Account.VendorStatus.PENDING, 'PENDING', 'pending'])
        elif status == 'approved':
            qs = qs.filter(vendor_status__in=[Account.VendorStatus.APPROVED, 'APPROVED', 'approved'])
        elif status == 'rejected':
            qs = qs.filter(vendor_status__in=[Account.VendorStatus.REJECTED, 'REJECTED', 'rejected'])

        return qs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        base_qs = Account.objects.exclude(Q(role=Account.Role.SUPER_ADMIN) | Q(is_superuser=True))
        vendors_qs = base_qs.filter(role__in=self.VENDOR_ROLES)
        bd_vendor_count = vendors_qs.filter(Q(role=Account.Role.BD_VENDOR) | (Q(store__country='BD') & ~Q(role=Account.Role.USA_VENDOR))).count()
        usa_vendor_count = vendors_qs.filter(Q(role=Account.Role.USA_VENDOR) | (Q(store__country='US') & ~Q(role=Account.Role.BD_VENDOR))).count()

        if self.view_mode == 'vendors':
            page_heading = 'All Vendors'
            page_subtitle = 'Manage BD & USA sellers, filter by region, and monitor store KYC status.'
        elif self.view_mode == 'customers':
            page_heading = 'All Customers'
            page_subtitle = 'View, search, and manage registered customer accounts.'
        else:
            page_heading = 'All Users Directory'
            page_subtitle = 'Search, filter, edit roles, manage store approvals, and control user access.'

        context.update({
            'title': 'User Management',
            'title': page_heading,
            'page_heading': page_heading,
            'page_subtitle': page_subtitle,
            'view_mode': self.view_mode,
            'q': self.request.GET.get('q', ''),
            'current_role': self.request.GET.get('role', 'ALL'),
            'current_country': self.request.GET.get('country', 'ALL').upper(),
            'current_status': self.request.GET.get('status', 'ALL'),
            'total_users_count': base_qs.count(),
            'customer_count': base_qs.filter(role__in=[Account.Role.CUSTOMER, 'customer']).count(),
            'vendor_count': vendors_qs.count(),
            'bd_vendor_count': bd_vendor_count,
            'usa_vendor_count': usa_vendor_count,
            'pending_vendors_count': vendors_qs.filter(
                vendor_status__in=[Account.VendorStatus.PENDING, 'pending', 'PENDING']
            ).count(),
            'admin_count': base_qs.filter(role=Account.Role.ADMIN).count(),
        })
        return context


class AdminUserDetailView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, DetailView):
    model = Account
    template_name = 'dashboards/admin_user_detail.html'
    context_object_name = 'target_user'

    VENDOR_ROLES = [
        Account.Role.SELLER,
        Account.Role.BD_VENDOR,
        Account.Role.USA_VENDOR,
        'VENDOR',
        'seller',
        'vendor',
    ]

    def get_queryset(self):
        return Account.objects.exclude(
            Q(role=Account.Role.SUPER_ADMIN) | Q(is_superuser=True)
        ).select_related('store')

    def get_context_data(self, **kwargs):
        from decimal import Decimal

        from django.db.models import Count, Q, Sum

        from apps.orders.models import Order
        from apps.products.models import Product, ProductReview, Wishlist
        from apps.vendor.models import (
            SellerSubscription,
            SellerWithdrawalRequest,
            VendorStore,
        )
        from apps.vendor.utils import (
            build_payout_details_snapshot,
            get_seller_balance_summary,
        )

        context = super().get_context_data(**kwargs)
        target_user = self.object

        try:
            store = target_user.store
        except VendorStore.DoesNotExist:
            store = None

        is_vendor = target_user.role in self.VENDOR_ROLES or store is not None

        from .models import EmailVerificationOTP

        email_verified = bool(
            target_user.email
            and not EmailVerificationOTP.objects.filter(user=target_user).exists()
        )

        context.update({
            'target_user': target_user,
            'is_vendor': is_vendor,
            'store': store,
            'email_verified': email_verified,
            'title': f'User Details: {target_user.username}',
            'back_url': reverse('admin_vendor_list') if is_vendor else reverse('admin_customer_list'),
            'back_label': 'Back to Vendors' if is_vendor else 'Back to Customers',
        })

        if is_vendor:
            vendor_products = Product.objects.filter(vendor=target_user)
            product_stats = vendor_products.aggregate(
                total=Count('id'),
                active=Count('id', filter=Q(is_active=True)),
            )
            recent_products = vendor_products.order_by('-created_at')[:10]

            vendor_orders = (
                Order.objects.filter(items__product__vendor=target_user)
                .distinct()
            )
            recent_orders = (
                vendor_orders.prefetch_related('items__product')
                .order_by('-created_at')[:10]
            )
            delivered_sales = (
                vendor_orders.filter(status=Order.StatusChoice.DELIVERED)
                .aggregate(s=Sum('total_amount'))['s']
                or Decimal('0.00')
            )

            try:
                balance = get_seller_balance_summary(target_user, store)
            except Exception:
                logger.exception('Could not load seller balance for account %s', target_user.pk)
                balance = None

            withdrawals_qs = SellerWithdrawalRequest.objects.filter(seller=target_user)
            recent_withdrawals = withdrawals_qs.order_by('-requested_at')[:10]

            subscription = (
                SellerSubscription.objects.filter(seller=target_user)
                .select_related('plan')
                .first()
            )

            kyc_fields = []
            kyc_documents = []
            payout_rows = []
            if store:
                if store.country == VendorStore.Country.US:
                    kyc_fields = [
                        ('EIN / SSN (Last 4)', store.ein_or_ssn_last4),
                        ('US Street Address', store.us_street_address),
                        ('US City', store.us_city),
                        ('US State', store.us_state),
                        ('US ZIP Code', store.us_zip_code),
                    ]
                    kyc_documents = [
                        {'label': 'US Business / LLC Document', 'file': store.us_business_license_document},
                        {'label': 'US Gov ID / Passport', 'file': store.us_gov_id_document},
                    ]
                else:
                    kyc_fields = [
                        ('NID Number', store.nid_number),
                        ('Trade License Number', store.trade_license_number),
                        ('TIN / BIN Number', store.tin_number),
                        ('District', store.bd_district),
                        ('City / Thana', store.bd_city),
                        ('BD Address', store.bd_address),
                    ]
                    kyc_documents = [
                        {'label': 'NID Front Document', 'file': store.nid_front_document},
                        {'label': 'NID Back Document', 'file': store.nid_back_document},
                        {'label': 'Trade License Document', 'file': store.trade_license_document},
                    ]

                snapshot = build_payout_details_snapshot(store)
                labels = {
                    'payout_method_label': 'Payout Method',
                    'country': 'Country',
                    'payout_currency': 'Payout Currency',
                    'account_holder_name': 'Account Holder Name',
                    'bank_name': 'Bank Name',
                    'bank_account_number': 'Bank Account Number',
                    'bank_branch_name': 'Branch Name',
                    'bank_routing_number': 'Routing Number',
                    'mobile_banking_provider': 'MFS Provider',
                    'mobile_banking_number': 'MFS Number',
                    'ach_routing_number': 'ACH Routing Number',
                    'ach_account_number': 'ACH Account Number',
                    'us_bank_name': 'US Bank Name',
                    'us_payout_email': 'PayPal / Stripe Email',
                }
                payout_rows = [
                    (labels.get(key, key.replace('_', ' ').title()), value)
                    for key, value in snapshot.items()
                    if value not in (None, '')
                ]
                for doc in kyc_documents:
                    name = (doc['file'].name if doc['file'] else '').lower()
                    doc['is_image'] = name.endswith(('.jpg', '.jpeg', '.png', '.webp', '.gif'))

            context.update({
                'total_products_count': product_stats['total'] or 0,
                'active_products_count': product_stats['active'] or 0,
                'recent_products': recent_products,
                'total_orders_count': vendor_orders.count(),
                'delivered_sales': delivered_sales,
                'recent_orders': recent_orders,
                'balance': balance,
                'recent_withdrawals': recent_withdrawals,
                'withdrawals_count': withdrawals_qs.count(),
                'pending_withdrawals_count': withdrawals_qs.filter(
                    status=SellerWithdrawalRequest.Status.PENDING
                ).count(),
                'subscription': subscription,
                'kyc_fields': kyc_fields,
                'kyc_documents': kyc_documents,
                'payout_rows': payout_rows,
            })
        else:
            customer_orders = Order.objects.filter(user=target_user)
            recent_orders = (
                customer_orders.prefetch_related('items__product')
                .order_by('-created_at')[:10]
            )
            order_stats = customer_orders.aggregate(
                total=Count('id'),
                total_spent=Sum(
                    'total_amount',
                    filter=~Q(status__in=[Order.StatusChoice.CANCELLED, Order.StatusChoice.RETURNED]),
                ),
            )
            reviews_qs = ProductReview.objects.filter(user=target_user).select_related('product')

            context.update({
                'addresses': CustomerAddress.objects.filter(user=target_user).order_by(
                    '-is_default_shipping', '-created_at'
                ),
                'total_orders_count': order_stats['total'] or 0,
                'total_spent': order_stats['total_spent'] or Decimal('0.00'),
                'recent_orders': recent_orders,
                'wishlist_count': Wishlist.objects.filter(user=target_user).count(),
                'reviews_count': reviews_qs.count(),
                'recent_reviews': reviews_qs.order_by('-created_at')[:10],
            })

        return context

    def post(self, request, *args, **kwargs):
        from django.utils import timezone
        from apps.vendor.models import VendorStore

        self.object = self.get_object()
        kyc_action = request.POST.get('kyc_action', '').strip()
        if kyc_action in ('approve', 'reject'):
            try:
                store = self.object.store
            except VendorStore.DoesNotExist:
                store = None
            if not store:
                messages.error(request, 'This vendor does not have a store profile.')
                return redirect('admin_user_detail', pk=self.object.pk)

            if kyc_action == 'approve':
                store.kyc_status = VendorStore.KYCStatus.VERIFIED
                store.kyc_verified_at = timezone.now()
                store.kyc_verified_by = request.user
                store.kyc_rejection_reason = ''
                store.save(update_fields=['kyc_status', 'kyc_verified_at', 'kyc_verified_by', 'kyc_rejection_reason', 'updated_at'])
                messages.success(request, f'KYC approved for {store.name}.')
            else:
                reason = request.POST.get('rejection_reason', '').strip() or 'Documents incomplete or invalid.'
                store.kyc_status = VendorStore.KYCStatus.REJECTED
                store.kyc_rejection_reason = reason
                store.kyc_verified_at = None
                store.kyc_verified_by = request.user
                store.save(update_fields=['kyc_status', 'kyc_rejection_reason', 'kyc_verified_at', 'kyc_verified_by', 'updated_at'])
                messages.warning(request, f'KYC rejected for {store.name}.')

        return redirect('admin_user_detail', pk=self.object.pk)


class AdminUserCreateView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, CreateView):
    model = Account
    form_class = AdminUserCreateForm
    template_name = 'dashboards/admin_user_form.html'
    success_url = reverse_lazy('admin_user_list')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update({
            'title': 'Add New User',
            'mode': 'create',
        })
        return context

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, f"User '{self.object.username}' has been created successfully.")
        return response


class AdminUserEditView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, UpdateView):
    model = Account
    form_class = AdminUserEditForm
    template_name = 'dashboards/admin_user_form.html'
    success_url = reverse_lazy('admin_user_list')

    def dispatch(self, request, *args, **kwargs):
        obj = self.get_object()
        if obj.is_superuser or obj.role == Account.Role.SUPER_ADMIN:
            messages.error(request, "Super Admin accounts can only be managed from the Django admin panel (/jbdit94/).")
            return redirect('admin_user_list')
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update({
            'title': f'Edit User: {self.object.username}',
            'mode': 'edit',
            'user_obj': self.object,
        })
        return context

    def form_valid(self, form):
        response = super().form_valid(form)
        store = getattr(self.object, 'store', None)
        if store and self.object.role in (Account.Role.BD_VENDOR, Account.Role.USA_VENDOR):
            target_country = 'US' if self.object.role == Account.Role.USA_VENDOR else 'BD'
            if store.country != target_country:
                store.country = target_country
                store.save(update_fields=['country'])
        messages.success(self.request, f"User '{self.object.username}' has been updated successfully.")
        return response


class AdminUserDeleteView(AdminRoleRequiredMixin, TemplateView):
    def post(self, request, pk):
        user_to_delete = get_object_or_404(Account, pk=pk)

        if user_to_delete == request.user:
            messages.error(request, "You cannot delete your own account!")
            return redirect('admin_user_list')

        if user_to_delete.is_superuser or user_to_delete.role == Account.Role.SUPER_ADMIN:
            messages.error(request, "Super Admin accounts cannot be deleted from the dashboard. Use the Django admin panel.")
            return redirect('admin_user_list')

        username = user_to_delete.username
        user_to_delete.delete()
        messages.success(request, f"User '{username}' deleted successfully.")

        next_url = request.POST.get('next') or reverse_lazy('admin_user_list')
        return redirect(next_url)





class AdminProfileView(LoginRequiredMixin, AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, TemplateView):
    template_name = 'dashboards/admin_profile.html'
    login_url = 'login'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        context['profile_form'] = kwargs.get('profile_form') or AdminProfileForm(instance=user)
        context['password_form'] = kwargs.get('password_form') or CustomerPasswordChangeForm(user=user)
        context['active_tab'] = kwargs.get('active_tab', 'profile')
        context['title'] = 'Admin Profile & Account'
        return context

    def post(self, request, *args, **kwargs):
        action = request.POST.get('action', 'update_profile')
        user = request.user

        if action == 'update_profile':
            profile_form = AdminProfileForm(request.POST, request.FILES, instance=user)
            if profile_form.is_valid():
                profile_form.save()
                messages.success(request, "Your profile information has been updated successfully!")
                return redirect('admin_profile')
            messages.error(request, "There were errors updating your profile. Please check the fields and try again.")
            return self.render_to_response(self.get_context_data(profile_form=profile_form, active_tab='profile'))

        if action == 'change_password':
            password_form = CustomerPasswordChangeForm(user, request.POST)
            if password_form.is_valid():
                user.set_password(password_form.cleaned_data['new_password'])
                user.save()
                update_session_auth_hash(request, user)
                messages.success(request, "Your password has been changed successfully!")
                return redirect('admin_profile')
            messages.error(request, "Password change failed. Please provide valid password details.")
            return self.render_to_response(self.get_context_data(password_form=password_form, active_tab='password'))

        return redirect('admin_profile')


class VendorPendingView(LoginRequiredMixin, VuxyVerticalLayoutMixin, TemplateView):
    template_name = 'auth/vendor_pending.html'

    def dispatch(self, request, *args, **kwargs):
        user_role = getattr(request.user, 'role', None)
        if not is_vendor_role(user_role):
            return redirect('dashboard_redirect')
        return super().dispatch(request, *args, **kwargs)



class VendorDashboardView(VendorRoleRequiredMixin, VuxyVerticalLayoutMixin, TemplateView):
    template_name = 'dashboards/vendor_dashboard.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        from decimal import Decimal

        from django.db.models import Count, Q, Sum

        from apps.inventory_ledger.models import WarehouseStock
        from apps.orders.models import Order
        from apps.products.models import Product
        from apps.vendor.models import SellerOrderCommission, SellerSubscription

        # 1. Product Stats
        vendor_products = Product.objects.filter(vendor=user)
        prod_stats = vendor_products.aggregate(
            total=Count('id'),
            published=Count('id', filter=Q(status='published', is_active=True)),
            pending_approval=Count('id', filter=Q(status='pending_approval')),
            rejected=Count('id', filter=Q(status='rejected')),
            out_of_stock=Count('id', filter=Q(is_in_stock=False)),
        )

        # 1b. Dual-Warehouse Inventory (BD & USA) & Low Stock Alerts
        wh_stocks = WarehouseStock.objects.filter(product__vendor=user).select_related('warehouse', 'product')
        bd_stock_total = sum(s.quantity_on_hand for s in wh_stocks if s.warehouse.country_code == 'BD')
        usa_stock_total = sum(s.quantity_on_hand for s in wh_stocks if s.warehouse.country_code == 'US')
        low_stock_alerts = [
            {
                'product': s.product,
                'warehouse': s.warehouse.code,
                'qty': s.quantity_on_hand,
                'reorder_level': s.reorder_level,
            }
            for s in wh_stocks
            if s.quantity_on_hand <= s.reorder_level
        ][:8]
        if not low_stock_alerts:
            low_stock_alerts = [
                {
                    'product': p,
                    'warehouse': 'Catalog',
                    'qty': p.stock_qty if p.stock_qty is not None else 0,
                    'reorder_level': 5,
                }
                for p in vendor_products.filter(Q(is_in_stock=False) | Q(stock_qty__lte=5))[:8]
            ]

        # 2. Seller Orders
        seller_orders_qs = Order.objects.filter(
            items__product__vendor=user
        ).exclude(status=Order.StatusChoice.PENDING).distinct()

        order_stats = seller_orders_qs.aggregate(
            total=Count('id'),
            processing=Count('id', filter=Q(status=Order.StatusChoice.PROCESSING)),
            packaging=Count('id', filter=Q(status=Order.StatusChoice.PACKAGING)),
            ready_for_admin=Count('id', filter=Q(status=Order.StatusChoice.READY_FOR_ADMIN)),
            delivered=Count('id', filter=Q(status=Order.StatusChoice.DELIVERED)),
            cancelled=Count('id', filter=Q(status=Order.StatusChoice.CANCELLED)),
        )

        # 3. Financial & Earnings Stats
        commissions = SellerOrderCommission.objects.filter(seller=user)
        fin_stats = commissions.aggregate(
            total_sales=Sum('total_item_amount'),
            total_earnings=Sum('seller_earning_amount'),
            pending_earnings=Sum('seller_earning_amount', filter=Q(is_settled=False)),
            settled_earnings=Sum('seller_earning_amount', filter=Q(is_settled=True)),
            admin_commission=Sum('admin_commission_amount'),
        )

        # 4. Subscription info
        subscription = SellerSubscription.objects.filter(seller=user).select_related('plan').first()

        # 5. Recent Orders (with items for this vendor)
        recent_orders = seller_orders_qs.prefetch_related('items__product').order_by('-created_at')[:6]
        recent_products = vendor_products.order_by('-created_at')[:5]

        context.update({
            'title': 'Seller Dashboard',
            'store': getattr(user, 'store', None),
            # Products
            'total_products_count': prod_stats['total'] or 0,
            'published_products_count': prod_stats['published'] or 0,
            'pending_approval_products_count': prod_stats['pending_approval'] or 0,
            'rejected_products_count': prod_stats['rejected'] or 0,
            'out_of_stock_products_count': prod_stats['out_of_stock'] or 0,
            'bd_stock_total': bd_stock_total,
            'usa_stock_total': usa_stock_total,
            'low_stock_alerts': low_stock_alerts,
            'recent_products': recent_products,
            # Orders
            'total_orders_count': order_stats['total'] or 0,
            'processing_orders_count': order_stats['processing'] or 0,
            'packaging_orders_count': order_stats['packaging'] or 0,
            'ready_for_admin_count': order_stats['ready_for_admin'] or 0,
            'delivered_orders_count': order_stats['delivered'] or 0,
            'recent_orders': recent_orders,
            # Financials
            'total_sales': fin_stats['total_sales'] or Decimal('0.00'),
            'total_earnings': fin_stats['total_earnings'] or Decimal('0.00'),
            'pending_earnings': fin_stats['pending_earnings'] or Decimal('0.00'),
            'settled_earnings': fin_stats['settled_earnings'] or Decimal('0.00'),
            'admin_commission': fin_stats['admin_commission'] or Decimal('0.00'),
            # Subscription
            'subscription': subscription,
        })
        return context


from django.contrib.auth import update_session_auth_hash

from apps.accounts.forms import (
    CustomerAddressForm,
    CustomerPasswordChangeForm,
    CustomerProfileForm,
)
from apps.accounts.models import CustomerAddress


class CustomerDashboardView(CustomerRoleRequiredMixin, VuxyVerticalLayoutMixin, TemplateView):
    template_name = 'dashboards/customer_dashboard.html'
    login_url = 'login'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        from django.db.models import Count, Q

        from apps.orders.models import Order, OrderReturn
        from apps.products.models import ProductReview, Wishlist

        user_orders = Order.objects.filter(user=user)
        order_stats = user_orders.aggregate(
            total=Count('id'),
            pending=Count('id', filter=Q(status__in=[Order.StatusChoice.PENDING, Order.StatusChoice.CONFIRMED])),
            processing=Count('id', filter=Q(status=Order.StatusChoice.PROCESSING)),
            shipped=Count('id', filter=Q(status=Order.StatusChoice.SHIPPED)),
            delivered=Count('id', filter=Q(status=Order.StatusChoice.DELIVERED)),
            cancelled=Count('id', filter=Q(status=Order.StatusChoice.CANCELLED)),
            returned=Count('id', filter=Q(status=Order.StatusChoice.RETURNED)),
        )

        wishlist_count = Wishlist.objects.filter(user=user).count()
        reviews_count = ProductReview.objects.filter(user=user).count()
        returns_count = OrderReturn.objects.filter(user=user).count()
        addresses_count = CustomerAddress.objects.filter(user=user).count()

        recent_orders = user_orders.prefetch_related('items__product').order_by('-created_at')[:5]
        wishlist_items = Wishlist.objects.filter(user=user).select_related('product')[:4]
        default_shipping_address = CustomerAddress.objects.filter(user=user, is_default_shipping=True).first() or CustomerAddress.objects.filter(user=user).first()
        default_billing_address = CustomerAddress.objects.filter(user=user, is_default_billing=True).first()

        context.update({
            'total_orders': order_stats['total'] or 0,
            'pending_orders': order_stats['pending'] or 0,
            'processing_orders': order_stats['processing'] or 0,
            'shipped_orders': order_stats['shipped'] or 0,
            'delivered_orders': order_stats['delivered'] or 0,
            'cancelled_orders': order_stats['cancelled'] or 0,
            'returned_orders': order_stats['returned'] or 0,
            'wishlist_count': wishlist_count,
            'reviews_count': reviews_count,
            'returns_count': returns_count,
            'addresses_count': addresses_count,
            'recent_orders': recent_orders,
            'wishlist_items': wishlist_items,
            'default_shipping_address': default_shipping_address,
            'default_billing_address': default_billing_address,
            'active_menu': 'customer_dashboard',
        })
        return context


# ==========================================
# CUSTOMER PROFILE & SECURITY
# ==========================================

class CustomerProfileView(CustomerRoleRequiredMixin, VuxyVerticalLayoutMixin, TemplateView):
    template_name = 'dashboards/customer_profile.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        context['profile_form'] = kwargs.get('profile_form') or CustomerProfileForm(instance=user)
        context['password_form'] = kwargs.get('password_form') or CustomerPasswordChangeForm(user=user)
        context['active_tab'] = kwargs.get('active_tab', 'profile')
        context['active_menu'] = 'customer-profile'
        return context

    def post(self, request, *args, **kwargs):
        action = request.POST.get('action', 'update_profile')
        user = request.user

        if action == 'update_profile':
            profile_form = CustomerProfileForm(request.POST, request.FILES, instance=user)
            if profile_form.is_valid():
                profile_form.save()
                messages.success(request, "Your profile information has been updated successfully!")
                return redirect('customer_profile')
            else:
                messages.error(request, "There were errors updating your profile. Please check the fields and try again.")
                return self.render_to_response(self.get_context_data(profile_form=profile_form, active_tab='profile'))

        elif action == 'change_password':
            password_form = CustomerPasswordChangeForm(user, request.POST)
            if password_form.is_valid():
                new_password = password_form.cleaned_data['new_password']
                user.set_password(new_password)
                user.save()
                update_session_auth_hash(request, user)
                messages.success(request, "Your password has been changed successfully!")
                return redirect('customer_profile')
            else:
                messages.error(request, "Password change failed. Please provide valid password details.")
                return self.render_to_response(self.get_context_data(password_form=password_form, active_tab='password'))

        return redirect('customer_profile')


# ==========================================
# CUSTOMER ADDRESS BOOK
# ==========================================

class CustomerAddressesView(CustomerRoleRequiredMixin, VuxyVerticalLayoutMixin, TemplateView):
    template_name = 'dashboards/customer_addresses.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        context['addresses'] = CustomerAddress.objects.filter(user=user).order_by('-is_default_shipping', '-created_at')
        context['form'] = CustomerAddressForm()
        context['active_menu'] = 'customer-addresses'
        return context

    def post(self, request, *args, **kwargs):
        action = request.POST.get('action', 'add')
        user = request.user

        if action == 'add':
            form = CustomerAddressForm(request.POST)
            if form.is_valid():
                addr = form.save(commit=False)
                addr.user = user
                # If first address, make default shipping automatically
                if not CustomerAddress.objects.filter(user=user).exists():
                    addr.is_default_shipping = True
                    addr.is_default_billing = True
                addr.save()
                messages.success(request, "New delivery address added successfully!")
            else:
                messages.error(request, "Failed to add address. Please fill in all required fields.")

        elif action == 'edit':
            address_id = request.POST.get('address_id')
            addr = get_object_or_404(CustomerAddress, pk=address_id, user=user)
            form = CustomerAddressForm(request.POST, instance=addr)
            if form.is_valid():
                form.save()
                messages.success(request, "Address updated successfully!")
            else:
                messages.error(request, "Failed to update address.")

        elif action == 'delete':
            address_id = request.POST.get('address_id')
            addr = get_object_or_404(CustomerAddress, pk=address_id, user=user)
            addr.delete()
            messages.success(request, "Address deleted successfully!")

        elif action == 'set_default':
            address_id = request.POST.get('address_id')
            default_type = request.POST.get('default_type', 'shipping')
            addr = get_object_or_404(CustomerAddress, pk=address_id, user=user)
            if default_type == 'shipping':
                CustomerAddress.objects.filter(user=user).update(is_default_shipping=False)
                addr.is_default_shipping = True
            elif default_type == 'billing':
                CustomerAddress.objects.filter(user=user).update(is_default_billing=False)
                addr.is_default_billing = True
            addr.save()
            messages.success(request, "Default address set successfully!")

        return redirect('customer_addresses')


# ==========================================
# CUSTOMER WISHLIST
# ==========================================

class CustomerWishlistView(CustomerRoleRequiredMixin, VuxyVerticalLayoutMixin, TemplateView):
    template_name = 'dashboards/customer_wishlist.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        from apps.products.models import Wishlist
        context['wishlist_items'] = Wishlist.objects.filter(
            user=self.request.user,
        ).select_related('product', 'product__brand').order_by('-created_at')
        context['active_menu'] = 'customer-wishlist'
        return context

    def post(self, request, *args, **kwargs):
        action = request.POST.get('action')
        from apps.products.models import Product, Wishlist

        if action == 'remove':
            item_id = request.POST.get('item_id')
            Wishlist.objects.filter(pk=item_id, user=request.user).delete()
            messages.success(request, "Product removed from your wishlist.")

        elif action == 'add_to_cart':
            product_id = request.POST.get('product_id')
            product = get_object_or_404(Product, pk=product_id, is_active=True)
            from apps.orders.models import CartItem
            from apps.orders.views import get_or_create_cart
            cart = get_or_create_cart(request)
            cart_item, created = CartItem.objects.get_or_create(cart=cart, product=product)
            if not created:
                cart_item.quantity += 1
                cart_item.save()
            messages.success(request, f"'{product.title}' has been added to your shopping cart!")

        return redirect('customer_wishlist')


# ==========================================
# CUSTOMER REVIEWS & RATINGS
# ==========================================

class CustomerReviewsView(CustomerRoleRequiredMixin, VuxyVerticalLayoutMixin, TemplateView):
    template_name = 'dashboards/customer_reviews.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        from apps.orders.models import Order, OrderItem
        from apps.products.models import ProductReview

        # User's submitted reviews
        submitted_reviews = ProductReview.objects.filter(user=user).select_related('product').order_by('-created_at')

        # Delivered order products that can be reviewed
        delivered_order_items = OrderItem.objects.filter(
            order__user=user,
            order__status=Order.StatusChoice.DELIVERED,
            product__isnull=False
        ).select_related('product', 'order').order_by('-order__created_at')

        # Collect products already reviewed
        reviewed_product_ids = set(submitted_reviews.values_list('product_id', flat=True))
        to_review_items = []
        for item in delivered_order_items:
            if item.product_id not in reviewed_product_ids:
                to_review_items.append(item)

        context.update({
            'submitted_reviews': submitted_reviews,
            'to_review_items': to_review_items,
            'active_menu': 'customer-reviews',
        })
        return context

    def post(self, request, *args, **kwargs):
        from apps.products.models import Product, ProductReview
        product_id = request.POST.get('product_id')
        rating = request.POST.get('rating', 5)
        comment = request.POST.get('comment', '').strip()

        product = get_object_or_404(Product, pk=product_id)
        if comment:
            ProductReview.objects.update_or_create(
                user=request.user,
                product=product,
                defaults={
                    'rating': int(rating),
                    'comment': comment,
                    'is_approved': True,
                }
            )
            messages.success(request, f"Your review for '{product.title}' has been submitted successfully!")
        else:
            messages.error(request, "Please enter your review comments.")

        return redirect('customer_reviews')


# ==========================================
# CUSTOMER RETURNS & CANCELLATIONS TRACKER
# ==========================================

class CustomerReturnsView(CustomerRoleRequiredMixin, VuxyVerticalLayoutMixin, TemplateView):
    template_name = 'dashboards/customer_returns.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        from apps.orders.models import Order, OrderReturn

        returns_list = OrderReturn.objects.filter(user=user).select_related('order', 'product').order_by('-created_at')
        cancelled_orders = Order.objects.filter(user=user, status=Order.StatusChoice.CANCELLED).order_by('-cancelled_at', '-updated_at')

        context.update({
            'returns_list': returns_list,
            'cancelled_orders': cancelled_orders,
            'active_menu': 'customer-returns',
        })
        return context


# ==========================================
# VENDOR PROFILE & ORDERS
# ==========================================

class VendorProfileView(VendorRoleRequiredMixin, VuxyVerticalLayoutMixin, TemplateView):
    template_name = 'dashboards/vendor_profile.html'

    def get_store(self):
        from django.utils.text import slugify

        from apps.vendor.models import VendorStore
        store = getattr(self.request.user, 'store', None)
        if not store:
            shop_name = f"{self.request.user.username}'s Store"
            store, _ = VendorStore.objects.get_or_create(
                owner=self.request.user,
                defaults={
                    'name': shop_name,
                    'slug': f"{slugify(shop_name) or 'store'}-{self.request.user.pk}",
                }
            )
        return store

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        store = self.get_store()
        if 'form' not in context:
            context['form'] = VendorStoreProfileForm(instance=store, user=self.request.user)
        context['store'] = store
        context['title'] = 'Seller Profile & Payout Settings'
        return context

    def post(self, request, *args, **kwargs):
        store = self.get_store()
        form = VendorStoreProfileForm(request.POST, request.FILES, instance=store, user=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, 'Profile, KYC documents, and payout details saved successfully.')
            return redirect('vendor_profile')
        return self.render_to_response(self.get_context_data(form=form))


class VendorCustomerListView(VendorRoleRequiredMixin, VuxyVerticalLayoutMixin, TemplateView):
    template_name = 'dashboards/vendor_customers.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['customers'] = Account.objects.filter(
            orders__items__product__vendor=self.request.user,
            role=Account.Role.CUSTOMER,
        ).distinct().order_by('username')
        return context


from django.views.generic import TemplateView


class VendorCustomerDetailView(VendorRoleRequiredMixin, VuxyVerticalLayoutMixin, TemplateView):
    template_name = 'dashboards/vendor_customer_detail.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        # .distinct() যুক্ত করে কোয়েরিসেট পাস করা হয়েছে যাতে ডুপ্লিকেট রো বাদ পড়ে
        from apps.orders.models import Order

        customer_qs = Account.objects.filter(
            pk=kwargs['customer_id'],
            role=Account.Role.CUSTOMER,
            orders__items__product__vendor=self.request.user,
        ).distinct()

        customer = get_object_or_404(customer_qs)

        context['customer'] = customer
        context['orders'] = Order.objects.filter(
            user=customer,
            items__product__vendor=self.request.user,
        ).prefetch_related('items__product').distinct().order_by('-created_at')

        return context

class VendorOrdersView(VendorRoleRequiredMixin, VuxyVerticalLayoutMixin, TemplateView):
    template_name = 'dashboards/vendor_orders.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        from apps.orders.models import Order

        context['orders'] = Order.objects.filter(
            items__product__vendor=self.request.user,
        ).prefetch_related('items__product').select_related('user').distinct().order_by('-created_at')
        return context










# ==========================================
# OTP & REGISTRATION VIEWS
# ==========================================

def _get_otp_phone(request):
    """Extract and validate a Bangladeshi mobile number from an AJAX request."""
    try:
        data = json.loads(request.body or '{}')
    except json.JSONDecodeError:
        return None

    phone = str(data.get('phone', '')).strip()
    clean_11, _ = clean_bangladeshi_phone(phone)
    return clean_11 if (clean_11.startswith('01') and len(clean_11) == 11) else None


@require_POST
def send_checkout_otp(request):
    """Send an OTP through the configured SMS gateway for checkout or registration."""
    phone = _get_otp_phone(request)
    if not phone:
        return JsonResponse({'status': 'error', 'message': 'Please enter a valid 11-digit phone number (e.g. 01XXXXXXXXX).'}, status=400)

    try:
        data = json.loads(request.body or '{}')
    except json.JSONDecodeError:
        data = {}

    clean_11, full_88 = clean_bangladeshi_phone(phone)

    if data.get('purpose') == 'registration':
        from django.db.models import Q
        if Account.objects.filter(Q(phone_number__in=[clean_11, full_88, f"+{full_88}"]) | Q(username=clean_11)).exists():
            return JsonResponse({'status': 'error', 'message': 'An account with this phone number already exists. Please sign in.'}, status=400)
        username = data.get('username')
        if username and Account.objects.filter(username__iexact=username).exists():
            return JsonResponse({'status': 'error', 'message': 'This username is already taken. Please choose another username.'}, status=400)

    otp_res = generate_and_send_otp(clean_11)
    success = otp_res[0] if isinstance(otp_res, (list, tuple)) and len(otp_res) > 0 else False
    result = otp_res[1] if isinstance(otp_res, (list, tuple)) and len(otp_res) > 1 else 'Failed'

    if not success:
        return JsonResponse({'status': 'error', 'message': f'Failed to send OTP: {result}'}, status=502)

    request.session['otp_phone'] = clean_11
    request.session['otp_verified'] = False
    return JsonResponse({'status': 'success', 'message': 'OTP has been sent.'})


@require_POST
def verify_checkout_otp(request):
    """Verify the latest unexpired OTP issued to the submitted phone number."""
    phone = _get_otp_phone(request)
    try:
        data = json.loads(request.body or '{}')
    except json.JSONDecodeError:
        data = {}
    otp = str(data.get('otp', '')).strip()

    if not phone or not re.fullmatch(r'\d{6}', otp):
        return JsonResponse({'status': 'error', 'message': 'Please enter a valid phone number and 6-digit OTP.'}, status=400)

    clean_11, full_88 = clean_bangladeshi_phone(phone)

    session_otp_phone = request.session.get('otp_phone')
    if session_otp_phone:
        clean_session_phone, _ = clean_bangladeshi_phone(session_otp_phone)
        if clean_session_phone != clean_11:
            return JsonResponse({'status': 'error', 'message': 'Please request a new OTP for this number.'}, status=400)

    record = PhoneOTP.objects.filter(phone__in=[clean_11, full_88], otp=otp, is_verified=False).order_by('-created_at').first()
    if not record or not record.is_valid():
        return JsonResponse({'status': 'error', 'message': 'Invalid or expired OTP. Please request a new OTP.'}, status=400)

    record.is_verified = True
    record.save(update_fields=['is_verified'])
    request.session['otp_verified'] = True
    request.session['otp_verified_phone'] = clean_11
    request.session['checkout_otp_verified'] = True
    request.session['checkout_verified_phone'] = clean_11
    return JsonResponse({'status': 'success', 'message': 'Phone number verified.'})


class RequestRegistrationOTPView(View):
    template_name = 'auth/send_otp.html'

    def get_context(self, role):
        context = {
            "layout": "front",
            "layout_path": TemplateHelper.set_layout("layout_front.html", {}) if TemplateHelper else "layout_front.html",
            "title": "Phone Verification",
            "role": role,
        }
        return context

    def get(self, request, role='customer'):
        return render(request, self.template_name, self.get_context(role))

    def post(self, request, role='customer'):
        phone = request.POST.get('phone', '').strip()
        context = self.get_context(role)

        clean_11, full_88 = clean_bangladeshi_phone(phone)

        # ১. ফোন নম্বর ভ্যালিডেশন
        if not clean_11 or len(clean_11) != 11 or not clean_11.startswith('01'):
            messages.error(request, "Please enter a valid 11-digit phone number (e.g. 01XXXXXXXXX).")
            return render(request, self.template_name, context)

        # ২. ফোন নম্বরটি দিয়ে পূর্বেই অ্যাকাউন্ট খোলা আছে কিনা যাচাই
        if Account.objects.filter(Q(phone_number__in=[clean_11, full_88, f"+{full_88}"]) | Q(username=clean_11)).exists():
            messages.error(request, "An account with this phone number already exists. Please sign in.")
            return redirect('login')

        # ৩. OTP জেনারেট এবং সেন্ড
        otp_res = generate_and_send_otp(clean_11)
        success = otp_res[0] if isinstance(otp_res, (list, tuple)) and len(otp_res) > 0 else False
        otp_or_msg = otp_res[1] if isinstance(otp_res, (list, tuple)) and len(otp_res) > 1 else 'Failed'

        if success:
            request.session['reg_phone'] = clean_11
            request.session['reg_role'] = role
            request.session['reg_otp'] = PhoneOTP.objects.filter(phone=clean_11).order_by('-created_at').values_list('otp', flat=True).first()

            messages.success(request, f"An OTP code has been sent to {clean_11}.")
            return redirect('verify_otp')

        messages.error(request, f"Failed to send SMS: {otp_or_msg}")
        return render(request, self.template_name, context)


class VerifyRegistrationOTPView(View):
    template_name = 'auth/verify_otp.html'

    def get_context(self):
        return {
            "layout": "front",
            "layout_path": TemplateHelper.set_layout("layout_front.html", {}) if TemplateHelper else "layout_front.html",
            "title": "Verify OTP",
            "phone": self.request.session.get('reg_phone', ''),
        }

    def get(self, request):
        if not request.session.get('reg_phone'):
            messages.warning(request, "Please submit your phone number first.")
            return redirect('request_otp', role='customer')
        return render(request, self.template_name, self.get_context())

    def post(self, request):
        entered_otp = request.POST.get('otp', '').strip()
        saved_otp = request.session.get('reg_otp')
        phone = request.session.get('reg_phone')

        if not entered_otp or entered_otp != str(saved_otp):
            messages.error(request, "Invalid OTP code! Please try again.")
            return render(request, self.template_name, self.get_context())

        # ওটিপি ভেরিফাইড হলে মূল রেজিস্ট্রেশন ফর্মে পাঠানো
        request.session['phone_verified'] = True
        request.session['otp_verified'] = True
        request.session['otp_verified_phone'] = phone
        request.session['checkout_otp_verified'] = True
        request.session['checkout_verified_phone'] = phone
        messages.success(request, "Phone number verified successfully. Please complete your registration.")
        return redirect('register_vendor' if request.session.get('reg_role') == 'vendor' else 'register_customer')


class CustomerRegisterView(CreateView):
    model = Account
    form_class = CustomerRegistrationForm
    template_name = 'auth/register_customer.html'
    success_url = reverse_lazy('login')

    def get_initial(self):
        initial = super().get_initial()
        country = self.request.GET.get('country', '').strip().upper()
        if country in ('BD', 'US'):
            initial['country'] = country
        return initial

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        if EmailOTPSettings.get_solo().email_otp_enabled:
            form.fields['email'].required = True
        return form

    def get_context_data(self, **kwargs):
        context = TemplateLayout.init(self, super().get_context_data(**kwargs))
        context.update({
            'layout': 'front',
            'layout_path': TemplateHelper.set_layout('layout_front.html', context),
            'title': 'Customer Registration',
            'email_verification_required': EmailOTPSettings.get_solo().email_otp_enabled,
        })
        TemplateHelper.map_context(context)
        return context

    def form_valid(self, form):
        form_phone = form.cleaned_data.get('phone_number') or None

        user = form.save(commit=False)
        user.phone_number = form_phone
        user.username = (form.cleaned_data.get('username') or '').strip()
        user.role = Account.Role.CUSTOMER
        user.is_active = False
        user.save()

        # সেশন ক্লিনআপ
        self.request.session.pop('checkout_otp_verified', None)
        self.request.session.pop('checkout_verified_phone', None)
        self.request.session.pop('otp_verified', None)
        self.request.session.pop('otp_verified_phone', None)
        self.request.session.pop('reg_phone', None)
        self.request.session.pop('reg_otp', None)

        return registration_success_response(
            self.request,
            user,
            "Registration successful. Please verify your email and sign in.",
            force_email_otp=True,
        )

    def form_invalid(self, form):
        messages.error(self.request, "There are errors in the form. Please correct the highlighted fields.")
        return super().form_invalid(form)


class VendorRegisterView(CreateView):
    model = Account
    form_class = VendorRegistrationForm
    template_name = 'auth/register_vendor.html'
    success_url = reverse_lazy('login')

    def get_initial(self):
        initial = super().get_initial()
        country = self.request.GET.get('country', '').strip().upper()
        if country in ('BD', 'US'):
            initial['country'] = country
        return initial

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        if EmailOTPSettings.get_solo().email_otp_enabled:
            form.fields['email'].required = True
        return form

    def get_context_data(self, **kwargs):
        from apps.front_pages.views import ensure_seller_pages_exist
        ensure_seller_pages_exist()
        context = TemplateLayout.init(self, super().get_context_data(**kwargs))
        locked_country = (
            self.request.GET.get('country')
            or self.request.POST.get('country')
            or ''
        ).strip().upper()
        if locked_country not in ('BD', 'US'):
            locked_country = ''
        title = (
            'BD Seller Registration' if locked_country == 'BD'
            else ('USA Seller Registration' if locked_country == 'US' else 'Seller Registration')
        )
        context.update({
            'layout': 'front',
            'layout_path': TemplateHelper.set_layout('layout_front.html', context),
            'title': title,
            'locked_country': locked_country,
            'email_verification_required': EmailOTPSettings.get_solo().email_otp_enabled,
        })
        TemplateHelper.map_context(context)
        return context

    def form_valid(self, form):
        country = form.cleaned_data.get('country', 'BD')
        raw_phone = form.cleaned_data.get('phone_number', '').strip()
        email_otp_on = EmailOTPSettings.get_solo().email_otp_enabled

        if country == 'BD':
            form_phone, _ = clean_bangladeshi_phone(raw_phone)
            if not email_otp_on:
                verified_phone = self.request.session.get('otp_verified_phone') or self.request.session.get('checkout_verified_phone')
                is_verified = self.request.session.get('otp_verified') or self.request.session.get('checkout_otp_verified')
                verified_phone_clean = ''
                if verified_phone:
                    verified_phone_clean, _ = clean_bangladeshi_phone(verified_phone)

                if not is_verified or form_phone != verified_phone_clean:
                    form.add_error('phone_number', 'Please verify this number with OTP.')
                    return self.form_invalid(form)
            final_phone = form_phone
        else:
            final_phone = raw_phone

        user = form.save(commit=False)
        user.phone_number = final_phone
        user.role = Account.Role.USA_VENDOR if country == 'US' else Account.Role.BD_VENDOR
        user.vendor_status = Account.VendorStatus.PENDING
        if email_otp_on:
            user.is_active = False
        user.save()

        shop_name = form.cleaned_data['shop_name'].strip()
        VendorStore.objects.get_or_create(
            owner=user,
            defaults={
                'name': shop_name,
                'slug': f'{slugify(shop_name)}-{user.pk}',
                'country': VendorStore.Country.US if country == 'US' else VendorStore.Country.BD,
                'payout_currency': VendorStore.PayoutCurrency.USD if country == 'US' else VendorStore.PayoutCurrency.BDT,
            }
        )

        # Registration SMS পাঠানো
        name = user.get_full_name() or user.username
        try:
            send_custom_sms(user.phone_number, sms_type='reg', context_data={'name': name, 'phone': user.phone_number})
        except Exception:
            pass

        # সেশন ক্লিনআপ
        self.request.session.pop('reg_phone', None)
        self.request.session.pop('otp_verified', None)
        self.request.session.pop('otp_verified_phone', None)
        self.request.session.pop('checkout_otp_verified', None)
        self.request.session.pop('checkout_verified_phone', None)
        self.request.session.pop('reg_otp', None)

        return registration_success_response(
            self.request,
            user,
            "Seller registration submitted! Please verify your email and wait for admin approval.",
        )


class VerifyEmailView(View):
    template_name = 'auth/verify_email.html'

    def get_context(self, email=''):
        context = TemplateLayout.init(self, {
            'layout': 'front',
            'title': 'Verify email address',
            'email': email,
        })
        context['layout_path'] = TemplateHelper.set_layout('layout_front.html', context)
        TemplateHelper.map_context(context)
        return context

    def get(self, request):
        pending_user_id = request.session.get('pending_email_verification_user_id')
        email = ''
        if pending_user_id:
            email = Account.objects.filter(
                pk=pending_user_id,
                is_active=False,
            ).values_list('email', flat=True).first() or ''
        return render(request, self.template_name, self.get_context(email))

    def post(self, request):
        email = request.POST.get('email', '').strip()
        otp = request.POST.get('otp', '').strip()
        action = request.POST.get('action', 'verify')
        context = self.get_context(email)

        if not email:
            messages.error(request, "Please enter your account email address.")
            return render(request, self.template_name, context)

        user = Account.objects.filter(
            email__iexact=email,
            is_active=False,
            email_verification_otp__isnull=False,
        ).first()
        if not user:
            messages.error(request, "No pending verification found for this email.")
            return render(request, self.template_name, context)

        if action == 'resend':
            try:
                send_registration_email_otp(
                    user,
                    enforce_cooldown=True,
                    force=request.session.get('checkout_email_verification_user_id') == user.pk,
                )
            except ValidationError as exc:
                messages.error(request, str(exc))
            except (OSError, smtplib.SMTPException, ImproperlyConfigured, ValueError):
                logger.exception("Could not resend registration email OTP for account %s", user.pk)
                messages.error(request, "Could not send email. Please check SMTP settings and try again.")
            else:
                request.session['pending_email_verification_user_id'] = user.pk
                messages.success(request, "A new OTP has been sent to your email.")
            return render(request, self.template_name, context)

        if not re.fullmatch(r'\d{6}', otp):
            messages.error(request, "Please enter the 6-digit OTP.")
            return render(request, self.template_name, context)

        try:
            verify_registration_email_otp(user, otp)
        except ValidationError as exc:
            messages.error(request, str(exc))
            return render(request, self.template_name, context)

        request.session.pop('pending_email_verification_user_id', None)
        request.session.pop('checkout_email_verification_user_id', None)
        messages.success(request, "Email verified. You can now sign in to your account.")
        return redirect('login')


class AdminVendorKYCListView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, TemplateView):
    """Admin review queue for BD & USA vendor KYC verification."""
    template_name = 'dashboards/admin_vendor_kyc.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        country_filter = self.request.GET.get('country', '').strip().upper()
        kyc_filter = self.request.GET.get('kyc_status', '').strip().upper()

        stores = VendorStore.objects.select_related('owner', 'kyc_verified_by').order_by('-updated_at')
        if country_filter in ('BD', 'US'):
            stores = stores.filter(country=country_filter)
        if kyc_filter in ('NOT_SUBMITTED', 'PENDING', 'VERIFIED', 'REJECTED'):
            stores = stores.filter(kyc_status=kyc_filter)

        context['stores'] = stores
        context['country_filter'] = country_filter
        context['kyc_filter'] = kyc_filter
        context['title'] = 'BD & USA Vendor KYC Verification'
        return context

    def post(self, request, *args, **kwargs):
        from django.utils import timezone
        store_id = request.POST.get('store_id')
        action = request.POST.get('action')
        reason = request.POST.get('rejection_reason', '').strip()
        store = get_object_or_404(VendorStore, pk=store_id)

        if action == 'approve':
            store.kyc_status = VendorStore.KYCStatus.VERIFIED
            store.kyc_verified_at = timezone.now()
            store.kyc_verified_by = request.user
            store.kyc_rejection_reason = ''
            store.save(update_fields=['kyc_status', 'kyc_verified_at', 'kyc_verified_by', 'kyc_rejection_reason'])
            if store.owner.vendor_status != Account.VendorStatus.APPROVED:
                store.owner.vendor_status = Account.VendorStatus.APPROVED
                store.owner.save(update_fields=['vendor_status'])
            from apps.setting.notifications import notify_user_email_and_sms
            notify_user_email_and_sms(
                store.owner,
                f"DeshDoor KYC Verified: {store.name}",
                f"Congratulations! Your store '{store.name}' ({store.country}) KYC verification has been approved.",
                f"DeshDoor: Your store '{store.name}' KYC verification is complete.",
                template_key='vendor_approved',
                context_dict={'name': store.owner.username, 'store_name': store.name, 'reason': 'KYC verified'},
            )
            messages.success(request, f"'{store.name}' ({store.country}) KYC verification approved.")
        elif action == 'reject':
            store.kyc_status = VendorStore.KYCStatus.REJECTED
            store.kyc_rejection_reason = reason or 'KYC documents did not meet verification requirements.'
            store.save(update_fields=['kyc_status', 'kyc_rejection_reason'])
            from apps.setting.notifications import notify_user_email_and_sms
            notify_user_email_and_sms(
                store.owner,
                f"DeshDoor KYC Rejected: {store.name}",
                f"Sorry, your store '{store.name}' KYC verification was rejected. Reason: {store.kyc_rejection_reason}",
                f"DeshDoor: Your store '{store.name}' KYC was rejected. Reason: {store.kyc_rejection_reason}",
                template_key='vendor_rejected',
                context_dict={'name': store.owner.username, 'reason': store.kyc_rejection_reason},
            )
            messages.warning(request, f"'{store.name}' ({store.country}) KYC rejected.")

        return redirect('admin_vendor_kyc')
