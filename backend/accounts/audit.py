"""Audit logging helpers for sensitive authentication and RBAC events."""

from typing import Any

from accounts.models import User
from audit.models import AuditLog
from config.logging import get_trace_id


def record_audit_event(
    *,
    action: str,
    resource_type: str,
    resource_id: str = "",
    actor_user: User | None = None,
    dealership_id: Any = None,
    metadata: dict[str, Any] | None = None,
) -> AuditLog:
    """Persist an immutable AuditLog entry without storing secrets or passwords."""
    resolved_dealership_id = dealership_id
    if resolved_dealership_id is None and actor_user is not None:
        resolved_dealership_id = actor_user.dealership_id

    return AuditLog.objects.create(
        dealership_id=resolved_dealership_id,
        actor_user=actor_user,
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id) if resource_id else "",
        trace_id=get_trace_id(),
        metadata=metadata or {},
    )
