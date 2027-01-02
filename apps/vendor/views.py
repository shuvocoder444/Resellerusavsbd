from decimal import Decimal, InvalidOperation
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
    SellerWithdrawalRequest,
    VendorStore,
)
from .utils import (
    check_seller_product_upload_limit,
    build_payout_details_snapshot,
    get_seller_balance_summary,
    has_configured_payout_gateway,
)


def _admin_recipient_emails():
    qs = Account.objects.filter(
        Q(is_superuser=True) | Q(role__in=[Account.Role.ADMIN, Account.Role.SUPER_ADMIN])
    ).exclude(email__isnull=True).exclude(email='')
    return list(qs.values_list('email', flat=True).distinct())


def _send_template_email(template_key, recipients, context):
    """Send a dynamic email to each recipient. Never raises."""
    import logging
    from apps.setting.emailing import send_dynamic_email
    from apps.setting.models import DynamicEmailTemplate

    logger = logging.getLogger(__name__)
    try:
        DynamicEmailTemplate.get_or_create_default()
    except Exception:
        logger.warning('Could not seed dynamic email templates', exc_info=True)

    for recipient in recipients:
        if not recipient:
            continue
        try:
            send_dynamic_email(template_key, recipient, context)
        except Exception:
            logger.exception('Failed to send %s email to %s', template_key, recipient)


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
        messages.success(self.request, f"Subscription plan '{form.instance.name}' created successfully!")
        return super().form_valid(form)

    def get_context_data(self, **kwargs):
        from apps.products.models import DeliverySettings
        context = super().get_context_data(**kwargs)
        context['title'] = 'Create Subscription Plan'
        context['active_menu'] = 'admin_subscription_plans'
        context['is_edit'] = False
        context['bdt_per_usd_rate'] = DeliverySettings.get_bdt_per_usd_rate()
        return context


class AdminSubscriptionPlanUpdateView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, UpdateView):
    model = SubscriptionPlan
    form_class = SubscriptionPlanForm
    template_name = 'vendor/admin/plan_form.html'
    success_url = reverse_lazy('admin_subscription_plans')

    def form_valid(self, form):
        messages.success(self.request, f"Subscription plan '{form.instance.name}' updated!")
        return super().form_valid(form)

    def get_context_data(self, **kwargs):
        from apps.products.models import DeliverySettings
        context = super().get_context_data(**kwargs)
        context['title'] = f'Edit Plan: {self.object.name}'
        context['active_menu'] = 'admin_subscription_plans'
        context['is_edit'] = True
        context['bdt_per_usd_rate'] = DeliverySettings.get_bdt_per_usd_rate()
        return context


class AdminSubscriptionPlanDeleteView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, DeleteView):
    model = SubscriptionPlan
    success_url = reverse_lazy('admin_subscription_plans')

    def post(self, request, *args, **kwargs):
        plan = self.get_object()
        plan_name = plan.name
        plan.delete()
        messages.success(request, f"Plan '{plan_name}' deleted.")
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
            messages.success(request, f"Subscription plan assigned to seller '{sub.seller.username}'!")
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
                messages.success(request, "Global default commission rate updated!")
            else:
                messages.error(request, "Failed to update global commission rate.")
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
                messages.success(request, f"Commission rate set for category '{category.name}'!")
            else:
                messages.error(request, "Failed to add category commission. Please fill in all fields properly.")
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
                messages.success(request, f"Custom commission override set for seller '{seller.username}'!")
            else:
                messages.error(request, "Failed to save seller custom commission rate.")
                return self.render_to_response(self.get_context_data(seller_override_form=seller_form))

        return redirect('admin_commission_settings')


class AdminCategoryCommissionDeleteView(AdminRoleRequiredMixin, View):
    def post(self, request, pk):
        item = get_object_or_404(CategoryCommission, pk=pk)
        item.delete()
        messages.success(request, "Category commission rate removed. Global default rate now applies.")
        return redirect('admin_commission_settings')


