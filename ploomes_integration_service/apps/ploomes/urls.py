from django.urls import path

from apps.ploomes.contacts_conversys_views import (
    ContactsConversysRunView,
    ContactsConversysSnapshotView,
    ContactsConversysStatusView,
)
from apps.ploomes.fields_conversys_views import (
    FieldsConversysRunView,
    FieldsConversysSnapshotView,
    FieldsConversysStatusView,
)
from apps.ploomes.contrato_vencimento_views import ContratoVencimentoRunView, ContratoVencimentoSnapshotView
from apps.ploomes.dashboard_views import SyncRunsJsonView
from apps.ploomes.views import (
    IntegracaoActiveView,
    PrimeiraIntegracaoStartView,
    PrimeiraIntegracaoStatusView,
    SyncContactsView,
    SyncDealsView,
    SyncFullView,
)

urlpatterns = [
    path(
        "contacts-conversys/snapshot/",
        ContactsConversysSnapshotView.as_view(),
        name="contacts-conversys-snapshot",
    ),
    path("contacts-conversys/run/", ContactsConversysRunView.as_view(), name="contacts-conversys-run"),
    path(
        "fields-conversys/snapshot/",
        FieldsConversysSnapshotView.as_view(),
        name="fields-conversys-snapshot",
    ),
    path("fields-conversys/run/", FieldsConversysRunView.as_view(), name="fields-conversys-run"),
    path("fields-conversys/status/", FieldsConversysStatusView.as_view(), name="fields-conversys-status"),
    path(
        "contacts-conversys/status/",
        ContactsConversysStatusView.as_view(),
        name="contacts-conversys-status",
    ),
    path("contrato-vencimento/snapshot/", ContratoVencimentoSnapshotView.as_view(), name="contrato-vencimento-snapshot"),
    path("contrato-vencimento/run/", ContratoVencimentoRunView.as_view(), name="contrato-vencimento-run"),
    path("integration/runs/", SyncRunsJsonView.as_view(), name="integration-runs"),
    path("integracao/primeira/", PrimeiraIntegracaoStartView.as_view(), name="primeira-integracao-start"),
    path(
        "integracao/primeira/status/",
        PrimeiraIntegracaoStatusView.as_view(),
        name="primeira-integracao-status",
    ),
    path("integracao/active/", IntegracaoActiveView.as_view(), name="integracao-active"),
    path("sync/deals/", SyncDealsView.as_view(), name="sync-deals"),
    path("sync/contacts/", SyncContactsView.as_view(), name="sync-contacts"),
    path("sync/full/", SyncFullView.as_view(), name="sync-full"),
]
