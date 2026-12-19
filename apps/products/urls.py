from django.urls import path
from django.views.generic import RedirectView

from . import views

urlpatterns = [
    path('categories/', views.CategoryListView.as_view(), name='category_list'),
    path('categories/add/', views.CategoryCreateView.as_view(), name='category_add'),
    path('categories/<int:pk>/edit/', views.CategoryUpdateView.as_view(), name='category_edit'),
    path('categories/<int:pk>/delete/', views.CategoryDeleteView.as_view(), name='category_delete'),
    path('categories/bulk-delete/', views.CategoryBulkDeleteView.as_view(), name='category_bulk_delete'),
    path('backend/tags/', views.TagListView.as_view(), name='tag_list'),
    path('backend/tags/add/', views.TagCreateView.as_view(), name='tag_create'),
    path('backend/tags/<int:pk>/edit/', views.TagUpdateView.as_view(), name='tag_update'),
    path('backend/tags/<int:pk>/delete/', views.TagDeleteView.as_view(), name='tag_delete'),
    path( 'product/<int:pk>/review/', views.submit_review, name='submit_review' ),
    path('product/<int:pk>/wishlist/', views.toggle_wishlist, name='toggle_wishlist'),
    path('tag-suggestions/', views.tag_suggestions, name='tag_suggestions'),
    path('product/<int:pk>/print-label/', views.product_print_label, name='product_print_label'),
    path('search/suggestions/', views.product_search_suggestions, name='product_search_suggestions'),

    path('', views.ProductListView.as_view(), name='product_list'),
    path('add/', views.ProductCreateView.as_view(), name='product_add'),
    path('bulk-action/', views.ProductBulkActionView.as_view(), name='product_bulk_action'),
    path('approval-queue/', views.AdminProductApprovalView.as_view(), name='admin_product_approval'),
    path('edit/<int:pk>/', views.ProductUpdateView.as_view(), name='product_edit'),
    path('delete/<int:pk>/', views.ProductDeleteView.as_view(), name='product_delete'),
    path('toggle-verify/<int:pk>/', views.toggle_product_verification, name='toggle_product_verification'),
    path('shop/', views.PublicProductListView.as_view(), name='public_product_list'),
    path('store/<slug:slug>/follow/', RedirectView.as_view(pattern_name='store_follow', permanent=False), name='legacy_store_follow'),
    path('store/<slug:slug>/', RedirectView.as_view(pattern_name='store_profile', permanent=True), name='legacy_store_profile'),
    path('category/', views.PublicCategoryListView.as_view(), name='public_category_list'),
    path('category/<slug:slug>/', views.CategoryDetailView.as_view(), name='category_detail'),
    # Campaign & Deals URLs
    path('campaign/<slug:slug>/', views.DealCampaignLandingView.as_view(), name='deal_campaign_detail'),
    path('campaign/<slug:slug>/deals/', views.DealCampaignDealsView.as_view(), name='deal_campaign_deals'),
    path('campaign/<slug:slug>/category/<slug:cat_slug>/', views.DealCampaignDealsView.as_view(), name='deal_campaign_category'),
    path('mega-deals/', views.MegaDealsRedirectView.as_view(), name='mega_deals_page'),
    path('flash-sale/', views.FlashSaleRedirectView.as_view(), name='flash_sale_page'),

    path('backend/campaigns/', views.CampaignListView.as_view(), name='campaign_list'),
    path('backend/campaigns/add/', views.CampaignCreateView.as_view(), name='campaign_create'),
    path('backend/campaigns/<int:pk>/edit/', views.CampaignUpdateView.as_view(), name='campaign_update'),
    path('backend/campaigns/<int:pk>/delete/', views.CampaignDeleteView.as_view(), name='campaign_delete'),
    path('backend/campaigns/<int:pk>/toggle-status/', views.campaign_toggle_status, name='campaign_toggle_status'),

    path('collection/<slug:slug>/', views.CollectionDetailView.as_view(), name='collection_detail'),
    # path('collection/<slug:slug>/', views.CollectionDetailView.as_view(), name='collection_detail'),


    # Brand URLs
    path('backend/brands/', views.BrandListView.as_view(), name='brand_list'),
    path('backend/brands/add/', views.BrandCreateView.as_view(), name='brand_create'),
    path('backend/brands/<int:pk>/edit/', views.BrandUpdateView.as_view(), name='brand_update'),
    path('backend/brands/<int:pk>/delete/', views.BrandDeleteView.as_view(), name='brand_delete'),

    # Size & Color Attribute URLs
    path('backend/attributes/', views.SizeListView.as_view(), name='attribute_list'),
    path('backend/sizes/', views.SizeListView.as_view(), name='size_list'),
    path('backend/sizes/add/', views.SizeCreateView.as_view(), name='size_create'),
    path('backend/sizes/<int:pk>/edit/', views.SizeUpdateView.as_view(), name='size_update'),
    path('backend/sizes/<int:pk>/delete/', views.SizeDeleteView.as_view(), name='size_delete'),

    # Color URLs
    path('backend/colors/add/', views.ColorCreateView.as_view(), name='color_create'),
    path('backend/colors/<int:pk>/edit/', views.ColorUpdateView.as_view(), name='color_update'),
    path('backend/colors/<int:pk>/delete/', views.ColorDeleteView.as_view(), name='color_delete'),

    # Collection URLs
    path('backend/collections/', views.CollectionListView.as_view(), name='collection_list'),
    path('backend/collections/add/', views.CollectionCreateView.as_view(), name='collection_create'),
    path('backend/collections/<int:pk>/edit/', views.CollectionUpdateView.as_view(), name='collection_update'),
    path('backend/collections/<int:pk>/delete/', views.CollectionDeleteView.as_view(), name='collection_delete'),

    # Shipping Rate Plans (Catalog & Offers)
    path('backend/shipping-rates/', views.ShippingRatePlanListView.as_view(), name='shipping_rate_list'),

    # Keep product catch-all routes after static and backend routes.
    path('<str:slug>/<str:store_slug>/', views.ProductDetailView.as_view(), name='product_detail'),
    path('<str:slug>/', views.ProductDetailView.as_view(), name='product_detail'),
]
