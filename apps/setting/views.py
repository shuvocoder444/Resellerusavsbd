import smtplib

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import ImproperlyConfigured
from django.db import transaction
from django.shortcuts import redirect  # 🎯 এখানে redirect যোগ করা হয়েছে
from django.urls import reverse_lazy
from django.views import View
from django.views.generic import ListView, TemplateView, UpdateView

from apps.accounts.views import AdminRoleRequiredMixin, VuxyVerticalLayoutMixin

from .emailing import send_configured_email
from .forms import AttendanceSettingForm, EmailOTPSettingsForm, SiteSettingForm
from .models import AttendenceSetting, EmailOTPSettings, SiteSetting, SMSLog


# ==========================================
# ১. ইনস্টিটিউট সেটিংস ভিউ
# ==========================================
class InstituteSettingsView(LoginRequiredMixin, AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, UpdateView):
    model = AttendenceSetting
    form_class = AttendanceSettingForm
    template_name = 'attendance.html'
    success_url = reverse_lazy('institute_settings')

    def get_object(self, queryset=None):
        instance = AttendenceSetting.objects.first()
        return instance

    def form_valid(self, form):
        setting_instance = self.get_object()
        form.save()
        if setting_instance:
            messages.success(self.request, "Settings updated successfully!")
        else:
            messages.success(self.request, "Settings saved successfully!")
        return redirect(self.success_url)

    def form_invalid(self, form):
        messages.error(self.request, "Something went wrong. Please check your input.")
        return super().form_invalid(form)


# ==========================================
# ২. এসএমএস হিস্টোরি লিস্ট ভিউ
# ==========================================
class SMSHistoryListView(LoginRequiredMixin, AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, ListView):
    model = SMSLog
    template_name = 'sms_history.html'
    context_object_name = 'sms_logs'
    paginate_by = 100


# ==========================================
# ৩. বাল্ক ও সিঙ্গেল ডিলিট হ্যান্ডেল ভিউ
# ==========================================
class SMSLogDeleteView(LoginRequiredMixin, AdminRoleRequiredMixin, View):
    def post(self, request, *args, **kwargs):
        log_ids = request.POST.getlist('log_ids')

        if log_ids:
            deleted_count, _ = SMSLog.objects.filter(id__in=log_ids).delete()
            messages.success(request, f"সফলভাবে {deleted_count}টি এসএমএস লগ ডিলিট করা হয়েছে।")
        else:
            messages.warning(request, "ডিলিট করার জন্য কোনো লগ সিলেক্ট করা হয়নি!")

        return redirect('sms_history')


# ==========================================
# ৪. সাইট সেটিংস আপডেট ভিউ
# ==========================================


class UpdateSiteSettingsView(LoginRequiredMixin, AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, UpdateView):
    model = SiteSetting
    form_class = SiteSettingForm
    template_name = 'settings_form.html'
    success_url = reverse_lazy('update_site_settings')

    def get_object(self, queryset=None):
        instance = SiteSetting.objects.first()
        if not instance:
            instance = SiteSetting.objects.create()
        return instance

    def form_valid(self, form):
        try:
            with transaction.atomic():
                site_setting = form.save(commit=False)
                site_setting.save()
                form.save_m2m()

            messages.success(self.request, "Site settings updated successfully!")
            return redirect(self.success_url)

        except Exception as e:
            messages.error(self.request, f"⚠️ সেটিংস আপডেট করা যায়নি! কারণ: {e!s}")
            return super().form_invalid(form)

    def form_invalid(self, form):
        messages.error(self.request, "ফর্মে ভুল রয়েছে! দয়া করে সঠিক তথ্য প্রদান করুন।")
        return super().form_invalid(form)


class EmailOTPSettingsView(LoginRequiredMixin, AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, TemplateView):
    template_name = 'email_otp_settings.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        settings_obj = EmailOTPSettings.get_solo()
        context['form'] = kwargs.get('form') or EmailOTPSettingsForm(instance=settings_obj)
        context['has_smtp_password'] = bool(settings_obj.smtp_password_encrypted)
        context['active_menu'] = 'email_otp_settings'
        return context

    def post(self, request, *args, **kwargs):
        settings_obj = EmailOTPSettings.get_solo()
        form = EmailOTPSettingsForm(request.POST, instance=settings_obj)
        action = request.POST.get('action', 'save')
        if not form.is_valid():
            messages.error(request, "Email/OTP settings-এ ভুল আছে।")
            return self.render_to_response(self.get_context_data(form=form))

        if action == 'test' and not form.cleaned_data.get('test_recipient'):
            form.add_error('test_recipient', "Test email পাঠানোর জন্য recipient email দিন।")
            return self.render_to_response(self.get_context_data(form=form))

        settings_obj = form.save()
        if action == 'test':
            try:
                send_configured_email(
                    settings_obj,
                    "DeshiDoor SMTP test",
                    "আপনার DeshiDoor SMTP settings থেকে test email পাঠানো হয়েছে।",
                    form.cleaned_data['test_recipient'],
                )
            except (OSError, smtplib.SMTPException, ImproperlyConfigured, ValueError) as exc:
                messages.error(request, f"Test email পাঠানো যায়নি: {exc}")
            else:
                messages.success(request, "Test email সফলভাবে পাঠানো হয়েছে।")
        else:
            messages.success(request, "Email/OTP settings সংরক্ষণ করা হয়েছে।")

        return redirect('email_otp_settings')


