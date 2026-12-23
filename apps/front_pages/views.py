from django.core.paginator import EmptyPage, Paginator
from django.db.models import Avg, Count
from django.views.generic import TemplateView

from apps.front_pages.models import Slider
from apps.products.models import (
    Category,  # ক্যাটাগরি মডেলটি ইমপোর্ট করা হলো
    Product,  # Product মডেলটি ইমপোর্ট করা হলো
)
from web_project import TemplateLayout
from web_project.template_helpers.theme import TemplateHelper


class FrontPagesView(TemplateView):
    def get_context_data(self, **kwargs):
        context = TemplateLayout.init(self, super().get_context_data(**kwargs))

        # ১. একটিভ স্লাইডার
        sliders = Slider.objects.filter(is_active=True).order_by('-created_at', '-pk')

        # ২. ক্যাটাগরি
        recent_categories = Category.objects.filter(
            is_active=True
        ).order_by('order', '-created_at')[:8]

        # ৩. ফ্ল্যাশ সেল প্রোডাক্ট
        try:
            flash_sale_qs = Product.objects.filter(
                is_active=True, status='published'
            ).select_related('vendor', 'vendor__store', 'category').annotate(
                db_avg_rating=Avg('reviews__rating'),
                db_review_count=Count('reviews', distinct=True)
            ).order_by('-created_at')[:10]
        except Exception:
            flash_sale_qs = Product.objects.filter(
                is_active=True, status='published'
            ).select_related('vendor', 'vendor__store', 'category').order_by('-created_at')[:10]

        # ৪. Just For You প্রোডাক্ট
        try:
            just_for_you_qs = Product.objects.filter(
                is_active=True, status='published'
            ).select_related('vendor', 'vendor__store', 'category').annotate(
                db_avg_rating=Avg('reviews__rating'),
                db_review_count=Count('reviews', distinct=True)
            ).order_by('-created_at')
        except Exception:
            just_for_you_qs = Product.objects.filter(
                is_active=True, status='published'
            ).select_related('vendor', 'vendor__store', 'category').order_by('-created_at')

        jfy_paginator = Paginator(just_for_you_qs, 12)
        try:
            jfy_page = jfy_paginator.page(1)
            just_for_you_list = list(jfy_page)
            has_more_products = jfy_page.has_next()
        except EmptyPage:
            just_for_you_list = []
            has_more_products = False

        def assign_reviews(products_list):
            for prod in products_list:
                prod.custom_review_count = getattr(prod, 'db_review_count', 0) or 0
                real_rating = getattr(prod, 'db_avg_rating', None)
                prod.custom_rating = round(float(real_rating), 1) if real_rating is not None else 0
            return products_list

        flash_sale_products = assign_reviews(list(flash_sale_qs))
        just_for_you_products = assign_reviews(just_for_you_list)
        import random
        from django.urls import reverse

        all_active_categories = list(
            Category.objects.filter(is_active=True).order_by('order', '-created_at', 'name')
        )
        # 1st section: 4 cards of Categories only (4 categories per card = 16 slots)
        cat_card_titles = [
            'Shop by Category',
            'Popular Categories',
            'Explore Categories',
            'Featured Categories',
        ]
        homepage_category_cards = []
        if all_active_categories:
            for idx, card_title in enumerate(cat_card_titles):
                start = (idx * 4) % len(all_active_categories)
                card_cats = []
                for offset in range(min(4, len(all_active_categories))):
                    card_cats.append(all_active_categories[(start + offset) % len(all_active_categories)])
                homepage_category_cards.append({
                    'title': card_title,
                    'categories': card_cats,
                })

        all_published_products = assign_reviews(list(
            Product.objects.filter(
                is_active=True,
                status=Product.StatusChoice.PUBLISHED,
            ).select_related(
                'vendor', 'vendor__store', 'category'
            ).annotate(
                db_avg_rating=Avg('reviews__rating'),
                db_review_count=Count('reviews', distinct=True),
            ).order_by('-created_at', '-pk')
        ))

        def pick_four_products(offset=0):
            if not all_published_products:
                return []
            pool = list(all_published_products)
            if len(pool) > 4:
                random.shuffle(pool)
            result = []
            for i in range(min(4, len(pool))):
                result.append(pool[(offset + i) % len(pool)])
            return result

        # Product bento cards with generic titles (no mismatched category names)
        curated_titles = [
            'Top Products',
            'Featured Products',
            'Best Sellers',
            'Trending Now',
            'New Arrivals',
            'Customer Favorites',
            'Popular Picks',
            'Handpicked Deals',
        ]
        shop_url = reverse('public_product_list')
        homepage_category_groups = [
            {
                'title': title,
                'url': shop_url,
                'products': pick_four_products(idx * 2),
            }
            for idx, title in enumerate(curated_titles)
        ]

        context.update(
            {
                "layout": "front",
                "layout_path": TemplateHelper.set_layout("layout_front.html", context),
                "active_url": self.request.path,
                "sliders": sliders,
                "recent_categories": recent_categories,
                "homepage_category_cards": homepage_category_cards,
                "flash_sale_products": flash_sale_products,
                "just_for_you_products": just_for_you_products,
                "homepage_category_groups": homepage_category_groups,
                "has_more_products": has_more_products,
            }
        )

        TemplateHelper.map_context(context)
        return context



