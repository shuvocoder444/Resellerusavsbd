from django.urls import path

from .views import (InboundActionView, TransferActionView, TransferManifestView,
                    VendorInboundView, WMSDashboardView)

urlpatterns = [
    path('', WMSDashboardView.as_view(), name='wms_dashboard'),
    path('inbound/', VendorInboundView.as_view(), name='vendor_inbound'),
    path('inbound/<int:pk>/action/', InboundActionView.as_view(), name='wms_inbound_action'),
    path('transfers/<int:pk>/action/', TransferActionView.as_view(), name='wms_transfer_action'),
    path('transfers/<int:pk>/manifest/', TransferManifestView.as_view(), name='wms_transfer_manifest'),
]
