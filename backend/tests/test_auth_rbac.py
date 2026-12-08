"""Tests for JWT authentication, token invalidation, RBAC, and tenant isolation."""

from datetime import timedelta

import pytest
from django.contrib.auth.tokens import default_token_generator
from django.core.cache import cache
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from accounts.models import User, UserRole
from accounts.permissions import IsSameDealershipObjectPermission
from audit.models import AuditLog
from dealerships.models import Dealership


@pytest.fixture(autouse=True)
def _clear_throttle_cache() -> None:
    cache.clear()


@pytest.fixture
def dealerships() -> tuple[Dealership, Dealership]:
    d1 = Dealership.objects.create(name="Tenant One", slug="tenant-one", city="Delhi")
    d2 = Dealership.objects.create(name="Tenant Two", slug="tenant-two", city="Mumbai")
    return d1, d2


@pytest.mark.django_db
def test_login_success_and_failure_with_audit_logs(
    dealerships: tuple[Dealership, Dealership],
) -> None:
    d1, _ = dealerships
    user = User.objects.create_user(
        email="agent1@tenant1.invalid",
        password="StrongPassword!123",
        full_name="Agent One",
        dealership=d1,
        role=UserRole.SALES_AGENT,
    )
    # Password must be hashed, never plain text
    assert user.password != "StrongPassword!123"
    assert user.check_password("StrongPassword!123")

    client = APIClient()

    # Failure
    bad_resp = client.post(
        "/api/v1/auth/login/",
        {"email": "agent1@tenant1.invalid", "password": "WrongPassword"},
        format="json",
    )
    assert bad_resp.status_code == 401
    assert AuditLog.objects.filter(action="auth.login_failed").exists()

    # Success
    ok_resp = client.post(
        "/api/v1/auth/login/",
        {"email": "agent1@tenant1.invalid", "password": "StrongPassword!123"},
        format="json",
    )
    assert ok_resp.status_code == 200
    body = ok_resp.json()
    assert "access" in body
    assert "refresh" in body
    assert body["user"]["email"] == "agent1@tenant1.invalid"
    assert "password" not in body["user"]
    assert AuditLog.objects.filter(action="auth.login_succeeded", actor_user=user).exists()


@pytest.mark.django_db
def test_expired_and_invalid_tokens_rejected(
    dealerships: tuple[Dealership, Dealership],
) -> None:
    d1, _ = dealerships
    user = User.objects.create_user(
        email="tok@tenant1.invalid",
        password="StrongPassword!123",
        full_name="Token User",
        dealership=d1,
        role=UserRole.SALES_AGENT,
    )
    client = APIClient()

    # Invalid token
    client.credentials(HTTP_AUTHORIZATION="Bearer not.a.valid.jwt")
    assert client.get("/api/v1/auth/me/").status_code == 401

    # Expired token
    expired = AccessToken.for_user(user)
    expired.set_exp(lifetime=timedelta(seconds=-30))
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {str(expired)}")
    assert client.get("/api/v1/auth/me/").status_code == 401


@pytest.mark.django_db
def test_refresh_rotation_and_logout_blacklisting(
    dealerships: tuple[Dealership, Dealership],
) -> None:
    d1, _ = dealerships
    user = User.objects.create_user(
        email="logout@tenant1.invalid",
        password="StrongPassword!123",
        full_name="Logout User",
        dealership=d1,
        role=UserRole.SALES_AGENT,
    )
    client = APIClient()
    login_resp = client.post(
        "/api/v1/auth/login/",
        {"email": user.email, "password": "StrongPassword!123"},
        format="json",
    )
    access = login_resp.json()["access"]
    refresh = login_resp.json()["refresh"]

    # Refresh rotates token
    refresh_resp = client.post(
        "/api/v1/auth/refresh/", {"refresh": refresh}, format="json"
    )
    assert refresh_resp.status_code == 200
    new_refresh = refresh_resp.json()["refresh"]
    assert new_refresh != refresh

    # Old refresh is now blacklisted after rotation
    reuse_old = client.post("/api/v1/auth/refresh/", {"refresh": refresh}, format="json")
    assert reuse_old.status_code == 401

    # Logout blacklists the new refresh token
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
    logout_resp = client.post(
        "/api/v1/auth/logout/", {"refresh": new_refresh}, format="json"
    )
    assert logout_resp.status_code == 200
    assert AuditLog.objects.filter(action="auth.logout", actor_user=user).exists()

    # Cannot use blacklisted refresh token
    reuse_after_logout = client.post(
        "/api/v1/auth/refresh/", {"refresh": new_refresh}, format="json"
    )
    assert reuse_after_logout.status_code == 401