from django.http import JsonResponse
from django.template.loader import render_to_string
from django.views.decorators.http import require_GET


@require_GET
def load_more_just_for_you(request):
    page = request.GET.get('page', 2) # প্রথম পেজে অলরেডি ১২টি থাকবে, তাই ডিফল্ট ২

    products_qs = Product.objects.filter(
        is_active=True, status='published'
    ).select_related('vendor', 'vendor__store', 'category').annotate(
        db_avg_rating=Avg('reviews__rating'),
        db_review_count=Count('reviews', distinct=True)
    ).order_by('-created_at') # '?' দিলে প্রতি রিকোয়েস্টে ডুপ্লিকেট আসতে পারে, তাই নির্দিষ্ট ফিল্ডে সর্ট করা নিরাপদ

    paginator = Paginator(products_qs, 12)

    try:
        products = paginator.page(page)
    except EmptyPage:
        return JsonResponse({'html': '', 'has_next': False})

    for prod in products:
        prod.custom_review_count = getattr(prod, 'db_review_count', 0) or 0
        real_rating = getattr(prod, 'db_avg_rating', None)
        prod.custom_rating = round(float(real_rating), 1) if real_rating is not None else 0

    html = render_to_string(
        'includes/product_card_loop.html',
        {'products': products},
        request=request
    )

    return JsonResponse({
        'html': html,
        'has_next': products.has_next()
    })



import json

from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse_lazy
from django.views.generic import CreateView, DetailView, TemplateView, UpdateView

from apps.accounts.views import AdminRoleRequiredMixin, VuxyVerticalLayoutMixin

from .forms import PageForm
from .models import Page


# ১. পেজ লিস্ট, সার্চ/ফিল্টার এবং পেজিনেশন সহ ভিউ (TemplateView ব্যবহার করা হয়েছে)
class PageListView(LoginRequiredMixin, AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, TemplateView):
    template_name = 'backend/page_list.html'

    def get_context_data(self, **kwargs):
        ensure_seller_pages_exist()
        context = super().get_context_data(**kwargs)
        request = self.request

        query = request.GET.get('q', '')
        group_filter = request.GET.get('group', '')

        pages_list = Page.objects.all().order_by('-id')

        if query:
            pages_list = pages_list.filter(title__icontains=query)
        if group_filter:
            pages_list = pages_list.filter(menu_group=group_filter)

        # পেজিনেশন (প্রতি পেজে ১০টি করে পেজ দেখাবে)
        paginator = Paginator(pages_list, 10)
        page_number = request.GET.get('page')
        pages = paginator.get_page(page_number)

        context.update({
            'pages': pages,
            'query': query,
            'group_filter': group_filter,
            'menu_groups': Page.MENU_GROUPS,
        })
        return context




