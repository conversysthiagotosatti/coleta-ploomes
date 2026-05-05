"""Modelos para multi-tenant, idempotência e observabilidade de sync."""

from __future__ import annotations

from django.db import models


class Tenant(models.Model):
    slug = models.SlugField(unique=True, db_index=True)
    name = models.CharField(max_length=200, blank=True)
    ploomes_user_key = models.CharField(max_length=512)
    api_base_url = models.URLField(blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["slug"]

    def __str__(self) -> str:
        return self.slug


class SyncRun(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "pending"
        RUNNING = "running", "running"
        SUCCESS = "success", "success"
        FAILED = "failed", "failed"

    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name="sync_runs")
    resource = models.CharField(max_length=64, db_index=True)
    idempotency_key = models.CharField(max_length=128, db_index=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)
    stats = models.JSONField(default=dict)
    error_message = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "resource", "idempotency_key"],
                name="uniq_syncrun_tenant_resource_idempotency",
            ),
        ]
        indexes = [
            models.Index(fields=["tenant", "resource", "-created_at"]),
        ]

    def __str__(self) -> str:
        return f"{self.tenant.slug}:{self.resource}:{self.idempotency_key}"
