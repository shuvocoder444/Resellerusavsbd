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
        sliders = Slider.objects.filter(is_active=True)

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
        category_product_categories = list(
            Category.objects.filter(
                is_active=True,
                products__is_active=True,
                products__status=Product.StatusChoice.PUBLISHED,
            )
            .exclude(slug__in=['jamdani-saree', 'tant-saree'])
            .annotate(published_product_count=Count('products'))
            .order_by('-published_product_count', 'order', 'name')[:10]
        )
        category_products_by_id = {
            category.pk: [] for category in category_product_categories
        }
        category_products = Product.objects.filter(
            category_id__in=category_products_by_id,
            is_active=True,
            status=Product.StatusChoice.PUBLISHED,
        ).select_related(
            'vendor', 'vendor__store', 'category'
        ).annotate(
            db_avg_rating=Avg('reviews__rating'),
            db_review_count=Count('reviews', distinct=True),
        ).order_by('category_id', '-created_at', '-pk')

        for product in category_products:
            products_for_category = category_products_by_id[product.category_id]
            if len(products_for_category) < 4:
                products_for_category.append(product)

        homepage_category_groups = [
            {
                'category': category,
                'products': assign_reviews(category_products_by_id[category.pk]),
            }
            for category in category_product_categories
        ]

        context.update(
            {
                "layout": "front",
                "layout_path": TemplateHelper.set_layout("layout_front.html", context),
                "active_url": self.request.path,
                "sliders": sliders,
                "recent_categories": recent_categories,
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
        context = super().get_context_data(**kwargs)

        context.update({
            # Pages
            'header_pages': Page.objects.filter(menu_group='header').order_by('order'),
            'footer_1_pages': Page.objects.filter(menu_group='footer_1').order_by('order'),
            'footer_2_pages': Page.objects.filter(menu_group='footer_2').order_by('order'),
            'footer_3_pages': Page.objects.filter(menu_group='footer_3').order_by('order'),
            'footer_4_pages': Page.objects.filter(menu_group='footer_4').order_by('order'),
            'all_categories_pages': Page.objects.filter(menu_group='all_categories').order_by('order'),

            # Categories (select_related parent যুক্ত করা হয়েছে)
            'header_categories': Category.objects.filter(menu_group='header').select_related('parent').order_by('order'),
            'footer_1_categories': Category.objects.filter(menu_group='footer_1').select_related('parent').order_by('order'),
            'footer_2_categories': Category.objects.filter(menu_group='footer_2').select_related('parent').order_by('order'),
            'footer_3_categories': Category.objects.filter(menu_group='footer_3').select_related('parent').order_by('order'),
            'footer_4_categories': Category.objects.filter(menu_group='footer_4').select_related('parent').order_by('order'),
            'all_categories_categories': Category.objects.filter(menu_group='all_categories').select_related('parent').order_by('order'),

            # Unassigned
            'unassigned_pages': Page.objects.filter(menu_group__in=['none', '', None]).order_by('title'),
            'unassigned_categories': Category.objects.filter(menu_group__in=['none', '', None]).select_related('parent').order_by('name'),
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

        return JsonResponse({'status': 'success', 'message': 'Removed from menu successfully.'})
    except Exception as e:
        return JsonResponse({'status': 'error', 'message': str(e)}, status=400)




class PageCreateView(LoginRequiredMixin, AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, CreateView):
    model = Page
    form_class = PageForm
    template_name = 'backend/page_form.html'
    success_url = reverse_lazy('page_list')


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




@login_required
def page_delete_view(request, slug):
    page = get_object_or_404(Page, slug=slug)
    page.delete()
    return redirect('page_list')

from django.contrib.auth.decorators import login_required

from apps.front_pages.models import Page


@login_required
def menu_reorder_view(request):
    if request.method == 'POST':
        try:
            item_ids = json.loads(request.POST.get('item_ids', '[]'))
            item_types = json.loads(request.POST.get('item_types', '[]'))  # প্রতিটি আইটেমের টাইপ (page নাকি category)
            target_group = request.POST.get('menu_group', 'header')

            for index, (item_id, item_type) in enumerate(zip(item_ids, item_types)):
                if item_type == 'category':
                    Category.objects.filter(id=item_id).update(order=index, menu_group=target_group)
                elif item_type == 'page':
                    Page.objects.filter(id=item_id).update(order=index, menu_group=target_group)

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
        messages.success(self.request, "স্লাইডার সফলভাবে তৈরি করা হয়েছে!")
        return super().form_valid(form)


class SliderUpdateView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, UpdateView):
    model = Slider
    form_class = SliderForm
    template_name = 'backend/slider_form.html'  # পাথ আপডেট করা হলো
    success_url = reverse_lazy('slider_list')

    def form_valid(self, form):
        messages.success(self.request, "স্লাইডার সফলভাবে আপডেট করা হয়েছে!")
        return super().form_valid(form)

class SliderDeleteView(AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, DeleteView):
    model = Slider
    template_name = 'backend/slider_confirm_delete.html' # পাথ ঠিক করা হলো
    success_url = reverse_lazy('slider_list')

    def delete(self, request, *kwargs):
        messages.success(self.request, "স্লাইডার সফলভাবে ডিলিট করা হয়েছে!")
        return super().delete(request, *kwargs)
