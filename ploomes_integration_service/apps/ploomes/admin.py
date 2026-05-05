from django.contrib import admin

from apps.ploomes.models import SyncRun, Tenant


@admin.register(Tenant)
class TenantAdmin(admin.ModelAdmin):
    list_display = ("slug", "name", "is_active", "updated_at")
    search_fields = ("slug", "name")


@admin.register(SyncRun)
class SyncRunAdmin(admin.ModelAdmin):
    list_display = ("id", "tenant", "resource", "status", "created_at", "finished_at")
    list_filter = ("resource", "status")
    search_fields = ("idempotency_key",)