# apps/front_pages/views.py
class MenuSetupView(LoginRequiredMixin, AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, TemplateView):
    template_name = 'backend/menu_setup.html'

    def get_context_data(self, **kwargs):
        ensure_seller_pages_exist()
        context = super().get_context_data(**kwargs)

        for idx, (slug, title) in enumerate([
            ("deshdoor-live", "DeshDoor Live"),
            ("customer-service", "Customer Service"),
            ("todays-deals", "Today's Deals"),
        ], start=1):
            Page.objects.get_or_create(
                slug=slug,
                defaults={"title": title, "content": f"<h2>{title}</h2>", "menu_group": "header", "order": idx},
            )
        ensure_seller_pages_exist()

        header_pages = Page.objects.filter(menu_group='header').order_by('order', 'id')
        footer_1_pages = Page.objects.filter(menu_group='footer_1').order_by('order', 'id')
        footer_2_pages = Page.objects.filter(menu_group='footer_2').order_by('order', 'id')
        footer_3_pages = Page.objects.filter(menu_group='footer_3').order_by('order', 'id')
        footer_4_pages = Page.objects.filter(menu_group='footer_4').order_by('order', 'id')
        all_categories_pages = Page.objects.filter(menu_group='all_categories').order_by('order', 'id')

        header_categories = Category.objects.filter(menu_group='header').select_related('parent').order_by('order', 'id')
        footer_1_categories = Category.objects.filter(menu_group='footer_1').select_related('parent').order_by('order', 'id')
        footer_2_categories = Category.objects.filter(menu_group='footer_2').select_related('parent').order_by('order', 'id')
        footer_3_categories = Category.objects.filter(menu_group='footer_3').select_related('parent').order_by('order', 'id')
        footer_4_categories = Category.objects.filter(menu_group='footer_4').select_related('parent').order_by('order', 'id')
        all_categories_categories = Category.objects.filter(menu_group='all_categories').select_related('parent').order_by('order', 'id')

        unassigned_pages = Page.objects.filter(menu_group__in=['none', '', None]).order_by('title')
        unassigned_categories = Category.objects.filter(menu_group__in=['none', '', None]).select_related('parent').order_by('name')

        context.update({
            'all_pages': Page.objects.all().order_by('title'),
            'menu_group_choices': [
                ('none', 'Unassigned (Hidden)'),
                ('header', 'Header Menu'),
                ('footer_1', 'Footer 1 (Get to Know Us)'),
                ('footer_2', 'Footer 2 (Customer Service)'),
                ('footer_3', 'Footer 3 (Guidelines & Policies)'),
                ('footer_4', 'Footer 4 (More Info)'),
            ],
            # Pages
            'header_pages': Page.objects.filter(menu_group='header').order_by('order'),
            'footer_1_pages': Page.objects.filter(menu_group='footer_1').order_by('order'),
            'footer_2_pages': Page.objects.filter(menu_group='footer_2').order_by('order'),
            'footer_3_pages': Page.objects.filter(menu_group='footer_3').order_by('order'),
            'footer_4_pages': Page.objects.filter(menu_group='footer_4').order_by('order'),
            'all_categories_pages': Page.objects.filter(menu_group='all_categories').order_by('order'),
            'header_pages': header_pages,
            'footer_1_pages': footer_1_pages,
            'footer_2_pages': footer_2_pages,
            'footer_3_pages': footer_3_pages,
            'footer_4_pages': footer_4_pages,
            'all_categories_pages': all_categories_pages,

            # Categories (select_related parent যুক্ত করা হয়েছে)
            'header_categories': Category.objects.filter(menu_group='header').select_related('parent').order_by('order'),
            'footer_1_categories': Category.objects.filter(menu_group='footer_1').select_related('parent').order_by('order'),
            'footer_2_categories': Category.objects.filter(menu_group='footer_2').select_related('parent').order_by('order'),
            'footer_3_categories': Category.objects.filter(menu_group='footer_3').select_related('parent').order_by('order'),
            'footer_4_categories': Category.objects.filter(menu_group='footer_4').select_related('parent').order_by('order'),
            'all_categories_categories': Category.objects.filter(menu_group='all_categories').select_related('parent').order_by('order'),
            # Categories
            'header_categories': header_categories,
            'footer_1_categories': footer_1_categories,
            'footer_2_categories': footer_2_categories,
            'footer_3_categories': footer_3_categories,
            'footer_4_categories': footer_4_categories,
            'all_categories_categories': all_categories_categories,

            # Unassigned
            'unassigned_pages': Page.objects.filter(menu_group__in=['none', '', None]).order_by('title'),
            'unassigned_categories': Category.objects.filter(menu_group__in=['none', '', None]).select_related('parent').order_by('name'),
            'unassigned_pages': unassigned_pages,
            'unassigned_categories': unassigned_categories,

            # Exact Counts
            'unassigned_count': unassigned_pages.count() + unassigned_categories.count(),
            'header_count': header_pages.count() + header_categories.count(),
            'all_categories_count': all_categories_pages.count() + all_categories_categories.count(),
            'footer_1_count': footer_1_pages.count() + footer_1_categories.count(),
            'footer_2_count': footer_2_pages.count() + footer_2_categories.count(),
            'footer_3_count': footer_3_pages.count() + footer_3_categories.count(),
            'footer_4_count': footer_4_pages.count() + footer_4_categories.count(),
        })
        return context



