from django.urls import path

from .views import WMSDashboardView

urlpatterns = [
    path('', WMSDashboardView.as_view(), name='wms_dashboard'),
]
