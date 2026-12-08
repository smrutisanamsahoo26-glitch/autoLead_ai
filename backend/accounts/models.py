"""User account and role-based access models."""

import uuid

from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models


class UserRole(models.TextChoices):
    SUPER_ADMIN = "SUPER_ADMIN", "Super Admin"
    DEALERSHIP_ADMIN = "DEALERSHIP_ADMIN", "Dealership Admin"
    SALES_MANAGER = "SALES_MANAGER", "Sales Manager"
    SALES_AGENT = "SALES_AGENT", "Sales Agent"
    AI_OPERATOR = "AI_OPERATOR", "AI Operator"


class UserManager(BaseUserManager["User"]):
    """Custom manager for email-based User authentication."""

    def create_user(
        self, email: str, password: str | None = None, **extra_fields: object
    ) -> "User":
        if not email:
            raise ValueError("Email address is required.")
        normalized_email = self.normalize_email(email)
        user = self.model(email=normalized_email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(
        self, email: str, password: str | None = None, **extra_fields: object
    ) -> "User":
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("role", UserRole.SUPER_ADMIN)
        return self.create_user(email=email, password=password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    """Custom user model scoped to a dealership tenant (nullable for platform admins)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    dealership = models.ForeignKey(
        "dealerships.Dealership",
        on_delete=models.PROTECT,
        related_name="users",
        null=True,
        blank=True,
    )
    email = models.EmailField(unique=True)
    full_name = models.CharField(max_length=255)
    role = models.CharField(
        max_length=24,
        choices=UserRole.choices,
        default=UserRole.SALES_AGENT,
        db_index=True,
    )
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["full_name"]

    class Meta:
        db_table = "users"
        indexes = [
            models.Index(fields=["dealership", "role", "is_active"]),
        ]

    def __str__(self) -> str:
        return f"{self.email} ({self.role})"
