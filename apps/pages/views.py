from django.views.generic import TemplateView

from apps.accounts.views import (
    VuxyVerticalLayoutMixin,
)
from web_project import TemplateLayout
from web_project.template_helpers.theme import TemplateHelper

"""
This file is a view controller for multiple pages as a module.
Here you can override the page view layout.
Refer to pages/urls.py file for more pages.
"""


from django.contrib.auth.mixins import LoginRequiredMixin

# আপনার প্রজেক্টের মিক্সিন ও লেআউট ইমপোর্ট করুন (যেমন: VuxyVerticalLayoutMixin)
# from apps.your_app.mixins import VuxyVerticalLayoutMixin
from web_project import TemplateHelper


class MiscPagesView(LoginRequiredMixin, VuxyVerticalLayoutMixin, TemplateView):
    template_name = 'pages_misc_under_maintenance.html'
    login_url = 'login'

    def get_context_data(self, **kwargs):
        context = TemplateLayout.init(self, super().get_context_data(**kwargs))

        # লেআউট ব্ল্যাংক না রেখে ভার্টিক্যাল লেআউট দিন যাতে সাইডবার শো করে
        context.update(
            {
                "layout_path": TemplateHelper.set_layout("layout_vertical.html", context), # অথবা আপনার প্রজেক্টের নির্দিষ্ট লেআউট
            }
        )

        return context
