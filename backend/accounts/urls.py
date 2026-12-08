"""Authentication and user-management URL routes."""

from django.urls import path

from accounts.views import (
    AdminUserDetailView,
    AdminUserListCreateView,
    LoginView,
    LogoutView,
    MeView,
    PasswordResetConfirmView,
    PasswordResetRequestView,
    RefreshTokenView,
)

urlpatterns = [
    path("login/", LoginView.as_view(), name="auth-login"),
    path("refresh/", RefreshTokenView.as_view(), name="auth-refresh"),
    path("logout/", LogoutView.as_view(), name="auth-logout"),
    path("me/", MeView.as_view(), name="auth-me"),
    path("password-reset/", PasswordResetRequestView.as_view(), name="auth-password-reset"),
    path(
        "password-reset/confirm/",
        PasswordResetConfirmView.as_view(),
        name="auth-password-reset-confirm",
    ),
    path("users/", AdminUserListCreateView.as_view(), name="auth-user-list-create"),
    path("users/<uuid:pk>/", AdminUserDetailView.as_view(), name="auth-user-detail"),
]