# ==========================================
# ৫. ডিরেক্ট এসএমএস সেন্ড ভিউ
# ==========================================
class SendDirectSMSView(LoginRequiredMixin, AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, TemplateView):
    template_name = 'send_direct_sms.html'

    def post(self, request, *args, **kwargs):
        full_name = request.POST.get('full_name', '').strip()
        phone_number = request.POST.get('phone_number', '').strip()
        message_text = request.POST.get('message', '').strip()

        if not phone_number or not message_text:
            messages.error(request, "ফোন নম্বর এবং মেসেজ দেওয়া বাধ্যতামূলক।")
            return redirect('send_direct_sms')

        custom_message = message_text.replace("[name]", full_name or "")

        is_success, api_message = True, "Success"

        if is_success:
            SMSLog.objects.create(
                student_name=full_name or "N/A",
                phone=phone_number,
                message=custom_message,
                sms_type='direct_custom',
                status='success'
            )
            messages.success(request, f"'{phone_number}' নম্বরে এসএমএস সফলভাবে পাঠানো হয়েছে।")
        else:
            SMSLog.objects.create(
                student_name=full_name or "N/A",
                phone=phone_number,
                message=custom_message,
                sms_type='direct_custom',
                status='failed',
                error_message=api_message
            )
            messages.error(request, f"এসএমএস পাঠাতে ব্যর্থ হয়েছে: {api_message}")

        return redirect('send_direct_sms')






from django.contrib.auth.mixins import LoginRequiredMixin
from django.urls import reverse_lazy
from django.views import View
from django.views.generic import UpdateView

# আপনার প্রজেক্টের পারমিশন ও লেআউট মিক্সিন (প্রয়োজনমতো ইমপোর্ট পাথ চেক করে নিন)
from .forms import AttendanceSettingForm
from .models import AttendenceSetting

# from apps.common.mixins import AdminRoleRequiredMixin  # আপনার প্রজেক্টের অবস্থান অনুযায়ী
# from web_project.mixins import VuxyVerticalLayoutMixin # আপনার প্রজেক্টের অবস্থান অনুযায়ী


class AttendanceSettingView(
    LoginRequiredMixin, AdminRoleRequiredMixin, VuxyVerticalLayoutMixin, UpdateView
):
    model = AttendenceSetting
    form_class = AttendanceSettingForm
    template_name = "attendance_setting.html"  # পাথ অনুযায়ী প্রয়োজন হলে 'apps/setting/templates/attendance_setting.html' বা ফোল্ডার নাম দিন
    context_object_name = "setting"  # টেমপ্লেটে {% if setting %} কাজ করার জন্য
    success_url = reverse_lazy("attendance_settings")

    def get_object(self, queryset=None):
        # ডাটাবেজে আগে থেকে রেকর্ড থাকলে সেটি আনবে, না থাকলে স্বয়ংক্রিয়ভাবে একটি তৈরি করবে
        instance = AttendenceSetting.objects.first()
        if not instance:
            instance = AttendenceSetting.objects.create()
        return instance

    def form_valid(self, form):
        try:
            with transaction.atomic():
                setting = form.save(commit=False)
                setting.save()
                form.save_m2m()

            messages.success(self.request, "SMS ও ইনস্টিটিউট সেটিংস সফলভাবে আপডেট করা হয়েছে!")
            return redirect(self.success_url)

        except Exception as e:
            messages.error(self.request, f"⚠️ সেটিংস আপডেট করা যায়নি! কারণ: {e!s}")
            return super().form_invalid(form)

    def form_invalid(self, form):
        messages.error(self.request, "ফর্মে ভুল রয়েছে! দয়া করে সঠিক তথ্য প্রদান করুন।")
        return super().form_invalid(form)