from django.views.decorators.http import require_POST

from apps.front_pages.models import Page


@login_required
@require_POST
def remove_from_menu_view(request):
    item_id = request.POST.get('item_id')
    item_type = request.POST.get('item_type')  # 'page' অথবা 'category'

    try:
        if item_type == 'category':
            item = Category.objects.get(id=item_id)
        else:
            item = Page.objects.get(id=item_id)

        item.menu_group = 'none'  # ডেটা ডিলিট হবে না, শুধু মেনু থেকে সরবে
        item.save()

        from django.core.cache import cache
        cache.delete('global_footer_menu_context_v2')

        return JsonResponse({'status': 'success', 'message': 'Removed from menu successfully.'})
    except Exception as e:
        return JsonResponse({'status': 'error', 'message': str(e)}, status=400)




class PageCreateView(LoginRequiredMixin, AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, CreateView):
    model = Page
    form_class = PageForm
    template_name = 'backend/page_form.html'
    success_url = reverse_lazy('page_list')

    def form_valid(self, form):
        from django.core.cache import cache
        response = super().form_valid(form)
        cache.delete('global_footer_menu_context_v2')
        return response


class PageDetailView(VuxyVerticalLayoutMixin, DetailView):
    model = Page
    template_name = 'page_detail.html'
    context_object_name = 'page'
    slug_field = 'slug'
    slug_url_kwarg = 'slug'


class PageUpdateView(LoginRequiredMixin, AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, UpdateView):
    model = Page
    form_class = PageForm
    template_name = 'backend/page_form.html'
    success_url = reverse_lazy('page_list')
    slug_field = 'slug'
    slug_url_kwarg = 'slug'

    def form_valid(self, form):
        from django.core.cache import cache
        response = super().form_valid(form)
        cache.delete('global_footer_menu_context_v2')
        return response




@login_required
def page_delete_view(request, slug):
    from django.core.cache import cache
    page = get_object_or_404(Page, slug=slug)
    page.delete()
    cache.delete('global_footer_menu_context_v2')
    return redirect('page_list')

from django.contrib.auth.decorators import login_required

from apps.front_pages.models import Page