class AdminSellerCommissionOverrideDeleteView(AdminRoleRequiredMixin, View):
    def post(self, request, pk):
        item = get_object_or_404(SellerCommissionOverride, pk=pk)
        item.delete()
        messages.success(request, "Seller custom commission override removed.")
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

        # Seller-wise breakdown with delivered earnings, withdrawals and available balance
        seller_rows = list(
            Account.objects.filter(
                order_commissions__isnull=False
            ).annotate(
                total_sold=Sum('order_commissions__total_item_amount'),
                total_commission_paid=Sum('order_commissions__admin_commission_amount'),
                net_earnings=Sum('order_commissions__seller_earning_amount'),
                order_items_count=Count('order_commissions')
            ).select_related('store').order_by('-total_sold')[:15]
        )
        for seller in seller_rows:
            bal = get_seller_balance_summary(seller, getattr(seller, 'store', None))
            seller.delivered_earnings = bal['total_delivered_earnings']
            seller.pending_balance = bal['pending_balance']
            seller.delivered_sales = bal['total_delivered_sales']
            seller.total_withdrawn = bal['total_withdrawn']
            seller.pending_withdrawal_amount = bal['pending_withdrawal_amount']
            seller.available_balance = bal['available_balance']
        seller_summary = seller_rows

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
        store = getattr(user, 'store', None)
        qs = SellerOrderCommission.objects.filter(seller=user)

        total_sales = qs.aggregate(Sum('total_item_amount'))['total_item_amount__sum'] or Decimal('0.00')
        total_commission_deducted = qs.aggregate(Sum('admin_commission_amount'))['admin_commission_amount__sum'] or Decimal('0.00')
        net_earnings = qs.aggregate(Sum('seller_earning_amount'))['seller_earning_amount__sum'] or Decimal('0.00')

        override = SellerCommissionOverride.objects.filter(seller=user, is_active=True).first()
        subscription = SellerSubscription.objects.filter(seller=user).select_related('plan').first()

        balance = get_seller_balance_summary(user, store)
        payout_configured = bool(store and has_configured_payout_gateway(store))
        withdrawal_requests = SellerWithdrawalRequest.objects.filter(
            seller=user
        ).select_related('processed_by').order_by('-requested_at')

        context.update({
            'title': 'My Earnings & Withdrawals',
            'active_menu': 'vendor_earnings',
            'total_sales': total_sales,
            'total_commission_deducted': total_commission_deducted,
            'net_earnings': net_earnings,
            'active_override': override,
            'subscription': subscription,
            'store': store,
            'payout_configured': payout_configured,
            'preferred_payout_method': store.get_preferred_payout_method_display() if store and store.preferred_payout_method else '',
            'withdrawal_requests': withdrawal_requests,
            **balance,
        })
        return context

    def post(self, request, *args, **kwargs):
        user = request.user
        store = getattr(user, 'store', None)
        if not store:
            messages.error(request, 'Please set up your seller store before requesting a withdrawal.')
            return redirect('vendor_profile')

        balance = get_seller_balance_summary(user, store)
        available = balance['available_balance']
        minimum = balance['minimum_withdrawal']

        if not has_configured_payout_gateway(store):
            messages.error(request, 'Please configure your payout gateway details in your profile first.')
            return redirect('vendor_profile')

        if available < minimum:
            messages.error(
                request,
                f'Your available balance ({balance["currency_symbol"]}{available}) is below the minimum withdrawal amount '
                f'({balance["currency_symbol"]}{minimum}).'
            )
            return redirect('vendor_earnings')

        raw_amount = (request.POST.get('amount') or '').strip()
        try:
            amount = Decimal(raw_amount).quantize(Decimal('0.01'))
        except (InvalidOperation, ValueError, TypeError):
            messages.error(request, 'Please enter a valid withdrawal amount.')
            return redirect('vendor_earnings')

        if amount <= Decimal('0.00'):
            messages.error(request, 'Withdrawal amount must be greater than zero.')
            return redirect('vendor_earnings')

        if amount > available:
            messages.error(request, f'Withdrawal amount cannot exceed your available balance ({balance["currency_symbol"]}{available}).')
            return redirect('vendor_earnings')

        snapshot = build_payout_details_snapshot(store)
        payout_method_label = snapshot.get('payout_method_label', store.preferred_payout_method)
        withdrawal = SellerWithdrawalRequest.objects.create(
            seller=user,
            store=store,
            amount=amount,
            currency=store.payout_currency,
            payout_method=store.preferred_payout_method,
            payout_details_snapshot=snapshot,
            status=SellerWithdrawalRequest.Status.PENDING,
        )

        email_context = {
            'name': user.get_full_name() or user.username,
            'store_name': store.name,
            'amount': f'{amount:.2f}',
            'currency': withdrawal.currency,
            'payout_method': payout_method_label,
            'status': 'Pending',
            'reference': withdrawal.transaction_reference or 'N/A',
            'admin_note': withdrawal.admin_note or 'N/A',
        }
        _send_template_email('withdrawal_request_submitted', [user.email], email_context)
        _send_template_email('withdrawal_request_admin_notice', _admin_recipient_emails(), email_context)

        messages.success(request, f'Withdrawal request for {balance["currency_symbol"]}{amount} submitted. It is now pending admin review.')
        return redirect('vendor_earnings')


