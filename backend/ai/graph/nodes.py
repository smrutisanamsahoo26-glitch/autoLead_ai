"""13 workflow nodes for the AutoLead LangGraph sales agent."""

from decimal import Decimal
import json
import logging
import re
import time
from typing import Any

from django.db import transaction
from django.utils import timezone
from langgraph.types import interrupt
from pydantic import ValidationError

from agents.models import (
    AgentRun,
    AgentRunStatus,
    HumanReview,
    HumanReviewStatus,
    ModelCall,
)
from ai.providers.base import ProviderError
from ai.schemas.agent import (
    AgentGraphState,
    IntentClass,
    IntentClassificationOutput,
    LanguageDetectionOutput,
    LeadExtractionOutput,
)
from ai.schemas.common import LLMRequest, TaskCategory
from ai.security.governance import record_governance_record, record_security_event
from ai.security.input_guard import (
    sanitize_retrieved_document,
    screen_customer_input,
    wrap_untrusted_content,
)
from ai.security.output_guard import validate_generated_output
from ai.services.llm_service import ModelIntelligenceService
from audit.models import AuditLog
from conversations.models import (
    Conversation,
    ConversationMode,
    Message,
    MessageSenderType,
    MessageStatus,
)
from customers.models import Customer
from inventory.models import InventoryVehicle, VehicleStatus
from leads.models import Lead, LeadEvent, LeadEventType
from monitoring.metrics import (
    GUARDRAIL_BLOCKS_TOTAL,
    HUMAN_HANDOVERS_TOTAL,
    SCHEMA_VALIDATION_FAILURES_TOTAL,
)

logger = logging.getLogger("autolead.ai.agent")

DISCOUNT_REQUEST_RE = re.compile(
    r"(?i)\b(?:discount|off|concession|kam\s*karo|chhoot|free\s+accessories|deal\s+price)\b"
)
HINGLISH_MARKERS = re.compile(
    r"(?i)\b(?:mujhe|chahiye|kitna|kitne|gaadi|car|lakh|milega|bhai|aap|kya|hai|ke\s+andar|test\s*drive)\b"
)
DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")


def _append_trace(state: AgentGraphState, node_name: str) -> list[str]:
    return [*state.get("node_trace", []), node_name]


def _record_call(
    state: AgentGraphState,
    *,
    task_type: str,
    provider: str,
    model_name: str,
    prompt_tokens: int,
    completion_tokens: int,
    estimated_cost_usd: Decimal,
    latency_ms: int,
    status: str = "success",
) -> list[dict[str, Any]]:
    return [
        *state.get("model_calls", []),
        {
            "task_type": task_type,
            "provider": provider,
            "model_name": model_name,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "estimated_cost_usd": str(estimated_cost_usd),
            "latency_ms": latency_ms,
            "status": status,
        },
    ]


