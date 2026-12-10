Super Admin demo_superadmin B-I8p815i18huOi1b8e_HJVZGkukq!
Admin demo_admin aT25XI_Q_O+oCIhZQ+RBF80tta1bGi
BD Vendor demo_bd_vendor \_MJPZd2I9W8-jSIp7+AKRI-!Gghcw5
USA Vendor demo_usa_vendor V+E1GY_UOZj4L3rVf80IQ+TWz8kgmm
WMS demo_wms HdebhQ-14arUgtYuIQwfk9bTTG9-Ss
Customer demo_customer 2mSYMn+N_cz31R6ikwnUqalGEvs3Eg

{
"name": "Order Management",
"icon": "menu-icon tf-icons ti ti-shopping-cart",
"slug": "order_management",
"submenu": [
{
"url": "admin_order_list",
"name": "All Orders & Tracking",
"slug": "admin_order_list"
}
]
},

    {
      "name": "Page Management",
      "icon": "menu-icon tf-icons ti ti-file-text",
      "slug": "page_management",
      "submenu": [
        {
          "url": "page_list",
          "name": "All Pages",
          "slug": "page_list"
        },
        {
          "url": "page_create",
          "name": "Add Page",
          "slug": "page_create"
        },
        {
          "url": "menu_setup",
          "name": "Menu Setup",
          "slug": "menu_setup"
        },
        {
          "url": "slider_list",
          "name": "Slider",
          "slug": "slider_list"
        }
      ]
    },

    {
      "name": "E-commerce Management",
      "icon": "menu-icon tf-icons ti ti-file-text",
      "slug": "e-commerce_management",
      "submenu": [
        {
          "url": "product_list",
          "name": "All Products",
          "slug": "product_list"
        },
        {
          "url": "product_add",
          "name": "Add Product",
          "slug": "product_add"
        },
        {
          "url": "category_list",
          "name": "Category",
          "slug": "category_list"
        },
        {
          "url": "tag_list",
          "name": "Tags",
          "slug": "tag_list"
        },
        {
          "url": "collection_list",
          "name": "Collection",
          "slug": "collection_list"
        },
        {
          "url": "brand_list",
          "name": "Brand",
          "slug": "brand_list"
        },
        {
          "url": "size_list",
          "name": "Size & Color Attributes",
          "slug": "size_list"
        },
        {
          "url": "coupon_list",
          "name": "Coupons",
          "slug": "coupon_list"
        },
        {
          "url": "seller_delivery_settings",
          "name": "Delivery Settings",
          "icon": "menu-icon tf-icons ti ti-truck-delivery",
          "slug": "seller_delivery_settings"
        },
        {
          "url": "campaign_list",
          "name": "Campaigns & Mega Deals",
          "icon": "menu-icon tf-icons ti ti-flame",
          "slug": "campaign_list"
        }
      ]
    },

    {
      "name": "Subscription & Commission",
      "icon": "menu-icon tf-icons ti ti-crown",
      "slug": "subscription_commission",
      "submenu": [
        {
          "url": "admin_subscription_plans",
          "name": "Subscription Plans",
          "slug": "admin_subscription_plans"
        },
        {
          "url": "admin_seller_subscriptions",
          "name": "Seller Subscriptions",
          "slug": "admin_seller_subscriptions"
        },
        {
          "url": "admin_commission_settings",
          "name": "Commission Settings",
          "slug": "admin_commission_settings"
        },
        {
          "url": "admin_commission_report",
          "name": "Commission & Earnings",
          "slug": "admin_commission_report"
        }
      ]
    },

    {
      "name": "Settings and Configuration",
      "icon": "menu-icon tf-icons ti ti-settings",
      "slug": "settings",
      "submenu": [
        {
          "url": "update_site_settings",
          "name": "General Settings",
          "slug": "update_site_settings"
        },
        {
          "url": "attendance_settings",
          "name": "SMS Settings",
          "slug": "attendance_settings"
        }
      ]
    }

# Resellerusavsbd

# Resellerusavsbd

এই নিয়মটি এখনো পুরোপুরি করা নেই।

বর্তমানে checkout মোট হিসাব করে calculate_cart_totals থেকে। এখানে প্রতিটি seller-এর পণ্যের মধ্যে সর্বোচ্চ একটি delivery charge নেওয়া হচ্ছে—সবগুলো fee যোগ হচ্ছে না (লাইন 211)। Charge আসে পণ্যের BD-র ভেতরে/বাইরের delivery rate বা global settings থেকে (Product model)।

BD ও USA seller—দুই ধরনের country আলাদা করে চেনার field আছে (VendorStore.Country), কিন্তু checkout হিসাবের এই অংশে সেই অনুযায়ী আলাদা fee যোগ হচ্ছে না। ship delivery বা service charge-ও বর্তমান হিসাবের মধ্যে নেই।

কাজের পরিকল্পনা:

BD seller ও USA seller-এর জন্য আলাদা fee calculation করা।
BD seller-এর পণ্যে BD delivery + ship delivery + USA delivery + service charge যোগ করা।
USA seller-এর পণ্যে শুধু USA delivery + service charge যোগ করা।
Cart ও checkout-এর একই total calculation ব্যবহার করা এবং order-এ সঠিক মোট সংরক্ষণ করা।
fee-গুলো customer-কে আলাদা লাইনে দেখানো এবং হিসাব যাচাইয়ের test যোগ করা।
এখনো কোনো ফাইল পরিবর্তন করিনি। আপনি অনুমতি দিলে কাজ শুরু করব; আপনার fee-গুলোর নির্দিষ্ট rate ও কীভাবে সেট হবে—সেটাও তখন নিশ্চিত করে নেব।
