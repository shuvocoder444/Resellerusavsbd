from django.urls import path

from apps.orders import views as order_views
from apps.products import views as product_views

from . import views
from .views import (
    FrontPagesView,
    MenuSetupView,
    PageCreateView,
    PageDetailView,
    PageListView,
    PageUpdateView,
    load_more_just_for_you,
    menu_reorder_view,
    page_delete_view,
)

urlpatterns = [
    # Top-level Campaign & Deals Routes
    path("campaign/<slug:slug>/", product_views.DealCampaignLandingView.as_view(), name="deal_campaign_detail"),
    path("campaign/<slug:slug>/deals/", product_views.DealCampaignDealsView.as_view(), name="deal_campaign_deals"),
    path("campaign/<slug:slug>/category/<slug:cat_slug>/", product_views.DealCampaignDealsView.as_view(), name="deal_campaign_category"),
    path("mega-deals/", product_views.MegaDealsRedirectView.as_view(), name="mega_deals_page"),
    path("flash-sale/", product_views.FlashSaleRedirectView.as_view(), name="flash_sale_page"),
    path("live/", views.DeshiDoorLiveView.as_view(), name="deshidoor_live"),
    path("todays-deals/", views.TodaysDealsView.as_view(), name="todays_deals"),
    path("become-a-seller/", views.BecomeSellerView.as_view(), name="become_seller"),
    path("become-bd-seller/", views.BecomeSellerView.as_view(seller_country="BD"), name="become_bd_seller"),
    path("become-usa-seller/", views.BecomeSellerView.as_view(seller_country="USA"), name="become_usa_seller"),
    path("shipping-rates-policies/", views.ShippingRatesPoliciesView.as_view(), name="shipping_rates_policies"),
    path("customer-service/", views.CustomerServiceView.as_view(), name="customer_service"),
    path("dashboard/admin/customer-service/", views.AdminCustomerServiceView.as_view(), name="admin_customer_service"),

    path(
        "",
        FrontPagesView.as_view(template_name="landing_page.html"),
        name="landing-page",
    ),
    path(
        "front/pricing/",
        FrontPagesView.as_view(template_name="pricing_page.html"),
        name="pricing-page",
    ),
    path(
        "front/payment/",
        FrontPagesView.as_view(template_name="payment_page.html"),
        name="payment-page",
    ),
    path(
        "front/checkout/",
        FrontPagesView.as_view(template_name="checkout_page.html"),
        name="checkout-page",
    ),
    path(
        "front/help_center/",
        FrontPagesView.as_view(template_name="help_center_landing.html"),
        name="help-center-landing",
    ),
    path(
        "front/help_center/article/",
        FrontPagesView.as_view(template_name="help_center_article.html"),
        name="help-center-article",
    ),
    path(
        "help-support/",
        views.PageDetailView.as_view(),
        {"slug": "help-support"},
        name="help-support",
    ),
    path(
        "delivery-options/",
        views.PageDetailView.as_view(),
        {"slug": "delivery-options"},
        name="delivery-options",
    ),
    path(
        "careers/",
        views.PageDetailView.as_view(),
        {"slug": "careers"},
        name="careers",
    ),
    path(
        "terms-conditions/",
        views.PageDetailView.as_view(),
        {"slug": "terms-conditions"},
        name="terms-conditions",
    ),
    path(
        "privacy-policy/",
        views.PageDetailView.as_view(),
        {"slug": "privacy-policy"},
        name="privacy-policy",
    ),
    path(
        "track-your-order/",
        order_views.PublicOrderTrackingLookupView.as_view(),
        name="track-your-order",
    ),
    path(
        "return-refund/",
        views.PageDetailView.as_view(),
        {"slug": "return-refund"},
        name="return-refund",
    ),

    path('sliders/', views.SliderListView.as_view(), name='slider_list'),
    path('sliders/create/', views.SliderCreateView.as_view(), name='slider_create'),
    path('sliders/edit/<int:pk>/', views.SliderUpdateView.as_view(), name='slider_edit'),
    path('sliders/delete/<int:pk>/', views.SliderDeleteView.as_view(), name='slider_delete'),

    path('pages/', PageListView.as_view(), name='page_list'),
    path('menu-setup/', MenuSetupView.as_view(), name='menu_setup'),
    path('menu/remove/', views.remove_from_menu_view, name='remove_from_menu'),
    path('menu-setup/reorder/', menu_reorder_view, name='menu_reorder'),
    path('pages/create/', PageCreateView.as_view(), name='page_create'),
    path('pages/update/<slug:slug>/', PageUpdateView.as_view(), name='page_update'),
    path('pages/delete/<slug:slug>/', page_delete_view, name='page_delete'),
    path('page/deshdoor-live/', views.DeshiDoorLiveView.as_view(), name='page_deshidoor_live'),
    path('page/customer-service/', views.CustomerServiceView.as_view(), name='page_customer_service'),
    path('page/todays-deals/', views.TodaysDealsView.as_view(), name='page_todays_deals'),
    path('page/become-bd-seller/', views.BecomeSellerView.as_view(seller_country='BD'), name='page_become_bd_seller'),
    path('page/become-usa-seller/', views.BecomeSellerView.as_view(seller_country='USA'), name='page_become_usa_seller'),
    path('page/track-your-order/', order_views.PublicOrderTrackingLookupView.as_view(), name='page_track_your_order'),
    path('page/shipping-rates-policies/', views.ShippingRatesPoliciesView.as_view(), name='page_shipping_rates_policies'),
    path('page/<slug:slug>/', PageDetailView.as_view(), name='page_detail'),
    path('ajax/load-more-products/', load_more_just_for_you, name='load_more_products'),
]
