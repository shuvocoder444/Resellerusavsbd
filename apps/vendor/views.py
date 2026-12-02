from decimal import Decimal
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Count, Sum, Q
from django.http import HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.views import View
from django.views.generic import ListView, CreateView, UpdateView, DeleteView, TemplateView

from apps.accounts.models import Account
from apps.accounts.views import AdminRoleRequiredMixin, VendorRoleRequiredMixin, VuxyVerticalLayoutMixin
from apps.orders.models import Order
from apps.products.models import Category
from .forms import (
    SubscriptionPlanForm,
    SellerSubscriptionAssignForm,
    GlobalCommissionSettingForm,
    CategoryCommissionForm,
    SellerCommissionOverrideForm,
)
from .models import (
    SubscriptionPlan,
    SellerSubscription,
    CommissionSetting,
    CategoryCommission,
    SellerCommissionOverride,
    SellerOrderCommission,
    VendorStore,
)
from .utils import check_seller_product_upload_limit


# ==============================================================================
# A. ADMIN DASHBOARD: SUBSCRIPTION PLANS MANAGEMENT
# ==============================================================================

class AdminSubscriptionPlanListView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, ListView):
    model = SubscriptionPlan
    template_name = 'vendor/admin/plan_list.html'
    context_object_name = 'plans'

    def get_queryset(self):
        return SubscriptionPlan.objects.annotate(
            subscribers_count=Count('seller_subscriptions', filter=Q(seller_subscriptions__status='active'))
        ).order_by('order', 'price')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Subscription Plans Management'
        context['active_menu'] = 'admin_subscription_plans'
        context['total_plans'] = SubscriptionPlan.objects.count()
        context['active_plans_count'] = SubscriptionPlan.objects.filter(is_active=True).count()
        context['total_active_subscribers'] = SellerSubscription.objects.filter(status='active').count()
        return context


class AdminSubscriptionPlanCreateView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, CreateView):
    model = SubscriptionPlan
    form_class = SubscriptionPlanForm
    template_name = 'vendor/admin/plan_form.html'
    success_url = reverse_lazy('admin_subscription_plans')

    def form_valid(self, form):
        messages.success(self.request, f"সাবস্ক্রিপশন প্ল্যান '{form.instance.name}' সফলভাবে তৈরি হয়েছে!")
        return super().form_valid(form)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Create Subscription Plan'
        context['active_menu'] = 'admin_subscription_plans'
        context['is_edit'] = False
        return context


class AdminSubscriptionPlanUpdateView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, UpdateView):
    model = SubscriptionPlan
    form_class = SubscriptionPlanForm
    template_name = 'vendor/admin/plan_form.html'
    success_url = reverse_lazy('admin_subscription_plans')

    def form_valid(self, form):
        messages.success(self.request, f"সাবস্ক্রিপশন প্ল্যান '{form.instance.name}' আপডেট করা হয়েছে!")
        return super().form_valid(form)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = f'Edit Plan: {self.object.name}'
        context['active_menu'] = 'admin_subscription_plans'
        context['is_edit'] = True
        return context


class AdminSubscriptionPlanDeleteView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, DeleteView):
    model = SubscriptionPlan
    success_url = reverse_lazy('admin_subscription_plans')

    def post(self, request, *args, **kwargs):
        plan = self.get_object()
        plan_name = plan.name
        plan.delete()
        messages.success(request, f"প্ল্যান '{plan_name}' মুছে ফেলা হয়েছে।")
        return redirect(self.success_url)


# ==============================================================================
# B. ADMIN DASHBOARD: SELLER SUBSCRIPTIONS ASSIGNMENT & MANAGEMENT
# ==============================================================================