@pytest.mark.django_db
def test_me_profile_and_no_self_role_escalation(
    dealerships: tuple[Dealership, Dealership],
) -> None:
    d1, _ = dealerships
    user = User.objects.create_user(
        email="me@tenant1.invalid",
        password="StrongPassword!123",
        full_name="Original Name",
        dealership=d1,
        role=UserRole.SALES_AGENT,
    )
    client = APIClient()
    client.force_authenticate(user=user)

    get_resp = client.get("/api/v1/auth/me/")
    assert get_resp.status_code == 200
    assert get_resp.json()["dealership"]["id"] == str(d1.id)

    patch_resp = client.patch(
        "/api/v1/auth/me/",
        {"full_name": "Updated Name", "role": UserRole.SUPER_ADMIN},
        format="json",
    )
    assert patch_resp.status_code == 200
    user.refresh_from_db()
    assert user.full_name == "Updated Name"
    assert user.role == UserRole.SALES_AGENT


@pytest.mark.django_db
def test_password_reset_flow_without_enumeration(
    dealerships: tuple[Dealership, Dealership],
) -> None:
    d1, _ = dealerships
    user = User.objects.create_user(
        email="reset@tenant1.invalid",
        password="OldPassword!123",
        full_name="Reset User",
        dealership=d1,
        role=UserRole.SALES_AGENT,
    )
    client = APIClient()

    # Non-existent email returns same 200 message
    r_missing = client.post(
        "/api/v1/auth/password-reset/",
        {"email": "nobody@tenant1.invalid"},
        format="json",
    )
    r_exists = client.post(
        "/api/v1/auth/password-reset/",
        {"email": user.email},
        format="json",
    )
    assert r_missing.status_code == 200
    assert r_exists.status_code == 200
    assert r_missing.json() == r_exists.json()
    assert AuditLog.objects.filter(action="auth.password_reset_requested", actor_user=user).exists()

    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    confirm_resp = client.post(
        "/api/v1/auth/password-reset/confirm/",
        {"uid": uid, "token": token, "new_password": "NewStrongPassword!456"},
        format="json",
    )
    assert confirm_resp.status_code == 200
    assert AuditLog.objects.filter(action="auth.password_reset_confirmed", actor_user=user).exists()

    # Old password fails, new password succeeds
    assert (
        client.post(
            "/api/v1/auth/login/",
            {"email": user.email, "password": "OldPassword!123"},
            format="json",
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/v1/auth/login/",
            {"email": user.email, "password": "NewStrongPassword!456"},
            format="json",
        ).status_code
        == 200
    )


