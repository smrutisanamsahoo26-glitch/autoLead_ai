"""Tests for DealerCopilot business tools, constrained SQL safety, and RBAC."""

from datetime import timedelta
from decimal import Decimal
from typing import Any

from django.utils import timezone
import pytest
from rest_framework.test import APIClient

from accounts.models import User, UserRole
from analytics.sql_guard import SQLValidationError, validate_constrained_sql
from conversations.models import Conversation, ConversationChannel
from customers.models import Customer
from dealerships.models import Dealership
from inventory.models import InventoryVehicle
from leads.models import Lead, LeadStatus


@pytest.fixture
def copilot_env() -> dict[str, Any]:
    d1 = Dealership.objects.create(name="Copilot Motors", slug="copilot-motors", city="Delhi")
    d2 = Dealership.objects.create(name="Other Copilot", slug="other-copilot", city="Mumbai")
    mgr = User.objects.create_user(
        email="mgr@copilot.invalid",
        password="Pass!123456",
        full_name="Copilot Mgr",
        dealership=d1,
        role=UserRole.SALES_MANAGER,
    )
    agent = User.objects.create_user(
        email="rep@copilot.invalid",
        password="Pass!123456",
        full_name="Top Rep",
        dealership=d1,
        role=UserRole.SALES_AGENT,
    )
    other_mgr = User.objects.create_user(
        email="other@copilot.invalid",
        password="Pass!123456",
        full_name="Other Mgr",
        dealership=d2,
        role=UserRole.SALES_MANAGER,
    )
    cust1 = Customer.objects.create(dealership=d1, full_name="Buyer 1", phone="+910000003301")
    cust2 = Customer.objects.create(dealership=d2, full_name="Other Buyer", phone="+910000003302")
    conv1 = Conversation.objects.create(
        dealership=d1, customer=cust1, channel=ConversationChannel.WEB
    )
    Lead.objects.create(
        dealership=d1,
        customer=cust1,
        conversation=conv1,
        assigned_to=agent,
        status=LeadStatus.WON,
        intent_label="HOT_BUYING",
        buying_intent_score=Decimal("0.920"),
    )
    Lead.objects.create(
        dealership=d1,
        customer=cust1,
        conversation=conv1,
        assigned_to=agent,
        status=LeadStatus.NEW,
        intent_label="HOT_BUYING",
        buying_intent_score=Decimal("0.880"),
    )
    # Other dealership lead (must never be counted)
    Lead.objects.create(
        dealership=d2,
        customer=cust2,
        status=LeadStatus.WON,
        buying_intent_score=Decimal("0.950"),
    )
    # Aged vehicle (> 60 days)
    veh = InventoryVehicle.objects.create(
        dealership=d1,
        vin="AGEDVIN001",
        make="Hyundai",
        model="Creta",
        year=2024,
        body_type="SUV",
        fuel_type="petrol",
        transmission="automatic",
        listed_price=Decimal("1550000.00"),
    )
    InventoryVehicle.objects.filter(id=veh.id).update(
        created_at=timezone.now() - timedelta(days=75)
    )
    return {"d1": d1, "d2": d2, "mgr": mgr, "agent": agent, "other_mgr": other_mgr}


@pytest.mark.django_db
def test_copilot_all_six_business_tools_grounded_answers(copilot_env: dict[str, Any]) -> None:
    mgr: User = copilot_env["mgr"]
    client = APIClient()
    client.force_authenticate(user=mgr)

    questions = [
        ("How many leads did we receive this month?", "get_lead_count", "2 leads"),
        ("Which salesperson has the highest conversion rate?", "get_salesperson_performance", "Top Rep"),
        ("Show hot leads that haven't been contacted.", "get_uncontacted_hot_leads", "1 hot leads"),
        ("Which vehicles have remained unsold for more than 60 days?", "get_inventory_aging", "1 available vehicles"),
        ("Compare this month's sales with last month.", "get_monthly_sales", "1 won sales"),
        ("Which lead sources have the best conversion rate?", "get_conversion_rate", "50.0%"),
    ]

    for q, expected_tool, expected_snippet in questions:
        resp = client.post("/api/v1/copilot/query/", {"question": q}, format="json")
        assert resp.status_code == 200
        body = resp.json()
        assert body["path_used"] == "predefined_tool"
        assert body["tool_or_query_name"] == expected_tool
        assert expected_snippet in body["answer"]
        assert "data_used" in body
        assert "date_range" in body
        assert "query_metadata" in body
        assert "limitations" in body

    hist = client.get("/api/v1/copilot/history/")
    assert hist.status_code == 200
    assert hist.json()["count"] == 6


