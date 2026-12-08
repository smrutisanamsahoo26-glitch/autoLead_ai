"""DealerCopilot business intelligence models."""

from django.conf import settings
from django.db import models

from config.models import TenantScopedModel


class CopilotQueryLog(TenantScopedModel):
    """Audit and history log for DealerCopilot natural-language analytics queries."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="copilot_queries",
        null=True,
        blank=True,
    )
    question = models.TextField()
    path_used = models.CharField(max_length=32, db_index=True)
    tool_or_query_name = models.CharField(max_length=120, blank=True, default="")
    generated_sql = models.TextField(blank=True, default="")
    answer = models.TextField()
    data_used = models.JSONField(default=dict, blank=True)
    date_range = models.JSONField(default=dict, blank=True)
    query_metadata = models.JSONField(default=dict, blank=True)
    limitations = models.TextField(blank=True, default="")
    chart_data = models.JSONField(default=list, blank=True)

    class Meta:
        db_table = "copilot_query_logs"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["dealership", "-created_at"]),
        ]

    def __str__(self) -> str:
        return f"CopilotQueryLog {self.id} ({self.path_used})"
