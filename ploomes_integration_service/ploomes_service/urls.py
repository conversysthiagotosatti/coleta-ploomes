"""URL configuration."""

from django.contrib import admin
from django.urls import include, path

from apps.ploomes.contacts_conversys_views import ContactsConversysDashboardView
from apps.ploomes.fields_conversys_views import FieldsConversysDashboardView
from apps.ploomes.contrato_vencimento_views import ContratoVencimentoDashboardView
from apps.ploomes.dashboard_views import IntegrationDashboardView

urlpatterns = [
    path("", IntegrationDashboardView.as_view(), name="integration-dashboard"),
    path("contatos-conversys/", ContactsConversysDashboardView.as_view(), name="contacts-conversys-dashboard"),
    path("fields-conversys/", FieldsConversysDashboardView.as_view(), name="fields-conversys-dashboard"),
    path("contrato-vencimento/", ContratoVencimentoDashboardView.as_view(), name="contrato-vencimento-dashboard"),
    path("admin/", admin.site.urls),
    path("api/", include("apps.ploomes.urls")),
]