@login_required
def menu_reorder_view(request):
    if request.method == 'POST':
        try:
            from django.core.cache import cache
            action = request.POST.get('action', '').strip()
            target_group = request.POST.get('menu_group', 'header').strip() or 'none'

            if action == 'assign_single':
                item_id = request.POST.get('item_id')
                item_type = request.POST.get('item_type', 'page')
                if item_type == 'category':
                    Category.objects.filter(id=item_id).update(menu_group=target_group)
                else:
                    Page.objects.filter(id=item_id).update(menu_group=target_group)
                cache.delete('global_footer_menu_context_v2')
                return JsonResponse({'status': 'success', 'message': 'Menu location updated!'})

            if action == 'save_all':
                all_groups = json.loads(request.POST.get('all_groups_data', '{}'))
                for grp_name, entries in all_groups.items():
                    for index, entry in enumerate(entries):
                        item_id = entry.get('id')
                        item_type = entry.get('type')
                        order = entry.get('order', index)
                        parent_id = entry.get('parent_id')
                        if item_type == 'category':
                            Category.objects.filter(id=item_id).update(
                                order=order,
                                menu_group=grp_name,
                                parent_id=parent_id if parent_id else None,
                            )
                        elif item_type == 'page':
                            Page.objects.filter(id=item_id).update(order=order, menu_group=grp_name)
                cache.delete('global_footer_menu_context_v2')
                return JsonResponse({'status': 'success', 'message': 'All menu changes saved successfully!'})

            items_data_raw = request.POST.get('items_data', '').strip()
            if items_data_raw:
                items_data = json.loads(items_data_raw)
                for index, entry in enumerate(items_data):
                    item_id = entry.get('id')
                    item_type = entry.get('type')
                    order = entry.get('order', index)
                    parent_id = entry.get('parent_id')
                    if item_type == 'category':
                        Category.objects.filter(id=item_id).update(
                            order=order,
                            menu_group=target_group,
                            parent_id=parent_id if parent_id else None,
                        )
                    elif item_type == 'page':
                        Page.objects.filter(id=item_id).update(order=order, menu_group=target_group)
            else:
                item_ids = json.loads(request.POST.get('item_ids', '[]'))
                item_types = json.loads(request.POST.get('item_types', '[]'))
                for index, (item_id, item_type) in enumerate(zip(item_ids, item_types)):
                    if item_type == 'category':
                        Category.objects.filter(id=item_id).update(order=index, menu_group=target_group)
                    elif item_type == 'page':
                        Page.objects.filter(id=item_id).update(order=index, menu_group=target_group)

            cache.delete('global_footer_menu_context_v2')
            return JsonResponse({'status': 'success', 'message': 'Menu updated successfully!'})
        except Exception as e:
            return JsonResponse({'status': 'error', 'message': str(e)}, status=400)
    return JsonResponse({'status': 'invalid method'}, status=405)




from django.contrib import messages
from django.urls import reverse_lazy
from django.views.generic import CreateView, DeleteView, ListView, UpdateView

from .forms import SliderForm

# আপনার প্রজেক্টের ভিউ ফাইল থেকে মিক্সিনগুলো ইমপোর্ট করুন (যদি আলাদা ফাইলে থাকে)
# from .views import AdminRoleRequiredMixin, VuxyVerticalLayoutMixin


class SliderListView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, ListView):
    model = Slider
    template_name = 'backend/slider_list.html'
    context_object_name = 'sliders'
    paginate_by = 10

class SliderCreateView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, CreateView):
    model = Slider
    form_class = SliderForm
    template_name = 'backend/slider_form.html'  # পাথ আপডেট করা হলো
    success_url = reverse_lazy('slider_list')

    def form_valid(self, form):
        messages.success(self.request, "Slider created successfully!")
        return super().form_valid(form)


class SliderUpdateView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, UpdateView):
    model = Slider
    form_class = SliderForm
    template_name = 'backend/slider_form.html'  # পাথ আপডেট করা হলো
    success_url = reverse_lazy('slider_list')

    def form_valid(self, form):
        messages.success(self.request, "Slider updated successfully!")
        return super().form_valid(form)

class SliderDeleteView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, DeleteView):
    model = Slider
    template_name = 'backend/slider_confirm_delete.html' # পাথ ঠিক করা হলো
    success_url = reverse_lazy('slider_list')

    def delete(self, request, *kwargs):
        messages.success(self.request, "Slider deleted successfully!")
        return super().delete(request, *kwargs)


