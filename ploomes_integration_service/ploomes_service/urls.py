"""URL configuration."""

from django.contrib import admin
from django.urls import include, path

from apps.ploomes.contrato_vencimento_views import ContratoVencimentoDashboardView
from apps.ploomes.dashboard_views import IntegrationDashboardView

urlpatterns = [
    path("", IntegrationDashboardView.as_view(), name="integration-dashboard"),
    path("contrato-vencimento/", ContratoVencimentoDashboardView.as_view(), name="contrato-vencimento-dashboard"),
    path("admin/", admin.site.urls),
    path("api/", include("apps.ploomes.urls")),
]