# ==============================================================================
# F. ADMIN DASHBOARD: SELLER WITHDRAWAL REQUEST MANAGEMENT
# ==============================================================================

class AdminWithdrawalListView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, ListView):
    model = SellerWithdrawalRequest
    template_name = 'vendor/admin/withdrawal_list.html'
    context_object_name = 'withdrawals'
    paginate_by = 25

    def get_queryset(self):
        qs = SellerWithdrawalRequest.objects.select_related(
            'seller', 'store', 'processed_by'
        ).order_by('-requested_at')

        status = self.request.GET.get('status')
        if status:
            qs = qs.filter(status=status)

        seller_id = self.request.GET.get('seller')
        if seller_id:
            qs = qs.filter(seller_id=seller_id)

        country = self.request.GET.get('country')
        if country:
            qs = qs.filter(store__country=country)

        return qs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update({
            'title': 'Seller Withdrawal Requests',
            'active_menu': 'admin_withdrawals',
            'status_choices': SellerWithdrawalRequest.Status.choices,
            'country_choices': VendorStore.Country.choices,
            'sellers_filter': Account.objects.filter(
                withdrawal_requests__isnull=False
            ).distinct().order_by('username'),
            'pending_count': SellerWithdrawalRequest.objects.filter(status=SellerWithdrawalRequest.Status.PENDING).count(),
            'paid_count': SellerWithdrawalRequest.objects.filter(status=SellerWithdrawalRequest.Status.PAID).count(),
            'rejected_count': SellerWithdrawalRequest.objects.filter(status=SellerWithdrawalRequest.Status.REJECTED).count(),
        })
        return context


class AdminWithdrawalActionView(AdminRoleRequiredMixin, View):
    def post(self, request, pk):
        withdrawal = get_object_or_404(
            SellerWithdrawalRequest.objects.select_related('seller', 'store'), pk=pk
        )

        if withdrawal.status != SellerWithdrawalRequest.Status.PENDING:
            messages.error(request, 'This withdrawal request has already been processed.')
            return redirect('admin_withdrawals')

        action = (request.POST.get('action') or '').strip()
        transaction_reference = (request.POST.get('transaction_reference') or '').strip()
        admin_note = (request.POST.get('admin_note') or '').strip()

        seller = withdrawal.seller
        store = withdrawal.store
        seller_name = seller.get_full_name() or seller.username
        store_name = store.name if store else ''

        if action == 'paid':
            if not transaction_reference:
                messages.error(request, 'Transaction reference is required to mark the withdrawal as paid.')
                return redirect('admin_withdrawals')
            withdrawal.status = SellerWithdrawalRequest.Status.PAID
            withdrawal.transaction_reference = transaction_reference
            withdrawal.admin_note = admin_note
            withdrawal.processed_at = timezone.now()
            withdrawal.processed_by = request.user
            withdrawal.save(update_fields=[
                'status', 'transaction_reference', 'admin_note', 'processed_at', 'processed_by'
            ])
            email_context = {
                'name': seller_name,
                'store_name': store_name,
                'amount': f'{withdrawal.amount:.2f}',
                'currency': withdrawal.currency,
                'payout_method': withdrawal.get_payout_method_display(),
                'status': 'Paid',
                'reference': transaction_reference,
                'admin_note': admin_note or 'N/A',
            }
            _send_template_email('withdrawal_request_processed', [seller.email], email_context)
            messages.success(request, f'Withdrawal #{withdrawal.pk} marked as paid.')

        elif action in ('reject', 'rejected'):
            if not admin_note:
                messages.error(request, 'Please provide a reason before rejecting the withdrawal request.')
                return redirect('admin_withdrawals')
            withdrawal.status = SellerWithdrawalRequest.Status.REJECTED
            withdrawal.admin_note = admin_note
            withdrawal.processed_at = timezone.now()
            withdrawal.processed_by = request.user
            withdrawal.save(update_fields=['status', 'admin_note', 'processed_at', 'processed_by'])
            email_context = {
                'name': seller_name,
                'store_name': store_name,
                'amount': f'{withdrawal.amount:.2f}',
                'currency': withdrawal.currency,
                'payout_method': withdrawal.get_payout_method_display(),
                'status': 'Rejected',
                'reference': withdrawal.transaction_reference or 'N/A',
                'admin_note': admin_note,
            }
            _send_template_email('withdrawal_request_processed', [seller.email], email_context)
            messages.success(request, f'Withdrawal #{withdrawal.pk} rejected. Funds released back to seller available balance.')

        else:
            messages.error(request, 'Invalid withdrawal action.')

        return redirect('admin_withdrawals')
