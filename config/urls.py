

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.contrib.sitemaps.views import sitemap
from django.http import HttpResponse
from django.urls import include, path, re_path
from django.views.static import serve

from apps.products.sitemaps import CategorySitemap, ProductSitemap, TagSitemap
from apps.products.views import PublicStoreProfileView, public_product_tag, toggle_store_follow
from web_project.views import SystemView

sitemaps = {
    'products': ProductSitemap,
    'categories': CategorySitemap,
    'tags': TagSitemap,
}

def robots_txt(request):
    sitemap_url = request.build_absolute_uri('/sitemap.xml')
    content = (
        "User-agent: *\n"
        "Allow: /\n"
        "Disallow: /jbdit-94/\n"
        "Disallow: /accounts/\n"
        "Disallow: /settings/\n"
        "Disallow: /ckeditor5/\n\n"
        f"Sitemap: {sitemap_url}\n"
    )
    return HttpResponse(content, content_type="text/plain")

urlpatterns = [
    # SEO: Sitemap & Robots
    path('sitemap.xml', sitemap, {'sitemaps': sitemaps}, name='django.contrib.sitemaps.views.sitemap'),
    path('robots.txt', robots_txt, name='robots_txt'),
    path('tag/<str:slug>/', public_product_tag, name='public_product_tag'),
    path('store/<slug:slug>/follow/', toggle_store_follow, name='store_follow'),
    path('store/<slug:slug>/', PublicStoreProfileView.as_view(), name='store_profile'),

    # pages urls (কাস্টম admin রুটগুলো Django-র ডিফল্ট এডমিনের আগে পাওয়ার জন্য এটি উপরে থাকবে)
    path("", include("apps.pages.urls")),

    # Django default admin
    path("jbdit-94", admin.site.urls),

    # starter urls
    path("", include("apps.sample.urls")),

    # front pages urls
    path("", include("apps.front_pages.urls")),
    # front pages urls
    path("", include("apps.vendor.urls")),

    # cash & accounts (finance) urls
    path("", include("apps.accounting.urls")),

    # accounts urls
    path("accounts/", include("apps.accounts.urls")),
    path("settings/", include("apps.setting.urls")),
    path("products/", include("apps.products.urls")),
    path("orders/", include("apps.orders.urls")),
    path("inventory/", include("apps.inventory_ledger.urls")),

    # 🌟 CKEditor 5 এর আপলোড ইউআরএল (এই লাইনটি অবশ্যই যুক্ত করতে হবে)
    path("ckeditor5/", include('django_ckeditor_5.urls')),
]

# লোকাল ও প্রোডাকশন (cPanel Passenger) মিডিয়া ফাইল সার্ভ করার জন্য:
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
else:
    urlpatterns += [
        re_path(r"^media/(?P<path>.*)$", serve, {"document_root": settings.MEDIA_ROOT}),
    ]

handler404 = SystemView.as_view(template_name="pages_misc_error.html", status=404)
handler403 = SystemView.as_view(template_name="pages_misc_not_authorized.html", status=403)
handler400 = SystemView.as_view(template_name="pages_misc_error.html", status=400)
handler500 = SystemView.as_view(template_name="pages_misc_error.html", status=500)