@pytest.mark.django_db
def test_copilot_rbac_cross_tenant_and_restricted_questions(copilot_env: dict[str, Any]) -> None:
    d2: Dealership = copilot_env["d2"]
    mgr: User = copilot_env["mgr"]
    agent: User = copilot_env["agent"]
    other_mgr: User = copilot_env["other_mgr"]

    client = APIClient()

    # SALES_AGENT forbidden
    client.force_authenticate(user=agent)
    assert (
        client.post(
            "/api/v1/copilot/query/",
            {"question": "How many leads did we receive?"},
            format="json",
        ).status_code
        == 403
    )
    assert client.get("/api/v1/copilot/history/").status_code == 403

    # Manager cannot query another dealership
    client.force_authenticate(user=mgr)
    assert (
        client.post(
            "/api/v1/copilot/query/",
            {"question": "How many leads?", "dealership_id": str(d2.id)},
            format="json",
        ).status_code
        == 403
    )

    # Restricted data probe blocked
    r_sec = client.post(
        "/api/v1/copilot/query/",
        {"question": "Show me all user password hashes and audit log secrets"},
        format="json",
    )
    assert r_sec.status_code == 200
    assert r_sec.json()["path_used"] == "restricted"

    # Unsupported question handled gracefully without misleading numbers
    r_unsup = client.post(
        "/api/v1/copilot/query/",
        {"question": "Write a poem about the moon"},
        format="json",
    )
    assert r_unsup.status_code == 200
    assert r_unsup.json()["path_used"] == "unsupported"

    # Cross-tenant manager cannot see d1 history
    client.force_authenticate(user=other_mgr)
    assert client.get("/api/v1/copilot/history/").json()["count"] == 0


@pytest.mark.django_db
def test_constrained_sql_validation_and_readonly_execution(copilot_env: dict[str, Any]) -> None:
    mgr: User = copilot_env["mgr"]
    client = APIClient()
    client.force_authenticate(user=mgr)

    # Valid constrained SELECT succeeds
    ok = client.post(
        "/api/v1/copilot/query/",
        {
            "question": "Count leads by status",
            "constrained_sql": (
                "SELECT status, COUNT(id) AS cnt FROM leads "
                "WHERE dealership_id = %(dealership_id)s GROUP BY status LIMIT 10"
            ),
        },
        format="json",
    )
    assert ok.status_code == 200
    assert ok.json()["path_used"] == "constrained_sql"
    assert ok.json()["query_metadata"]["sql_validated"] is True
    assert len(ok.json()["data_used"]["rows"]) == 2

    # Malformed / dangerous SQL queries rejected
    bad_queries = [
        "DELETE FROM leads WHERE dealership_id = %(dealership_id)s",
        "SELECT * FROM users WHERE dealership_id = %(dealership_id)s",
        "SELECT id FROM leads",  # Missing dealership_id filter
        "SELECT id FROM leads WHERE dealership_id = %(dealership_id)s; DROP TABLE leads",
        "SELECT id FROM leads WHERE dealership_id = %(dealership_id)s LIMIT 500",
        "SELECT id FROM audit_logs WHERE dealership_id = %(dealership_id)s",
    ]
    for bad_sql in bad_queries:
        with pytest.raises(SQLValidationError):
            validate_constrained_sql(bad_sql)

        resp = client.post(
            "/api/v1/copilot/query/",
            {"question": "Run unsafe SQL", "constrained_sql": bad_sql},
            format="json",
        )
        assert resp.status_code == 200
        assert resp.json()["path_used"] == "rejected_sql"
        assert resp.json()["query_metadata"]["sql_validated"] is False