@pytest.mark.django_db
def test_rbac_and_cross_tenant_isolation(
    dealerships: tuple[Dealership, Dealership],
) -> None:
    d1, d2 = dealerships
    admin1 = User.objects.create_user(
        email="admin1@d1.invalid",
        password="Pass!123456",
        full_name="Admin 1",
        dealership=d1,
        role=UserRole.DEALERSHIP_ADMIN,
    )
    agent1 = User.objects.create_user(
        email="agent1@d1.invalid",
        password="Pass!123456",
        full_name="Agent 1",
        dealership=d1,
        role=UserRole.SALES_AGENT,
    )
    manager1 = User.objects.create_user(
        email="mgr1@d1.invalid",
        password="Pass!123456",
        full_name="Manager 1",
        dealership=d1,
        role=UserRole.SALES_MANAGER,
    )
    ai_op1 = User.objects.create_user(
        email="aiop1@d1.invalid",
        password="Pass!123456",
        full_name="AI Op 1",
        dealership=d1,
        role=UserRole.AI_OPERATOR,
    )
    user_d2 = User.objects.create_user(
        email="agent2@d2.invalid",
        password="Pass!123456",
        full_name="Agent 2",
        dealership=d2,
        role=UserRole.SALES_AGENT,
    )
    super_admin = User.objects.create_superuser(
        email="super@platform.invalid",
        password="Pass!123456",
        full_name="Super Admin",
    )

    client = APIClient()

    # Non-admin roles cannot access user registration/management
    for non_admin in (agent1, manager1, ai_op1):
        client.force_authenticate(user=non_admin)
        assert client.get("/api/v1/auth/users/").status_code == 403
        assert (
            client.post(
                "/api/v1/auth/users/",
                {
                    "email": "x@d1.invalid",
                    "full_name": "X",
                    "role": UserRole.SALES_AGENT,
                    "password": "StrongPassword!789",
                },
                format="json",
            ).status_code
            == 403
        )

    # Dealership admin1 can register a user in d1
    client.force_authenticate(user=admin1)
    create_ok = client.post(
        "/api/v1/auth/users/",
        {
            "email": "newrep@d1.invalid",
            "full_name": "New Rep",
            "role": UserRole.SALES_AGENT,
            "password": "StrongPassword!789",
        },
        format="json",
    )
    assert create_ok.status_code == 201
    assert create_ok.json()["dealership_id"] == str(d1.id)

    # Dealership admin1 CANNOT register a SUPER_ADMIN
    create_super = client.post(
        "/api/v1/auth/users/",
        {
            "email": "rogue@d1.invalid",
            "full_name": "Rogue",
            "role": UserRole.SUPER_ADMIN,
            "password": "StrongPassword!789",
        },
        format="json",
    )
    assert create_super.status_code == 403

    # Dealership admin1 CANNOT register a user for dealership d2
    create_cross = client.post(
        "/api/v1/auth/users/",
        {
            "email": "cross@d2.invalid",
            "full_name": "Cross",
            "role": UserRole.SALES_AGENT,
            "dealership_id": str(d2.id),
            "password": "StrongPassword!789",
        },
        format="json",
    )
    assert create_cross.status_code == 403

    # Dealership admin1 list only includes d1 users (never d2)
    list_resp = client.get("/api/v1/auth/users/")
    assert list_resp.status_code == 200
    returned_ids = {u["id"] for u in list_resp.json()["results"]}
    assert str(user_d2.id) not in returned_ids
    assert str(agent1.id) in returned_ids

    # Dealership admin1 CANNOT retrieve d2 user by ID
    cross_detail = client.get(f"/api/v1/auth/users/{user_d2.id}/")
    assert cross_detail.status_code == 403

    # SUPER_ADMIN CAN access d2 user and create users for d2
    client.force_authenticate(user=super_admin)
    assert client.get(f"/api/v1/auth/users/{user_d2.id}/").status_code == 200

    # Object permission unit check
    perm = IsSameDealershipObjectPermission()

    class _Req:
        def __init__(self, u: User) -> None:
            self.user = u

    assert perm.has_object_permission(_Req(admin1), None, d1) is True  # type: ignore[arg-type]
    assert perm.has_object_permission(_Req(admin1), None, d2) is False  # type: ignore[arg-type]
    assert perm.has_object_permission(_Req(super_admin), None, d2) is True  # type: ignore[arg-type]