class AdminSellerSubscriptionListView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, ListView):
    template_name = 'vendor/admin/seller_subscriptions_list.html'
    context_object_name = 'sellers'
    paginate_by = 20

    def get_queryset(self):
        qs = Account.objects.filter(
            role__in=[Account.Role.SELLER, Account.Role.BD_VENDOR, Account.Role.USA_VENDOR, 'VENDOR', 'seller', 'vendor']
        ).select_related('store', 'subscription', 'subscription__plan').annotate(
            total_products=Count('products', distinct=True)
        ).order_by('-date_joined')

        # Filter by plan
        plan_id = self.request.GET.get('plan')
        if plan_id:
            qs = qs.filter(subscription__plan_id=plan_id)

        # Filter by status
        status = self.request.GET.get('status')
        if status:
            qs = qs.filter(subscription__status=status)

        # Search query
        q = self.request.GET.get('q', '').strip()
        if q:
            qs = qs.filter(
                Q(username__icontains=q) |
                Q(email__icontains=q) |
                Q(phone_number__icontains=q) |
                Q(store__name__icontains=q)
            )

        return qs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Seller Subscriptions Control'
        context['active_menu'] = 'admin_seller_subscriptions'
        context['plans'] = SubscriptionPlan.objects.all().order_by('order', 'price')
        context['total_sellers'] = Account.objects.filter(role__in=[Account.Role.SELLER, Account.Role.BD_VENDOR, Account.Role.USA_VENDOR, 'VENDOR', 'seller', 'vendor']).count()
        context['active_subscriptions_count'] = SellerSubscription.objects.filter(status='active').count()
        context['expired_count'] = SellerSubscription.objects.filter(status='expired').count()
        return context


class AdminSellerSubscriptionAssignView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, TemplateView):
    template_name = 'vendor/admin/seller_subscription_assign.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        seller_id = self.kwargs.get('seller_id')
        seller = get_object_or_404(Account, id=seller_id) if seller_id else None
        existing_sub = SellerSubscription.objects.filter(seller=seller).first() if seller else None

        initial = {}
        if seller:
            initial['seller'] = seller
        if existing_sub:
            initial.update({
                'plan': existing_sub.plan,
                'status': existing_sub.status,
                'start_date': existing_sub.start_date.strftime('%Y-%m-%dT%H:%M') if existing_sub.start_date else '',
                'end_date': existing_sub.end_date.strftime('%Y-%m-%dT%H:%M') if existing_sub.end_date else '',
                'custom_product_limit': existing_sub.custom_product_limit,
                'admin_notes': existing_sub.admin_notes,
            })

        form = kwargs.get('form') or SellerSubscriptionAssignForm(instance=existing_sub, initial=initial)
        context.update({
            'form': form,
            'seller': seller,
            'existing_sub': existing_sub,
            'title': f"Assign/Update Subscription: {seller.username}" if seller else "Assign Subscription",
            'active_menu': 'admin_seller_subscriptions',
        })
        return context

    def post(self, request, seller_id=None, **kwargs):
        seller = get_object_or_404(Account, id=seller_id) if seller_id else None
        existing_sub = SellerSubscription.objects.filter(seller=seller).first() if seller else None
        form = SellerSubscriptionAssignForm(request.POST, instance=existing_sub)

        if form.is_valid():
            sub = form.save(commit=False)
            if not sub.seller_id and seller:
                sub.seller = seller
            sub.assigned_by = request.user

            # If end date is empty and plan has duration_days > 0, auto calculate
            if not sub.end_date and sub.plan and sub.plan.duration_days > 0:
                sub.end_date = timezone.now() + timezone.timedelta(days=sub.plan.duration_days)

            sub.save()
            messages.success(request, f"সেলার '{sub.seller.username}'-এর সাবস্ক্রিপশন প্ল্যান সফলভাবে সেট করা হয়েছে!")
            return redirect('admin_seller_subscriptions')

        return self.render_to_response(self.get_context_data(form=form, seller_id=seller_id))


# ==============================================================================
# C. ADMIN DASHBOARD: COMMISSION CONTROL CENTER
# ==============================================================================

