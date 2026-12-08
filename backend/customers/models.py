"""Customer models."""

from django.db import models

from config.models import TenantScopedModel


class PreferredLanguage(models.TextChoices):
    ENGLISH = "en", "English"
    HINDI = "hi", "Hindi"
    HINGLISH = "hinglish", "Hinglish"
    OTHER = "other", "Other"


class Customer(TenantScopedModel):
    """Prospective or existing dealership customer."""

    full_name = models.CharField(max_length=255)
    phone = models.CharField(max_length=32)
    email = models.EmailField(blank=True, default="")
    preferred_language = models.CharField(
        max_length=16,
        choices=PreferredLanguage.choices,
        default=PreferredLanguage.ENGLISH,
    )
    city = models.CharField(max_length=120, blank=True, default="")
    opted_out = models.BooleanField(default=False, db_index=True)
    opted_out_at = models.DateTimeField(null=True, blank=True)
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "customers"
        constraints = [
            models.UniqueConstraint(
                fields=["dealership", "phone"],
                name="uq_customer_dealership_phone",
            ),
        ]
        indexes = [
            models.Index(fields=["dealership", "created_at"]),
        ]

    def __str__(self) -> str:
        return f"{self.full_name} ({self.dealership_id})"