class DeshiDoorLiveView(TemplateView):
    """DeshDoor Live: Latest arrivals and Best/Featured products."""
    template_name = 'deshidoor_live.html'

    def get_context_data(self, **kwargs):
        context = TemplateLayout.init(self, super().get_context_data(**kwargs))
        tab = self.request.GET.get('tab', 'all').strip().lower()

        base_qs = Product.objects.filter(
            is_active=True, status='published'
        ).select_related('vendor', 'vendor__store', 'category')

        latest_products = list(base_qs.order_by('-created_at')[:16])
        best_products = list(
            base_qs.filter(is_featured=True).order_by('-created_at')[:16]
        )
        if not best_products:
            best_products = list(base_qs.order_by('-is_paimart_verified', '-created_at')[:16])

        context.update({
            'layout': 'front',
            'layout_path': TemplateHelper.set_layout('layout_front.html', context),
            'title': 'DeshDoor Live — Latest & Best Products',
            'active_tab': tab,
            'latest_products': latest_products,
            'best_products': best_products,
        })
        TemplateHelper.map_context(context)
        return context


class TodaysDealsView(TemplateView):
    """Today's Deals: Active Deal Campaigns & Discounted Products."""
    template_name = 'todays_deals.html'

    def get_context_data(self, **kwargs):
        from django.db.models import F

        from apps.products.models import DealCampaign

        context = TemplateLayout.init(self, super().get_context_data(**kwargs))
        sort = self.request.GET.get('sort', 'discount').strip().lower()

        base_qs = Product.objects.filter(
            is_active=True, status='published'
        ).select_related('vendor', 'vendor__store', 'category')

        deals_qs = base_qs.filter(old_price__isnull=False, old_price__gt=F('price'))
        if sort == 'price_asc':
            deals_qs = deals_qs.order_by('price')
        elif sort == 'newest':
            deals_qs = deals_qs.order_by('-created_at')
        else:
            deals_qs = deals_qs.order_by('-is_featured', '-created_at')

        deal_products = list(deals_qs[:24])
        if not deal_products:
            deal_products = list(base_qs.order_by('-is_featured', '-created_at')[:24])

        active_campaigns = DealCampaign.objects.filter(is_active=True).order_by('-created_at')[:6]

        context.update({
            'layout': 'front',
            'layout_path': TemplateHelper.set_layout('layout_front.html', context),
            'title': "Today's Deals | DeshDoor",
            'sort': sort,
            'products': deal_products,
            'active_campaigns': active_campaigns,
        })
        TemplateHelper.map_context(context)
        return context


def ensure_seller_pages_exist():
    """Ensure BD Seller and USA Seller pages exist in Page table for All Pages & Menu Setup."""
    from django.core.cache import cache
    created_any = False
    seller_policy_html = (
        "<h2>1. Information We Collect From Sellers</h2>"
        "<p>When you register as a seller on DeshDoor, we collect your store details, contact information, KYC verification documents (NID/Trade License for Bangladesh sellers or EIN/SSN &amp; Government ID for USA sellers), and payout account details.</p>"
        "<h2>2. How We Use Seller Information</h2>"
        "<p>Your information is used strictly to verify your identity, list and fulfill customer orders, calculate shipping &amp; commissions, and process secure payouts.</p>"
        "<h2>3. Data Protection &amp; Confidentiality</h2>"
        "<p>All KYC documents and bank/MFS/ACH payout credentials are stored securely and are never sold or shared with unauthorized third parties.</p>"
    )
    seller_terms_html = (
        "<h2>1. Seller Eligibility &amp; Verification</h2>"
        "<p>All sellers must provide accurate business, contact, and KYC information. Accounts are subject to admin verification before or after listing products.</p>"
        "<h2>2. Product Authenticity &amp; Compliance</h2>"
        "<p>Sellers must only list authentic, legal, and accurately described products with valid pricing, stock, and shipping rate plans. Counterfeit or prohibited items are strictly forbidden.</p>"
        "<h2>3. Orders, Commissions &amp; Payouts</h2>"
        "<p>Sellers agree to fulfill confirmed orders promptly. Platform commissions or subscription fees apply according to your active plan, and payouts are settled to your verified payout account.</p>"
        "<h2>4. Returns &amp; Policy Violations</h2>"
        "<p>Sellers must cooperate with DeshDoor customer support on valid return/refund claims. Repeated policy violations may result in listing removal or account suspension.</p>"
    )
    for slug, title, group, content in [
        ('become-bd-seller', 'Become a BD Seller', 'footer_4', '<p>Become a BD Seller on DeshDoor.</p>'),
        ('become-usa-seller', 'Become a USA Seller', 'footer_4', '<p>Become a USA Seller on DeshDoor.</p>'),
        ('shipping-rates-policies', 'Shipping Rates & Policies', 'footer_2', '<p>Shipping Rates &amp; Policies on DeshDoor.</p>'),
        ('seller-privacy-policy', 'Seller Privacy Policy', 'none', seller_policy_html),
        ('seller-terms-conditions', 'Seller Terms & Conditions', 'none', seller_terms_html),
    ]:
        _, created = Page.objects.get_or_create(
            slug=slug,
            defaults={
                'title': title,
                'menu_group': group,
                'content': content,
            },
        )
        if created:
            created_any = True
    if created_any:
        cache.delete('global_footer_menu_context_v2')