class AdminCommissionSettingsView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, TemplateView):
    template_name = 'vendor/admin/commission_settings.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        global_setting = CommissionSetting.get_solo()
        global_form = kwargs.get('global_form') or GlobalCommissionSettingForm(instance=global_setting)
        cat_comm_form = kwargs.get('cat_comm_form') or CategoryCommissionForm()
        seller_override_form = kwargs.get('seller_override_form') or SellerCommissionOverrideForm()

        category_commissions = CategoryCommission.objects.select_related('category').order_by('category__name')
        seller_overrides = SellerCommissionOverride.objects.select_related('seller', 'seller__store').order_by('seller__username')

        context.update({
            'title': 'Commission Control Center',
            'active_menu': 'admin_commission_settings',
            'global_setting': global_setting,
            'global_form': global_form,
            'cat_comm_form': cat_comm_form,
            'seller_override_form': seller_override_form,
            'category_commissions': category_commissions,
            'seller_overrides': seller_overrides,
        })
        return context

    def post(self, request, *args, **kwargs):
        action = request.POST.get('action')
        global_setting = CommissionSetting.get_solo()

        if action == 'update_global':
            global_form = GlobalCommissionSettingForm(request.POST, instance=global_setting)
            if global_form.is_valid():
                global_form.save()
                messages.success(request, "গ্লোবাল ডিফল্ট কমিশন রেট সফলভাবে আপডেট করা হয়েছে!")
            else:
                messages.error(request, "গ্লোবাল কমিশন আপডেট করতে সমস্যা হয়েছে।")
                return self.render_to_response(self.get_context_data(global_form=global_form))

        elif action == 'add_category_commission':
            cat_form = CategoryCommissionForm(request.POST)
            if cat_form.is_valid():
                category = cat_form.cleaned_data['category']
                CategoryCommission.objects.update_or_create(
                    category=category,
                    defaults={
                        'commission_type': cat_form.cleaned_data['commission_type'],
                        'rate': cat_form.cleaned_data['rate'],
                        'is_active': cat_form.cleaned_data['is_active'],
                    }
                )
                messages.success(request, f"ক্যাটাগরি '{category.name}'-এর কমিশন রেট সেট করা হয়েছে!")
            else:
                messages.error(request, "ক্যাটাগরি কমিশন যোগ করতে সমস্যা হয়েছে। ফিল্ডগুলো সঠিকভাবে পূরণ করুন।")
                return self.render_to_response(self.get_context_data(cat_comm_form=cat_form))

        elif action == 'add_seller_override':
            seller_form = SellerCommissionOverrideForm(request.POST)
            if seller_form.is_valid():
                seller = seller_form.cleaned_data['seller']
                SellerCommissionOverride.objects.update_or_create(
                    seller=seller,
                    defaults={
                        'commission_type': seller_form.cleaned_data['commission_type'],
                        'rate': seller_form.cleaned_data['rate'],
                        'note': seller_form.cleaned_data.get('note', ''),
                        'is_active': seller_form.cleaned_data['is_active'],
                    }
                )
                messages.success(request, f"সেলার '{seller.username}'-এর কাস্টম কমিশন ওভাররাইড সেট করা হয়েছে!")
            else:
                messages.error(request, "সেলার কাস্টম কমিশন রেট সংরক্ষণে সমস্যা হয়েছে।")
                return self.render_to_response(self.get_context_data(seller_override_form=seller_form))

        return redirect('admin_commission_settings')


class AdminCategoryCommissionDeleteView(AdminRoleRequiredMixin, View):
    def post(self, request, pk):
        item = get_object_or_404(CategoryCommission, pk=pk)
        item.delete()
        messages.success(request, "ক্যাটাগরি কমিশন রেট রিমুভ করা হয়েছে। এখন থেকে গ্লোবাল রেট কার্যকর হবে।")
        return redirect('admin_commission_settings')


class AdminSellerCommissionOverrideDeleteView(AdminRoleRequiredMixin, View):
    def post(self, request, pk):
        item = get_object_or_404(SellerCommissionOverride, pk=pk)
        item.delete()
        messages.success(request, "সেলার কাস্টম কমিশন ওভাররাইড রিমুভ করা হয়েছে।")
        return redirect('admin_commission_settings')


# ==============================================================================
# D. ADMIN DASHBOARD: COMMISSION & EARNINGS FINANCIAL REPORT
# ==============================================================================