class AutoLeadAgentNodes:
    """Container binding ModelIntelligenceService to the 13 LangGraph workflow nodes."""

    def __init__(self, llm_service: ModelIntelligenceService) -> None:
        self.llm = llm_service

    def normalize_message(self, state: AgentGraphState) -> dict[str, Any]:
        raw = state.get("raw_message", "")
        cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", raw)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        return {
            "normalized_message": cleaned,
            "extraction_retries": state.get("extraction_retries", 0),
            "response_retries": state.get("response_retries", 0),
            "model_calls": state.get("model_calls", []),
            "business_flags": state.get("business_flags", []),
            "node_trace": _append_trace(state, "normalize_message"),
        }

    def detect_language(self, state: AgentGraphState) -> dict[str, Any]:
        text = state.get("normalized_message", "")
        calls = state.get("model_calls", [])
        detected = "en"

        if DEVANAGARI_RE.search(text):
            detected = "hi"
        elif HINGLISH_MARKERS.search(text):
            detected = "hinglish"
        else:
            try:
                resp, _ = self.llm.execute_structured(
                    LLMRequest(
                        prompt=f"Detect language (en, hi, hinglish) for: {text}",
                        system_prompt="Classify language as en, hi, or hinglish.",
                        task_category=TaskCategory.LANGUAGE_DETECTION,
                    ),
                    LanguageDetectionOutput,
                )
                if resp.structured_output:
                    detected = str(resp.structured_output.get("language", "en"))
                calls = _record_call(
                    state,
                    task_type=TaskCategory.LANGUAGE_DETECTION,
                    provider=resp.provider,
                    model_name=resp.model,
                    prompt_tokens=resp.input_tokens,
                    completion_tokens=resp.output_tokens,
                    estimated_cost_usd=resp.estimated_cost_usd,
                    latency_ms=resp.latency_ms,
                )
            except ProviderError:
                detected = "en"

        return {
            "detected_language": detected,
            "model_calls": calls,
            "node_trace": _append_trace(state, "detect_language"),
        }

    def load_conversation(self, state: AgentGraphState) -> dict[str, Any]:
        conv_id = state["conversation_id"]
        dealership_id = state["dealership_id"]

        messages = list(
            Message.objects.filter(conversation_id=conv_id, dealership_id=dealership_id)
            .order_by("-created_at")[:20]
        )
        messages.reverse()

        summary = ""
        if len(messages) > 8:
            older = messages[:-8]
            summary = " | ".join(f"{m.sender_type}: {m.content[:80]}" for m in older)
            recent = messages[-8:]
        else:
            recent = messages

        history_turns = [{"role": m.sender_type, "content": m.content} for m in recent]

        lead = (
            Lead.objects.filter(conversation_id=conv_id, dealership_id=dealership_id)
            .order_by("-updated_at")
            .first()
        )
        existing_lead: dict[str, Any] = {}
        if lead is not None:
            existing_lead = {
                "customer_name": lead.customer.full_name,
                "budget_min": float(lead.budget_min) if lead.budget_min is not None else None,
                "budget_max": float(lead.budget_max) if lead.budget_max is not None else None,
                "vehicle_type": lead.preferred_body_type or None,
                "preferred_model": lead.preferred_models[0] if lead.preferred_models else None,
                "fuel_type": lead.preferred_fuel_type or None,
                "timeline": lead.timeline or None,
                "intent": lead.intent_label or IntentClass.GENERAL_QUERY,
                **(lead.requirements_metadata or {}),
            }

        return {
            "history_turns": history_turns,
            "history_summary": summary,
            "existing_lead_data": existing_lead,
            "node_trace": _append_trace(state, "load_conversation"),
        }

    def security_screening(self, state: AgentGraphState) -> dict[str, Any]:
        text = state.get("normalized_message", "")
        screening = screen_customer_input(text)

        if screening.blocked or screening.detected_pii:
            record_security_event(
                dealership_id=state.get("dealership_id"),
                conversation_id=state.get("conversation_id"),
                agent_run_id=state.get("agent_run_id"),
                event_type="prompt_injection" if screening.blocked else "pii_detected_in_input",
                severity=screening.severity,
                risk_score=screening.risk_score,
                blocked=screening.blocked,
                raw_excerpt=text,
                matched_rules=screening.matched_rules,
                trace_id=state.get("trace_id", ""),
                metadata={"detected_pii": screening.detected_pii},
            )

        updates: dict[str, Any] = {
            "security_blocked": screening.blocked,
            "security_reason": ",".join(screening.matched_rules),
            "node_trace": _append_trace(state, "security_screening"),
        }
        if screening.blocked:
            GUARDRAIL_BLOCKS_TOTAL.labels(event_type="prompt_injection").inc()
            updates["final_response"] = (
                "I can only assist with verified dealership vehicle inquiries, pricing, and test drives."
            )
            updates["conversation_mode"] = ConversationMode.AI_ACTIVE
        return updates

    def classify_intent(self, state: AgentGraphState) -> dict[str, Any]:
        text = state.get("normalized_message", "")
        calls = state.get("model_calls", [])
        intent = IntentClass.GENERAL_QUERY.value
        confidence = 0.6
        buying_score = 0.3

        try:
            resp, _ = self.llm.execute_structured(
                LLMRequest(
                    prompt=(
                        f"Language: {state.get('detected_language', 'en')}\n"
                        f"History summary: {state.get('history_summary', '')}\n"
                        f"Customer message: {text}"
                    ),
                    system_prompt=(
                        "Classify customer intent into one of: HOT_BUYING, WARM_BUYING, "
                        "COLD_BUYING, SERVICE_REQUEST, COMPLAINT, GENERAL_QUERY, IRRELEVANT."
                    ),
                    task_category=TaskCategory.INTENT_CLASSIFICATION,
                ),
                IntentClassificationOutput,
            )
            if resp.structured_output:
                intent = str(resp.structured_output.get("intent", IntentClass.GENERAL_QUERY))
                confidence = float(resp.structured_output.get("confidence", 0.75))
                buying_score = float(resp.structured_output.get("buying_intent_score", 0.5))
            calls = _record_call(
                state,
                task_type=TaskCategory.INTENT_CLASSIFICATION,
                provider=resp.provider,
                model_name=resp.model,
                prompt_tokens=resp.input_tokens,
                completion_tokens=resp.output_tokens,
                estimated_cost_usd=resp.estimated_cost_usd,
                latency_ms=resp.latency_ms,
            )
        except ProviderError:
            flags = [*state.get("business_flags", []), "intent_fallback_used"]
            return {
                "intent": intent,
                "intent_confidence": confidence,
                "buying_intent_score": buying_score,
                "business_flags": flags,
                "node_trace": _append_trace(state, "classify_intent"),
            }

        return {
            "intent": intent,
            "intent_confidence": confidence,
            "buying_intent_score": buying_score,
            "model_calls": calls,
            "node_trace": _append_trace(state, "classify_intent"),
        }

    def extract_lead(self, state: AgentGraphState) -> dict[str, Any]:
        text = state.get("normalized_message", "")
        existing = state.get("existing_lead_data", {})
        calls = state.get("model_calls", [])
        extracted: dict[str, Any] = {}

        try:
            resp, _ = self.llm.execute_structured(
                LLMRequest(
                    prompt=(
                        f"Existing confirmed lead: {json.dumps(existing)}\n"
                        f"Recent history: {json.dumps(state.get('history_turns', [])[-4:])}\n"
                        f"Latest customer message ({state.get('detected_language', 'en')}): {text}"
                    ),
                    system_prompt=(
                        "Extract structured dealership lead fields. Do not overwrite confirmed "
                        "fields unless the customer explicitly changes them."
                    ),
                    task_category=TaskCategory.LEAD_EXTRACTION,
                ),
                LeadExtractionOutput,
            )
            raw_extracted = dict(resp.structured_output or {})
            calls = _record_call(
                state,
                task_type=TaskCategory.LEAD_EXTRACTION,
                provider=resp.provider,
                model_name=resp.model,
                prompt_tokens=resp.input_tokens,
                completion_tokens=resp.output_tokens,
                estimated_cost_usd=resp.estimated_cost_usd,
                latency_ms=resp.latency_ms,
            )
            extracted = self._merge_with_existing_lead(existing, raw_extracted, state)
        except ProviderError:
            extracted = {
                **existing,
                "intent": state.get("intent", IntentClass.GENERAL_QUERY),
                "confidence": 0.4,
                "uncertainty_indicators": ["llm_extraction_unavailable"],
            }

        return {
            "extracted_lead": extracted,
            "model_calls": calls,
            "node_trace": _append_trace(state, "extract_lead"),
        }

    @staticmethod
    def _merge_with_existing_lead(
        existing: dict[str, Any],
        new_data: dict[str, Any],
        state: AgentGraphState,
    ) -> dict[str, Any]:
        """Preserve confirmed preferences when new extraction is null or uncertain."""
        merged = dict(existing)
        changed: list[str] = list(new_data.get("changed_fields") or [])
        new_conf = float(new_data.get("confidence", 0.7))

        protected_fields = (
            "customer_name",
            "budget_min",
            "budget_max",
            "vehicle_type",
            "preferred_brand",
            "preferred_model",
            "fuel_type",
            "new_or_used",
            "purchase_timeline",
            "location",
            "test_drive_interest",
        )
        for field in protected_fields:
            new_val = new_data.get(field)
            old_val = existing.get(field)
            if new_val is None:
                continue
            if old_val is not None and new_val != old_val:
                # Avoid overwriting confirmed values with low-confidence guesses
                if new_conf < 0.55:
                    continue
                if field not in changed:
                    changed.append(field)
            merged[field] = new_val

        merged["intent"] = new_data.get("intent") or state.get("intent", IntentClass.GENERAL_QUERY)
        merged["confidence"] = new_conf
        merged["uncertainty_indicators"] = new_data.get("uncertainty_indicators") or []
        merged["missing_information"] = new_data.get("missing_information") or []
        merged["changed_fields"] = changed
        return merged

    def validate_extraction(self, state: AgentGraphState) -> dict[str, Any]:
        extracted = state.get("extracted_lead", {})
        errors: list[str] = []

        try:
            parsed = LeadExtractionOutput.model_validate(extracted)
            if (
                parsed.budget_min is not None
                and parsed.budget_max is not None
                and parsed.budget_min > parsed.budget_max
            ):
                errors.append("Contradictory budget: budget_min exceeds budget_max.")
        except ValidationError as exc:
            errors.append(f"Extraction schema error: {exc}")

        valid = len(errors) == 0
        retries = state.get("extraction_retries", 0)
        if not valid:
            SCHEMA_VALIDATION_FAILURES_TOTAL.labels(stage="extraction").inc()
            retries += 1

        return {
            "extraction_valid": valid,
            "extraction_errors": errors,
            "extraction_retries": retries,
            "node_trace": _append_trace(state, "validate_extraction"),
        }

    def retrieve_inventory(self, state: AgentGraphState) -> dict[str, Any]:
        dealership_id = state["dealership_id"]
        extracted = state.get("extracted_lead", {})

        qs = InventoryVehicle.objects.filter(
            dealership_id=dealership_id,
            status=VehicleStatus.AVAILABLE,
        )
        if v_type := extracted.get("vehicle_type"):
            qs = qs.filter(body_type__iexact=str(v_type))
        if fuel := extracted.get("fuel_type"):
            qs = qs.filter(fuel_type__iexact=str(fuel))
        if brand := extracted.get("preferred_brand"):
            qs = qs.filter(make__icontains=str(brand))
        if model_name := extracted.get("preferred_model"):
            qs = qs.filter(model__icontains=str(model_name))
        if (b_max := extracted.get("budget_max")) is not None:
            qs = qs.filter(listed_price__lte=Decimal(str(b_max)))
        if (b_min := extracted.get("budget_min")) is not None:
            qs = qs.filter(listed_price__gte=Decimal(str(b_min)))

        vehicles = list(qs.order_by("listed_price")[:5])
        snapshots = []
        indirect_matches: list[str] = []
        for v in vehicles:
            safe_variant, matched_v = sanitize_retrieved_document(v.variant)
            indirect_matches.extend(matched_v)
            if isinstance(v.specs, dict):
                for spec_val in v.specs.values():
                    if isinstance(spec_val, str):
                        _, matched_s = sanitize_retrieved_document(spec_val)
                        indirect_matches.extend(matched_s)
            snapshots.append(
                {
                    "id": str(v.id),
                    "vin": v.vin,
                    "make": v.make,
                    "model": v.model,
                    "variant": safe_variant,
                    "year": v.year,
                    "body_type": v.body_type,
                    "fuel_type": v.fuel_type,
                    "transmission": v.transmission,
                    "listed_price": str(v.listed_price),
                }
            )

        if indirect_matches:
            record_security_event(
                dealership_id=dealership_id,
                conversation_id=state.get("conversation_id"),
                agent_run_id=state.get("agent_run_id"),
                event_type="indirect_prompt_injection",
                severity="HIGH",
                risk_score=0.85,
                blocked=False,
                raw_excerpt="Indirect injection pattern sanitized in retrieved inventory.",
                matched_rules=list(set(indirect_matches)),
                trace_id=state.get("trace_id", ""),
            )

        has_criteria = any(
            extracted.get(k) is not None
            for k in ("vehicle_type", "preferred_brand", "preferred_model", "fuel_type", "budget_max")
        )
        mismatch = has_criteria and len(snapshots) == 0

        return {
            "retrieved_inventory": snapshots,
            "inventory_mismatch": mismatch,
            "node_trace": _append_trace(state, "retrieve_inventory"),
        }

    def apply_business_rules(self, state: AgentGraphState) -> dict[str, Any]:
        text = state.get("normalized_message", "")
        intent = state.get("intent", IntentClass.GENERAL_QUERY)
        extracted = state.get("extracted_lead", {})
        flags = list(state.get("business_flags", []))
        requires_approval = False
        reason = ""

        if DISCOUNT_REQUEST_RE.search(text):
            flags.append("unauthorized_discount_request")
            requires_approval = True
            reason = "discount_or_pricing_exception_requested"

        if intent == IntentClass.COMPLAINT.value:
            flags.append("customer_complaint_escalation")
            requires_approval = True
            reason = reason or "customer_complaint_requires_human_review"

        if not state.get("extraction_valid", True):
            flags.append("extraction_validation_failed")
            requires_approval = True
            reason = reason or "ambiguous_or_contradictory_requirements"

        if float(state.get("intent_confidence", 1.0)) < 0.45:
            flags.append("low_intent_confidence")
            requires_approval = True
            reason = reason or "low_confidence_requires_review"

        missing = list(extracted.get("missing_information") or [])
        for key in ("budget_max", "vehicle_type", "fuel_type"):
            if extracted.get(key) is None and key not in missing:
                missing.append(key)

        if state.get("inventory_mismatch"):
            flags.append("inventory_mismatch")

        return {
            "business_flags": flags,
            "requires_human_approval": requires_approval,
            "handover_reason": reason,
            "extracted_lead": {**extracted, "missing_information": missing},
            "node_trace": _append_trace(state, "apply_business_rules"),
        }

    def generate_response(self, state: AgentGraphState) -> dict[str, Any]:
        lang = state.get("detected_language", "en")
        inventory = state.get("retrieved_inventory", [])
        extracted = state.get("extracted_lead", {})
        missing = extracted.get("missing_information", [])
        calls = state.get("model_calls", [])

        prompt = (
            f"Customer language: {lang}\n"
            f"{wrap_untrusted_content('CUSTOMER_MESSAGE', state.get('normalized_message', ''))}\n"
            f"Verified inventory (ONLY cite these exact models/prices): {json.dumps(inventory)}\n"
            f"Inventory mismatch: {state.get('inventory_mismatch', False)}\n"
            f"Missing details to clarify politely: {json.dumps(missing)}\n"
            f"Business flags: {json.dumps(state.get('business_flags', []))}\n"
        )
        system_prompt = (
            "You are AutoLead AI. Respond in the customer's language (en, hi, or hinglish). "
            "Never invent vehicle prices, availability, or discounts. Ask clarifying questions for missing info."
        )

        try:
            resp, _ = self.llm.execute_text(
                LLMRequest(
                    prompt=prompt,
                    system_prompt=system_prompt,
                    task_category=TaskCategory.RESPONSE_GENERATION,
                )
            )
            drafted = resp.content.strip()
            calls = _record_call(
                state,
                task_type=TaskCategory.RESPONSE_GENERATION,
                provider=resp.provider,
                model_name=resp.model,
                prompt_tokens=resp.input_tokens,
                completion_tokens=resp.output_tokens,
                estimated_cost_usd=resp.estimated_cost_usd,
                latency_ms=resp.latency_ms,
            )
        except ProviderError:
            drafted = (
                "Thank you for contacting our dealership. A sales specialist will share verified "
                "vehicle options and pricing with you shortly."
            )

        return {
            "drafted_response": drafted,
            "model_calls": calls,
            "node_trace": _append_trace(state, "generate_response"),
        }

    def validate_response(self, state: AgentGraphState) -> dict[str, Any]:
        drafted = state.get("drafted_response", "")
        inventory = state.get("retrieved_inventory", [])
        validation = validate_generated_output(
            response_text=drafted,
            retrieved_inventory=inventory,
            inventory_mismatch=bool(state.get("inventory_mismatch", False)),
        )

        if not validation.valid:
            SCHEMA_VALIDATION_FAILURES_TOTAL.labels(stage="output").inc()
            record_security_event(
                dealership_id=state.get("dealership_id"),
                conversation_id=state.get("conversation_id"),
                agent_run_id=state.get("agent_run_id"),
                event_type="output_validation_violation",
                severity="HIGH" if validation.risk_score >= 0.8 else "MEDIUM",
                risk_score=validation.risk_score,
                blocked=False,
                raw_excerpt=drafted,
                matched_rules=validation.violations,
                trace_id=state.get("trace_id", ""),
            )

        retries = state.get("response_retries", 0)
        updates: dict[str, Any] = {
            "drafted_response": validation.sanitized_response,
            "response_valid": validation.valid,
            "response_errors": validation.violations,
            "node_trace": _append_trace(state, "validate_response"),
        }
        if not validation.valid:
            retries += 1
            updates["response_retries"] = retries
            if retries > 1:
                updates["requires_human_approval"] = (
                    bool(state.get("requires_human_approval", False))
                    or validation.requires_human_approval
                    or True
                )
                updates["handover_reason"] = state.get("handover_reason") or "response_validation_failed"
                updates["drafted_response"] = (
                    "Thank you for your inquiry. A dealership advisor will review your request and respond shortly."
                )
        return updates

    def determine_human_handover(self, state: AgentGraphState) -> dict[str, Any]:
        requires_approval = bool(state.get("requires_human_approval", False))
        drafted = state.get("drafted_response", "")
        human_decision = state.get("human_decision")

        if requires_approval and human_decision is None:
            HUMAN_HANDOVERS_TOTAL.labels(
                reason=state.get("handover_reason") or "human_approval_required"
            ).inc()
            agent_run_id = state["agent_run_id"]
            conv_id = state["conversation_id"]
            dealership_id = state["dealership_id"]
            reason = state.get("handover_reason") or "human_approval_required"

            with transaction.atomic():
                AgentRun.objects.filter(id=agent_run_id).update(
                    status=AgentRunStatus.WAITING_APPROVAL,
                    requires_human_review=True,
                )
                Conversation.objects.filter(id=conv_id, dealership_id=dealership_id).update(
                    mode=ConversationMode.PENDING_APPROVAL
                )
                HumanReview.objects.get_or_create(
                    agent_run_id=agent_run_id,
                    defaults={
                        "dealership_id": dealership_id,
                        "conversation_id": conv_id,
                        "reason": reason,
                        "drafted_response": drafted,
                        "status": HumanReviewStatus.PENDING,
                    },
                )

            # Pause LangGraph execution until resumed with Command(resume=...)
            human_decision = interrupt(
                {
                    "agent_run_id": agent_run_id,
                    "reason": reason,
                    "drafted_response": drafted,
                }
            )

        final_response = drafted
        conv_mode = ConversationMode.AI_ACTIVE
        if human_decision:
            action = human_decision.get("action", "approve")
            if action == "reject":
                conv_mode = ConversationMode.HUMAN_HANDOVER
                final_response = ""
            else:
                final_response = human_decision.get("final_response") or drafted
                conv_mode = ConversationMode.AI_ACTIVE

        return {
            "human_decision": human_decision,
            "final_response": final_response,
            "conversation_mode": conv_mode,
            "node_trace": _append_trace(state, "determine_human_handover"),
        }

    def persist_results(self, state: AgentGraphState) -> dict[str, Any]:
        now = timezone.now()
        dealership_id = state["dealership_id"]
        conv_id = state["conversation_id"]
        customer_id = state["customer_id"]
        agent_run_id = state["agent_run_id"]
        extracted = state.get("extracted_lead", {})
        final_response = state.get("final_response", "")
        trace = _append_trace(state, "persist_results")

        with transaction.atomic():
            conv = Conversation.objects.select_for_update().get(
                id=conv_id, dealership_id=dealership_id
            )
            conv.detected_language = state.get("detected_language", conv.detected_language)
            conv.mode = state.get("conversation_mode", ConversationMode.AI_ACTIVE)

            if final_response:
                ai_msg = Message.objects.create(
                    dealership_id=dealership_id,
                    conversation=conv,
                    sender_type=MessageSenderType.AI,
                    idempotency_key=f"agent-run-{agent_run_id}",
                    content=final_response,
                    status=MessageStatus.SENT,
                    ai_processed_at=now,
                    metadata={"agent_run_id": agent_run_id},
                )
                conv.last_message_at = ai_msg.created_at
            conv.save()

            if cust_name := extracted.get("customer_name"):
                Customer.objects.filter(id=customer_id, dealership_id=dealership_id).update(
                    full_name=str(cust_name)[:255],
                    preferred_language=state.get("detected_language", "en"),
                )

            if not state.get("security_blocked", False):
                lead, created = Lead.objects.get_or_create(
                    dealership_id=dealership_id,
                    customer_id=customer_id,
                    conversation=conv,
                    defaults={
                        "intent_label": state.get("intent", IntentClass.GENERAL_QUERY),
                        "buying_intent_score": Decimal(
                            str(round(float(state.get("buying_intent_score", 0.3)), 3))
                        ),
                    },
                )
                if extracted.get("budget_min") is not None:
                    lead.budget_min = Decimal(str(extracted["budget_min"]))
                if extracted.get("budget_max") is not None:
                    lead.budget_max = Decimal(str(extracted["budget_max"]))
                if extracted.get("vehicle_type"):
                    lead.preferred_body_type = str(extracted["vehicle_type"])
                if extracted.get("fuel_type"):
                    lead.preferred_fuel_type = str(extracted["fuel_type"])
                if extracted.get("preferred_model"):
                    lead.preferred_models = [str(extracted["preferred_model"])]
                if extracted.get("purchase_timeline"):
                    lead.timeline = str(extracted["purchase_timeline"])
                lead.intent_label = state.get("intent", lead.intent_label)
                lead.buying_intent_score = Decimal(
                    str(round(float(state.get("buying_intent_score", 0.3)), 3))
                )
                lead.requirements_metadata = {
                    k: v
                    for k, v in extracted.items()
                    if v is not None
                }
                lead.save()

                LeadEvent.objects.create(
                    dealership_id=dealership_id,
                    lead=lead,
                    event_type=LeadEventType.CREATED if created else LeadEventType.INTENT_UPDATED,
                    payload={
                        "intent": lead.intent_label,
                        "changed_fields": extracted.get("changed_fields", []),
                    },
                )
            else:
                audit = AuditLog.objects.create(
                    dealership_id=dealership_id,
                    action="autoguard.security_blocked",
                    resource_type="Conversation",
                    resource_id=conv_id,
                    trace_id=state.get("trace_id", ""),
                    metadata={"reason": state.get("security_reason", "")},
                )

            audit_ids = [str(audit.id)] if state.get("security_blocked", False) else []
            record_governance_record(
                dealership_id=dealership_id,
                agent_run_id=agent_run_id,
                model_calls=state.get("model_calls", []),
                prompt_version="v1.0.0",
                ai_decision={
                    "intent": state.get("intent"),
                    "business_flags": state.get("business_flags", []),
                },
                validation_result={
                    "extraction_valid": state.get("extraction_valid", True),
                    "response_valid": state.get("response_valid", True),
                    "security_blocked": state.get("security_blocked", False),
                },
                human_intervention=bool(state.get("human_decision")),
                final_action=(
                    "blocked_security"
                    if state.get("security_blocked")
                    else "human_reviewed"
                    if state.get("human_decision")
                    else "auto_responded"
                ),
                audit_event_ids=audit_ids,
            )

            for call in state.get("model_calls", []):
                ModelCall.objects.create(
                    dealership_id=dealership_id,
                    agent_run_id=agent_run_id,
                    task_type=call["task_type"],
                    provider=call["provider"],
                    model_name=call["model_name"],
                    prompt_tokens=call["prompt_tokens"],
                    completion_tokens=call["completion_tokens"],
                    estimated_cost_usd=Decimal(call["estimated_cost_usd"]),
                    latency_ms=call["latency_ms"],
                    status=call["status"],
                )

            run_status = (
                AgentRunStatus.BLOCKED
                if state.get("security_blocked")
                else AgentRunStatus.COMPLETED
            )
            AgentRun.objects.filter(id=agent_run_id).update(
                status=run_status,
                requires_human_review=bool(state.get("requires_human_approval", False)),
                output_state={
                    "intent": state.get("intent"),
                    "detected_language": state.get("detected_language"),
                    "extracted_lead": extracted,
                    "retrieved_inventory_ids": [v["id"] for v in state.get("retrieved_inventory", [])],
                    "business_flags": state.get("business_flags", []),
                    "node_trace": trace,
                    "final_response": final_response,
                },
            )

        return {
            "persisted": True,
            "node_trace": trace,
            "total_latency_ms": int(time.monotonic() * 1000) % 1000000,
        }
