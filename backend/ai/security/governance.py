"""Persistence helpers for AutoGuard SecurityEvents and AIGovernanceRecords."""

from decimal import Decimal
from typing import Any

from ai.security.pii import detect_and_mask_pii
from audit.models import AIGovernanceRecord, SecurityEvent


def record_security_event(
    *,
    dealership_id: str | None,
    conversation_id: str | None,
    agent_run_id: str | None,
    event_type: str,
    severity: str,
    risk_score: float,
    blocked: bool,
    raw_excerpt: str,
    matched_rules: list[str],
    trace_id: str = "",
    metadata: dict[str, Any] | None = None,
) -> SecurityEvent:
    """Persist a SecurityEvent with all PII/secrets masked."""
    masked_excerpt, _ = detect_and_mask_pii(raw_excerpt[:300])
    return SecurityEvent.objects.create(
        dealership_id=dealership_id,
        conversation_id=conversation_id,
        agent_run_id=agent_run_id,
        event_type=event_type,
        severity=severity,
        risk_score=Decimal(str(round(risk_score, 3))),
        blocked=blocked,
        redacted_excerpt=masked_excerpt,
        matched_rules=matched_rules,
        trace_id=trace_id,
        metadata=metadata or {},
    )


def record_governance_record(
    *,
    dealership_id: str,
    agent_run_id: str,
    model_calls: list[dict[str, Any]],
    prompt_version: str,
    ai_decision: dict[str, Any],
    validation_result: dict[str, Any],
    human_intervention: bool,
    final_action: str,
    audit_event_ids: list[str] | None = None,
) -> AIGovernanceRecord:
    """Persist an AIGovernanceRecord for end-to-end AI accountability."""
    primary_call = model_calls[-1] if model_calls else {}
    return AIGovernanceRecord.objects.create(
        dealership_id=dealership_id,
        agent_run_id=agent_run_id,
        model_provider=str(primary_call.get("provider", "")),
        model_name=str(primary_call.get("model_name", "")),
        prompt_version=prompt_version,
        ai_decision=ai_decision,
        validation_result=validation_result,
        human_intervention=human_intervention,
        final_action=final_action,
        audit_event_ids=audit_event_ids or [],
    )
