"""API tests for Customers, Conversations, Leads, Inventory, Dashboard, and OpenAPI schema."""

from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from accounts.models import User, UserRole
from customers.models import Customer
from dealerships.models import Dealership
from inventory.models import InventoryVehicle


@pytest.fixture
def tenant_setup() -> dict[str, object]:
    d1 = Dealership.objects.create(name="Dealership A", slug="dealer-a", city="Delhi")
    d2 = Dealership.objects.create(name="Dealership B", slug="dealer-b", city="Mumbai")
    agent_a = User.objects.create_user(
        email="agent_a@dealer.invalid",
        password="Pass!123456",
        full_name="Agent A",
        dealership=d1,
        role=UserRole.SALES_AGENT,
    )
    mgr_a = User.objects.create_user(
        email="mgr_a@dealer.invalid",
        password="Pass!123456",
        full_name="Manager A",
        dealership=d1,
        role=UserRole.SALES_MANAGER,
    )
    agent_b = User.objects.create_user(
        email="agent_b@dealer.invalid",
        password="Pass!123456",
        full_name="Agent B",
        dealership=d2,
        role=UserRole.SALES_AGENT,
    )
    return {"d1": d1, "d2": d2, "agent_a": agent_a, "mgr_a": mgr_a, "agent_b": agent_b}