class AdminCommissionReportView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, ListView):
    model = SellerOrderCommission
    template_name = 'vendor/admin/commission_report.html'
    context_object_name = 'commissions'
    paginate_by = 25

    def get_queryset(self):
        qs = SellerOrderCommission.objects.select_related(
            'order', 'order_item', 'order_item__product', 'seller', 'seller__store'
        ).order_by('-created_at')

        seller_id = self.request.GET.get('seller')
        if seller_id:
            qs = qs.filter(seller_id=seller_id)

        source = self.request.GET.get('source')
        if source:
            qs = qs.filter(commission_source=source)

        return qs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        all_commissions = SellerOrderCommission.objects.all()

        total_sales = all_commissions.aggregate(Sum('total_item_amount'))['total_item_amount__sum'] or Decimal('0.00')
        total_admin_commission = all_commissions.aggregate(Sum('admin_commission_amount'))['admin_commission_amount__sum'] or Decimal('0.00')
        total_seller_earnings = all_commissions.aggregate(Sum('seller_earning_amount'))['seller_earning_amount__sum'] or Decimal('0.00')

        # Seller-wise breakdown
        seller_summary = Account.objects.filter(
            order_commissions__isnull=False
        ).annotate(
            total_sold=Sum('order_commissions__total_item_amount'),
            total_commission_paid=Sum('order_commissions__admin_commission_amount'),
            net_earnings=Sum('order_commissions__seller_earning_amount'),
            order_items_count=Count('order_commissions')
        ).select_related('store').order_by('-total_sold')[:15]

        context.update({
            'title': 'Platform Commission & Seller Earnings',
            'active_menu': 'admin_commission_report',
            'total_sales': total_sales,
            'total_admin_commission': total_admin_commission,
            'total_seller_earnings': total_seller_earnings,
            'seller_summary': seller_summary,
            'sellers_filter': Account.objects.filter(role__in=[Account.Role.SELLER, Account.Role.BD_VENDOR, Account.Role.USA_VENDOR, 'VENDOR', 'seller', 'vendor']).order_by('username'),
        })
        return context


# ==============================================================================
# E. SELLER / VENDOR DASHBOARD: MY SUBSCRIPTION & EARNINGS
# ==============================================================================

class VendorSubscriptionView(VendorRoleRequiredMixin, VuxyVerticalLayoutMixin, TemplateView):
    template_name = 'dashboards/vendor_subscription.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user

        # Get seller subscription
        subscription = SellerSubscription.objects.filter(seller=user).select_related('plan').first()
        available_plans = SubscriptionPlan.objects.filter(is_active=True).order_by('order', 'price')

        allowed, current_count, limit, limit_msg = check_seller_product_upload_limit(user)

        # Percentage used
        if limit > 0:
            usage_percentage = min(int((current_count / limit) * 100), 100)
        else:
            usage_percentage = 0

        context.update({
            'title': 'My Subscription Plan',
            'active_menu': 'vendor_subscription',
            'subscription': subscription,
            'available_plans': available_plans,
            'current_product_count': current_count,
            'product_limit': limit,
            'limit_msg': limit_msg,
            'is_allowed_to_upload': allowed,
            'usage_percentage': usage_percentage,
        })
        return context


class VendorEarningsView(VendorRoleRequiredMixin, VuxyVerticalLayoutMixin, ListView):
    model = SellerOrderCommission
    template_name = 'dashboards/vendor_earnings.html'
    context_object_name = 'commissions'
    paginate_by = 20

    def get_queryset(self):
        return SellerOrderCommission.objects.filter(
            seller=self.request.user
        ).select_related('order', 'order_item', 'order_item__product').order_by('-created_at')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        qs = SellerOrderCommission.objects.filter(seller=user)

        total_sales = qs.aggregate(Sum('total_item_amount'))['total_item_amount__sum'] or Decimal('0.00')
        total_commission_deducted = qs.aggregate(Sum('admin_commission_amount'))['admin_commission_amount__sum'] or Decimal('0.00')
        net_earnings = qs.aggregate(Sum('seller_earning_amount'))['seller_earning_amount__sum'] or Decimal('0.00')

        # Override or subscription discount status
        override = SellerCommissionOverride.objects.filter(seller=user, is_active=True).first()
        subscription = SellerSubscription.objects.filter(seller=user).select_related('plan').first()

        context.update({
            'title': 'My Earnings & Commission',
            'active_menu': 'vendor_earnings',
            'total_sales': total_sales,
            'total_commission_deducted': total_commission_deducted,
            'net_earnings': net_earnings,
            'active_override': override,
            'subscription': subscription,
        })
        return context