class BecomeSellerView(TemplateView):
    """Public Become a Seller landing page (supports All, BD, or USA)."""
    template_name = 'become_seller.html'
    seller_country = None

    def get_template_names(self):
        if self.seller_country == 'BD':
            return ['become_bd_seller.html']
        if self.seller_country == 'USA':
            return ['become_usa_seller.html']
        return [self.template_name]

    def get_context_data(self, **kwargs):
        ensure_seller_pages_exist()
        context = TemplateLayout.init(self, super().get_context_data(**kwargs))
        if self.seller_country == 'BD':
            page_title = 'Become a BD Seller | DeshDoor'
        elif self.seller_country == 'USA':
            page_title = 'Become a USA Seller | DeshDoor'
        else:
            page_title = 'Become a Seller | DeshDoor'
        context.update({
            'layout': 'front',
            'layout_path': TemplateHelper.set_layout('layout_front.html', context),
            'title': page_title,
            'seller_country': self.seller_country,
        })
        TemplateHelper.map_context(context)
        return context


class ShippingRatesPoliciesView(TemplateView):
    """Public Shipping Rates & Policies page showing live rate plans and delivery policies."""
    template_name = 'shipping_rates_policies.html'

    def get_context_data(self, **kwargs):
        from apps.products.models import DeliverySettings, ShippingRatePlan
        ensure_seller_pages_exist()
        context = TemplateLayout.init(self, super().get_context_data(**kwargs))
        bdt_rate = DeliverySettings.get_bdt_per_usd_rate()
        active_plans = list(ShippingRatePlan.objects.filter(is_active=True).order_by('weight_from_kg', 'weight_to_kg', 'base_charge_usd'))
        for p in active_plans:
            p.base_charge_bdt = round(float(p.base_charge_usd) * bdt_rate, 2)
        context.update({
            'layout': 'front',
            'layout_path': TemplateHelper.set_layout('layout_front.html', context),
            'title': 'Shipping Rates & Policies | DeshDoor',
            'bd_to_usa_plans': [p for p in active_plans if p.shipping_zone == ShippingRatePlan.Zone.BD_TO_USA],
            'usa_domestic_plans': [p for p in active_plans if p.shipping_zone == ShippingRatePlan.Zone.USA_DOMESTIC],
        })
        TemplateHelper.map_context(context)
        return context


