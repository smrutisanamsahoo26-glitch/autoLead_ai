"""Seed realistic, synthetic demo data for AutoLead AI."""

from decimal import Decimal
import os
import secrets
import uuid

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.models import User, UserRole
from agents.models import (
    AgentRun,
    AgentRunStatus,
    HumanReview,
    HumanReviewStatus,
    ModelCall,
    ModelCallStatus,
    PromptVersion,
)
from audit.models import AuditLog
from conversations.models import (
    Conversation,
    ConversationChannel,
    ConversationMode,
    Message,
    MessageSenderType,
    MessageStatus,
)
from customers.models import Customer, PreferredLanguage
from dealerships.models import Dealership
from evaluations.models import EvaluationCase, EvaluationDataset
from inventory.models import InventoryVehicle, VehicleStatus
from leads.models import FollowUp, Lead, LeadEvent, LeadEventType, LeadStatus
from monitoring.models import Notification, NotificationType

VEHICLE_CATALOG = [
    ("Hyundai", "Creta", "SX (O)", "SUV", "petrol", "automatic", Decimal("1650000.00")),
    ("Hyundai", "Venue", "SX", "SUV", "petrol", "manual", Decimal("1120000.00")),
    ("Tata", "Nexon", "XZ+ Lux", "SUV", "ev", "automatic", Decimal("1580000.00")),
    ("Tata", "Harrier", "Fearless", "SUV", "diesel", "automatic", Decimal("2290000.00")),
    ("Maruti Suzuki", "Grand Vitara", "Alpha", "SUV", "hybrid", "automatic", Decimal("1840000.00")),
    ("Maruti Suzuki", "Baleno", "Zeta", "Hatchback", "petrol", "automatic", Decimal("890000.00")),
    ("Mahindra", "XUV700", "AX7", "SUV", "diesel", "automatic", Decimal("2450000.00")),
    ("Kia", "Seltos", "HTX", "SUV", "petrol", "automatic", Decimal("1690000.00")),
    ("Honda", "City", "ZX", "Sedan", "petrol", "automatic", Decimal("1590000.00")),
    ("Toyota", "Innova Hycross", "VX", "MPV", "hybrid", "automatic", Decimal("2650000.00")),
]

SAMPLE_MESSAGES = [
    ("en", "Hi, I am looking for an automatic SUV under 18 lakhs."),
    ("hinglish", "Mujhe 15 lakh ke andar ek automatic SUV chahiye, test drive milega?"),
    ("hi", "क्या आपके पास पेट्रोल ऑटोमैटिक कार उपलब्ध है?"),
]


