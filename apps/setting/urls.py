from django.urls import path

from . import views

urlpatterns = [
    # ক্রিয়েট এবং আপডেট দুটিই এই একটা সিঙ্গেল ইউআরএল দিয়েই হবে (ক্লাস-বেজড ভিউয়ের জন্য .as_view() যুক্ত করা হয়েছে)
    path('settings/attendance/', views.AttendanceSettingView.as_view(), name='attendance_settings'),
    path('settings/update/', views.UpdateSiteSettingsView.as_view(), name='update_site_settings'),
    path('mail-api/', views.EmailOTPSettingsView.as_view(), name='email_otp_settings_mail_api'),
    path('email-otp/', views.EmailOTPSettingsView.as_view(), name='email_otp_settings'),
    path('stripe-payment/', views.StripeSettingsView.as_view(), name='stripe_settings'),

    path('settings/', views.InstituteSettingsView.as_view(), name='institute_settings'),
    path('sms-history/delete/', views.SMSLogDeleteView.as_view(), name='delete_sms_logs'),
    path('sms-history/', views.SMSHistoryListView.as_view(), name='sms_history'),

    path('send-direct-sms/', views.SendDirectSMSView.as_view(), name='send_direct_sms'),
]
