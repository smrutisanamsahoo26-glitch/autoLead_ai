"""Tenant resolution helpers for service layers and API views."""

import uuid

from rest_framework.exceptions import PermissionDenied, ValidationError

from accounts.models import User, UserRole
from dealerships.models import Dealership


def resolve_dealership_for_write(
    user: User, requested_dealership_id: uuid.UUID | None = None
) -> Dealership:
    """Resolve the target Dealership without trusting unauthorized client dealership_ids."""
    if user.role == UserRole.SUPER_ADMIN:
        target_id = requested_dealership_id or user.dealership_id
        if target_id is None:
            raise ValidationError(
                {"dealership_id": "dealership_id is required for SUPER_ADMIN writes."}
            )
        dealership = Dealership.objects.filter(id=target_id, is_active=True).first()
        if dealership is None:
            raise ValidationError({"dealership_id": "Dealership not found or inactive."})
        return dealership

    if user.dealership_id is None:
        raise PermissionDenied("Authenticated user has no assigned dealership.")

    if requested_dealership_id is not None and requested_dealership_id != user.dealership_id:
        raise PermissionDenied("Cannot create or modify records for another dealership.")

    dealership = Dealership.objects.filter(id=user.dealership_id, is_active=True).first()
    if dealership is None:
        raise PermissionDenied("Assigned dealership is inactive or missing.")
    return dealership