@pytest.mark.django_db
def test_customers_crud_validation_and_tenant_isolation(tenant_setup: dict[str, object]) -> None:
    d2: Dealership = tenant_setup["d2"]  # type: ignore[assignment]
    agent_a: User = tenant_setup["agent_a"]  # type: ignore[assignment]
    agent_b: User = tenant_setup["agent_b"]  # type: ignore[assignment]

    client = APIClient()
    client.force_authenticate(user=agent_a)

    # Create customer
    create_resp = client.post(
        "/api/v1/customers/",
        {
            "full_name": "Rohan Sharma",
            "phone": "+910000009001",
            "preferred_language": "hinglish",
            "city": "Delhi",
        },
        format="json",
    )
    assert create_resp.status_code == 201
    cust_id = create_resp.json()["id"]

    # Duplicate phone within same dealership -> 400
    dup_resp = client.post(
        "/api/v1/customers/",
        {"full_name": "Duplicate", "phone": "+910000009001"},
        format="json",
    )
    assert dup_resp.status_code == 400
    assert "error" in dup_resp.json()

    # Search & pagination
    list_resp = client.get("/api/v1/customers/?search=Rohan")
    assert list_resp.status_code == 200
    assert list_resp.json()["count"] == 1

    # Partial update
    patch_resp = client.patch(
        f"/api/v1/customers/{cust_id}/", {"city": "Noida"}, format="json"
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["city"] == "Noida"

    # Cross-tenant isolation: agent_b cannot see or patch agent_a's customer
    client.force_authenticate(user=agent_b)
    assert client.get(f"/api/v1/customers/{cust_id}/").status_code == 404
    assert client.get("/api/v1/customers/").json()["count"] == 0

    # agent_a cannot spoof dealership_id=d2
    client.force_authenticate(user=agent_a)
    spoof = client.post(
        "/api/v1/customers/",
        {"full_name": "Spoof", "phone": "+910000009002", "dealership_id": str(d2.id)},
        format="json",
    )
    assert spoof.status_code == 403


@pytest.mark.django_db
def test_conversations_and_idempotent_messages(tenant_setup: dict[str, object]) -> None:
    d1: Dealership = tenant_setup["d1"]  # type: ignore[assignment]
    d2: Dealership = tenant_setup["d2"]  # type: ignore[assignment]
    agent_a: User = tenant_setup["agent_a"]  # type: ignore[assignment]
    agent_b: User = tenant_setup["agent_b"]  # type: ignore[assignment]

    cust_a = Customer.objects.create(dealership=d1, full_name="Cust A", phone="+910000009010")
    cust_b = Customer.objects.create(dealership=d2, full_name="Cust B", phone="+910000009011")

    client = APIClient()
    client.force_authenticate(user=agent_a)

    # Cannot create conversation for another dealership's customer
    bad_conv = client.post(
        "/api/v1/conversations/", {"customer_id": str(cust_b.id)}, format="json"
    )
    assert bad_conv.status_code == 400

    conv_resp = client.post(
        "/api/v1/conversations/",
        {"customer_id": str(cust_a.id), "channel": "web", "detected_language": "hinglish"},
        format="json",
    )
    assert conv_resp.status_code == 201
    conv_id = conv_resp.json()["id"]

    # Send message -> 201
    m1 = client.post(
        f"/api/v1/conversations/{conv_id}/messages/",
        {
            "sender_type": "customer",
            "idempotency_key": "msg-key-1",
            "content": "Mujhe SUV chahiye",
        },
        format="json",
    )
    assert m1.status_code == 201

    # Duplicate idempotency_key -> 200 and same message ID
    m1_dup = client.post(
        f"/api/v1/conversations/{conv_id}/messages/",
        {
            "sender_type": "customer",
            "idempotency_key": "msg-key-1",
            "content": "Mujhe SUV chahiye",
        },
        format="json",
    )
    assert m1_dup.status_code == 200
    assert m1_dup.json()["id"] == m1.json()["id"]

    # List messages
    msgs = client.get(f"/api/v1/conversations/{conv_id}/messages/")
    assert msgs.status_code == 200
    assert msgs.json()["count"] == 1

    # Cross-tenant agent_b cannot access conversation
    client.force_authenticate(user=agent_b)
    assert client.get(f"/api/v1/conversations/{conv_id}/").status_code == 404


@pytest.mark.django_db
def test_leads_and_lead_events(tenant_setup: dict[str, object]) -> None:
    d1: Dealership = tenant_setup["d1"]  # type: ignore[assignment]
    agent_a: User = tenant_setup["agent_a"]  # type: ignore[assignment]
    cust_a = Customer.objects.create(dealership=d1, full_name="Lead Cust", phone="+910000009020")

    client = APIClient()
    client.force_authenticate(user=agent_a)

    # Validation error: score > 1
    bad_lead = client.post(
        "/api/v1/leads/",
        {"customer_id": str(cust_a.id), "buying_intent_score": "1.500"},
        format="json",
    )
    assert bad_lead.status_code == 400

    # Valid lead creation emits CREATED event
    lead_resp = client.post(
        "/api/v1/leads/",
        {
            "customer_id": str(cust_a.id),
            "intent_label": "inquiry",
            "buying_intent_score": "0.650",
            "budget_min": "1000000.00",
            "budget_max": "1500000.00",
            "preferred_body_type": "SUV",
        },
        format="json",
    )
    assert lead_resp.status_code == 201
    lead_id = lead_resp.json()["id"]

    # Update status and intent -> emits STAGE_CHANGED + INTENT_UPDATED
    patch_resp = client.patch(
        f"/api/v1/leads/{lead_id}/",
        {"status": "qualified", "buying_intent_score": "0.850"},
        format="json",
    )
    assert patch_resp.status_code == 200

    events_resp = client.get(f"/api/v1/leads/{lead_id}/events/")
    assert events_resp.status_code == 200
    event_types = [e["event_type"] for e in events_resp.json()["results"]]
    assert event_types == ["created", "stage_changed", "intent_updated"]


@pytest.mark.django_db
def test_inventory_rbac_and_search(tenant_setup: dict[str, object]) -> None:
    d2: Dealership = tenant_setup["d2"]  # type: ignore[assignment]
    agent_a: User = tenant_setup["agent_a"]  # type: ignore[assignment]
    mgr_a: User = tenant_setup["mgr_a"]  # type: ignore[assignment]

    InventoryVehicle.objects.create(
        dealership=d2,
        vin="OTHER_TENANT_VIN",
        make="Hyundai",
        model="Creta",
        year=2025,
        body_type="SUV",
        fuel_type="petrol",
        transmission="automatic",
        listed_price=Decimal("1500000.00"),
    )

    client = APIClient()

    # SALES_AGENT cannot create inventory (403)
    client.force_authenticate(user=agent_a)
    forbidden = client.post(
        "/api/v1/inventory/",
        {
            "vin": "VIN_A1",
            "make": "Tata",
            "model": "Nexon",
            "year": 2025,
            "body_type": "SUV",
            "fuel_type": "ev",
            "transmission": "automatic",
            "listed_price": "1550000.00",
        },
        format="json",
    )
    assert forbidden.status_code == 403

    # SALES_MANAGER can create & update inventory
    client.force_authenticate(user=mgr_a)
    created = client.post(
        "/api/v1/inventory/",
        {
            "vin": "VIN_A1",
            "make": "Tata",
            "model": "Nexon",
            "year": 2025,
            "body_type": "SUV",
            "fuel_type": "ev",
            "transmission": "automatic",
            "listed_price": "1550000.00",
        },
        format="json",
    )
    assert created.status_code == 201
    veh_id = created.json()["id"]

    # SALES_AGENT can search own dealership inventory
    client.force_authenticate(user=agent_a)
    search_resp = client.get("/api/v1/inventory/search/?body_type=SUV&max_price=1600000")
    assert search_resp.status_code == 200
    results = search_resp.json()["results"]
    assert len(results) == 1
    assert results[0]["id"] == veh_id

    # Invalid price param -> 400
    bad_search = client.get("/api/v1/inventory/search/?min_price=abc")
    assert bad_search.status_code == 400


@pytest.mark.django_db
def test_dashboard_endpoints_and_openapi_schema(tenant_setup: dict[str, object]) -> None:
    d2: Dealership = tenant_setup["d2"]  # type: ignore[assignment]
    agent_a: User = tenant_setup["agent_a"]  # type: ignore[assignment]

    client = APIClient()
    client.force_authenticate(user=agent_a)

    assert client.get("/api/v1/dashboard/summary/").status_code == 200
    assert client.get("/api/v1/dashboard/leads/").status_code == 200
    conv_resp = client.get("/api/v1/dashboard/conversions/")
    assert conv_resp.status_code == 200
    assert "conversion_rate_percent" in conv_resp.json()

    # Cross-tenant dashboard query blocked
    assert client.get(f"/api/v1/dashboard/summary/?dealership_id={d2.id}").status_code == 403

    # OpenAPI schema and Swagger UI
    schema_resp = client.get("/api/v1/schema/")
    assert schema_resp.status_code == 200
    docs_resp = client.get("/api/v1/docs/")
    assert docs_resp.status_code == 200