class CustomerServiceView(TemplateView):
    """Public Customer Service & Contact Page (controlled from Admin Dashboard)."""
    template_name = 'customer_service.html'

    def get_context_data(self, **kwargs):
        from apps.front_pages.models import CustomerServiceSettings
        context = TemplateLayout.init(self, super().get_context_data(**kwargs))
        cs_settings = CustomerServiceSettings.get_solo()
        context.update({
            'layout': 'front',
            'layout_path': TemplateHelper.set_layout('layout_front.html', context),
            'title': cs_settings.hero_title,
            'cs_settings': cs_settings,
        })
        TemplateHelper.map_context(context)
        return context

    def post(self, request, *args, **kwargs):
        from django.shortcuts import redirect

        from apps.front_pages.models import ContactMessage, CustomerServiceSettings

        cs_settings = CustomerServiceSettings.get_solo()
        if not cs_settings.is_contact_form_enabled:
            messages.error(request, 'Contact form is currently disabled by administration.')
            return redirect('customer_service')

        name = request.POST.get('name', '').strip()
        email = request.POST.get('email', '').strip()
        phone = request.POST.get('phone', '').strip()
        order_id = request.POST.get('order_id', '').strip()
        subject = request.POST.get('subject', '').strip()
        message_body = request.POST.get('message', '').strip()

        if not name or not email or not subject or not message_body:
            messages.error(request, 'Please fill in your name, email, subject, and message.')
            return self.render_to_response(self.get_context_data())

        ContactMessage.objects.create(
            name=name,
            email=email,
            phone=phone,
            order_id=order_id,
            subject=subject,
            message=message_body,
        )
        messages.success(request, 'Your message has been sent successfully! Our support team will contact you shortly.')
        return redirect('customer_service')


class AdminCustomerServiceView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, TemplateView):
    """Admin Dashboard control panel for Customer Service page & Contact Messages."""
    template_name = 'backend/admin_customer_service.html'

    def get_context_data(self, **kwargs):
        from apps.front_pages.models import ContactMessage, CustomerServiceSettings
        context = super().get_context_data(**kwargs)
        cs_settings = CustomerServiceSettings.get_solo()
        status_filter = self.request.GET.get('status', '').strip().upper()
        msgs = ContactMessage.objects.all()
        if status_filter in ('NEW', 'IN_PROGRESS', 'RESOLVED'):
            msgs = msgs.filter(status=status_filter)

        context.update({
            'cs_settings': cs_settings,
            'contact_messages': msgs[:100],
            'status_filter': status_filter,
            'new_count': ContactMessage.objects.filter(status=ContactMessage.Status.NEW).count(),
            'title': 'Customer Service Control Center',
        })
        return context

    def post(self, request, *args, **kwargs):
        from django.shortcuts import get_object_or_404, redirect

        from apps.front_pages.models import ContactMessage, CustomerServiceSettings

        action = request.POST.get('action', '')
        if action == 'save_settings':
            cs = CustomerServiceSettings.get_solo()
            cs.hero_title = request.POST.get('hero_title', cs.hero_title).strip() or cs.hero_title
            cs.hero_subtitle = request.POST.get('hero_subtitle', cs.hero_subtitle).strip()
            cs.support_email = request.POST.get('support_email', cs.support_email).strip() or cs.support_email
            cs.bd_phone = request.POST.get('bd_phone', cs.bd_phone).strip()
            cs.usa_phone = request.POST.get('usa_phone', cs.usa_phone).strip()
            cs.whatsapp_number = request.POST.get('whatsapp_number', cs.whatsapp_number).strip()
            cs.bd_office_address = request.POST.get('bd_office_address', cs.bd_office_address).strip()
            cs.usa_office_address = request.POST.get('usa_office_address', cs.usa_office_address).strip()
            cs.support_hours = request.POST.get('support_hours', cs.support_hours).strip()
            cs.announcement_note = request.POST.get('announcement_note', '').strip()
            cs.is_contact_form_enabled = request.POST.get('is_contact_form_enabled') == 'on'
            cs.save()
            messages.success(request, 'Customer Service page settings updated.')
        elif action == 'update_message':
            msg_obj = get_object_or_404(ContactMessage, pk=request.POST.get('message_id'))
            new_status = request.POST.get('status', msg_obj.status)
            if new_status in ('NEW', 'IN_PROGRESS', 'RESOLVED'):
                msg_obj.status = new_status
            msg_obj.admin_note = request.POST.get('admin_note', msg_obj.admin_note).strip()
            msg_obj.save(update_fields=['status', 'admin_note', 'updated_at'])
            messages.success(request, f"Ticket #{msg_obj.pk} updated.")
        elif action == 'delete_message':
            msg_obj = get_object_or_404(ContactMessage, pk=request.POST.get('message_id'))
            msg_obj.delete()
            messages.info(request, 'Message deleted.')

        return redirect('admin_customer_service')