class Command(BaseCommand):
    """Populate PostgreSQL with synthetic demo data across all 18 domain models."""

    help = "Seed realistic synthetic demo data (2 dealerships, 5 salespeople, 30 customers, 30 conversations, 50 vehicles)."

    @transaction.atomic
    def handle(self, *args: object, **options: object) -> None:
        if not settings.DEMO_SEEDING_ALLOWED:
            raise CommandError(
                "Demo data seeding is disabled for this settings configuration."
            )

        demo_password = os.environ.get("DEMO_SEED_PASSWORD")

        # 1. Dealerships (2)
        d1, _ = Dealership.objects.get_or_create(
            slug="apex-motors-delhi",
            defaults={
                "name": "Apex Motors Delhi",
                "city": "New Delhi",
                "state": "Delhi",
                "currency": "INR",
            },
        )
        d2, _ = Dealership.objects.get_or_create(
            slug="crest-auto-mumbai",
            defaults={
                "name": "Crest Auto Mumbai",
                "city": "Mumbai",
                "state": "Maharashtra",
                "currency": "INR",
            },
        )
        dealerships = [d1, d2]

        # 2. Users: 5 salespeople (3 in d1, 2 in d2) + 1 owner per dealership
        salespeople: list[User] = []
        for idx in range(1, 6):
            tenant = d1 if idx <= 3 else d2
            email = f"sales{idx}@demo.autolead.invalid"
            user, created = User.objects.get_or_create(
                email=email,
                defaults={
                    "dealership": tenant,
                    "full_name": f"Demo Salesperson {idx}",
                    "role": UserRole.SALES_AGENT,
                },
            )
            if created:
                user.set_password(demo_password or secrets.token_urlsafe(32))
                user.save(update_fields=["password"])
            salespeople.append(user)

        for idx, tenant in enumerate(dealerships, start=1):
            owner, created = User.objects.get_or_create(
                email=f"owner{idx}@demo.autolead.invalid",
                defaults={
                    "dealership": tenant,
                    "full_name": f"Demo Admin {idx}",
                    "role": UserRole.DEALERSHIP_ADMIN,
                },
            )
            if created:
                owner.set_password(demo_password or secrets.token_urlsafe(32))
                owner.save(update_fields=["password"])

        # 3. Inventory Vehicles (50: 25 per dealership)
        for idx in range(1, 51):
            tenant = d1 if idx <= 25 else d2
            make, model, variant, body, fuel, trans, price = VEHICLE_CATALOG[
                (idx - 1) % len(VEHICLE_CATALOG)
            ]
            vin = f"DEMO{tenant.slug[:4].upper()}{idx:010d}"
            InventoryVehicle.objects.get_or_create(
                dealership=tenant,
                vin=vin,
                defaults={
                    "make": make,
                    "model": model,
                    "variant": variant,
                    "year": 2025 if idx % 2 == 0 else 2024,
                    "body_type": body,
                    "fuel_type": fuel,
                    "transmission": trans,
                    "color": "Pearl White" if idx % 2 == 0 else "Slate Grey",
                    "mileage_km": 0,
                    "listed_price": price,
                    "min_acceptable_price": price - Decimal("25000.00"),
                    "status": VehicleStatus.AVAILABLE,
                    "specs": {"seating": 5, "seeded": True},
                },
            )

        # 4. PromptVersion
        prompt_ver, _ = PromptVersion.objects.get_or_create(
            dealership=None,
            name="autolead_core",
            version="v1.0.0",
            defaults={
                "system_prompt": "You are AutoLead AI, a helpful multilingual dealership assistant.",
                "model_policy": {"tier": "balanced"},
                "is_active": True,
            },
        )

        # 5. Customers (30), Conversations (30), Messages, Leads, LeadEvents
        now = timezone.now()
        d1_sales = [u for u in salespeople if u.dealership_id == d1.id]
        d2_sales = [u for u in salespeople if u.dealership_id == d2.id]

        for idx in range(1, 31):
            tenant = d1 if idx <= 15 else d2
            tenant_sales = d1_sales if tenant.id == d1.id else d2_sales
            assignee = tenant_sales[(idx - 1) % len(tenant_sales)]
            lang, msg_text = SAMPLE_MESSAGES[(idx - 1) % len(SAMPLE_MESSAGES)]

            customer, _ = Customer.objects.get_or_create(
                dealership=tenant,
                phone=f"+91000000{idx:04d}",
                defaults={
                    "full_name": f"Demo Customer {idx}",
                    "email": f"customer{idx}@demo.autolead.invalid",
                    "preferred_language": lang if lang in PreferredLanguage.values else PreferredLanguage.ENGLISH,
                    "city": tenant.city,
                },
            )

            conv, conv_created = Conversation.objects.get_or_create(
                dealership=tenant,
                customer=customer,
                defaults={
                    "assigned_to": assignee,
                    "channel": ConversationChannel.WEB,
                    "mode": ConversationMode.PENDING_APPROVAL if idx % 5 == 0 else ConversationMode.AI_ACTIVE,
                    "detected_language": lang,
                    "last_message_at": now,
                },
            )

            if conv_created:
                cust_msg = Message.objects.create(
                    dealership=tenant,
                    conversation=conv,
                    sender_type=MessageSenderType.CUSTOMER,
                    idempotency_key=f"seed-cust-{idx}",
                    content=msg_text,
                    status=MessageStatus.PROCESSED,
                    ai_processed_at=now,
                )
                ai_msg = Message.objects.create(
                    dealership=tenant,
                    conversation=conv,
                    sender_type=MessageSenderType.AI,
                    idempotency_key=f"seed-ai-{idx}",
                    content="Thank you for reaching out! Here are verified SUV options within your budget.",
                    status=MessageStatus.PENDING_APPROVAL if idx % 5 == 0 else MessageStatus.SENT,
                )

                lead = Lead.objects.create(
                    dealership=tenant,
                    customer=customer,
                    conversation=conv,
                    assigned_to=assignee,
                    status=LeadStatus.QUALIFIED if idx % 2 == 0 else LeadStatus.NEW,
                    intent_label="high_intent_purchase" if idx % 3 == 0 else "inquiry",
                    buying_intent_score=Decimal("0.850") if idx % 3 == 0 else Decimal("0.550"),
                    budget_min=Decimal("1000000.00"),
                    budget_max=Decimal("1800000.00"),
                    preferred_body_type="SUV",
                    preferred_transmission="automatic",
                    preferred_models=["Creta", "Nexon"],
                )
                LeadEvent.objects.create(
                    dealership=tenant,
                    lead=lead,
                    actor_user=assignee,
                    event_type=LeadEventType.CREATED,
                    payload={"source": "seed_demo_data"},
                )

                if idx <= 5:
                    run = AgentRun.objects.create(
                        dealership=tenant,
                        conversation=conv,
                        trigger_message=cust_msg,
                        prompt_version=prompt_ver,
                        trace_id=str(uuid.uuid4()),
                        status=AgentRunStatus.COMPLETED,
                        requires_human_review=(idx % 5 == 0),
                        total_latency_ms=420,
                    )
                    ModelCall.objects.create(
                        dealership=tenant,
                        agent_run=run,
                        prompt_version=prompt_ver,
                        task_type="intent_classification",
                        provider="mock",
                        model_name="mock-fast",
                        prompt_tokens=120,
                        completion_tokens=45,
                        estimated_cost_usd=Decimal("0.000150"),
                        latency_ms=110,
                        status=ModelCallStatus.SUCCESS,
                    )
                    if idx % 5 == 0:
                        HumanReview.objects.create(
                            dealership=tenant,
                            agent_run=run,
                            conversation=conv,
                            message=ai_msg,
                            reason="discount_or_high_value_check",
                            drafted_response=ai_msg.content,
                            status=HumanReviewStatus.PENDING,
                        )
                        Notification.objects.create(
                            dealership=tenant,
                            recipient=assignee,
                            notification_type=NotificationType.HUMAN_REVIEW_REQUIRED,
                            title="Approval needed for customer quote",
                            body=f"Conversation {conv.id} requires human review.",
                        )
                    FollowUp.objects.create(
                        dealership=tenant,
                        lead=lead,
                        assigned_to=assignee,
                        scheduled_for=now + timezone.timedelta(days=1),
                        notes="Follow up on test drive slot.",
                    )

        # 6. EvaluationDataset & EvaluationCase
        dataset, _ = EvaluationDataset.objects.get_or_create(
            name="autolead_multilingual_golden",
            version="v1.0",
            defaults={"description": "Seeded EN/HI/Hinglish evaluation cases."},
        )
        if not dataset.cases.exists():
            EvaluationCase.objects.create(
                dataset=dataset,
                language="hinglish",
                input_text="Mujhe 15 lakh ke andar automatic SUV chahiye",
                expected_intent="high_intent_purchase",
                expected_entities={"budget_max": 1500000, "body_type": "SUV"},
            )

        AuditLog.objects.create(
            dealership=d1,
            action="seed_demo_data",
            resource_type="System",
            trace_id=str(uuid.uuid4()),
            metadata={"dealerships": 2, "vehicles": 50, "customers": 30},
        )

        self.stdout.write(
            self.style.SUCCESS(
                "Seeded: 2 dealerships, 5 salespeople (+2 owners), 50 vehicles, 30 customers, 30 conversations."
            )
        )
