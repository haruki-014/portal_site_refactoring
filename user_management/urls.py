from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import (
    UserViewSet,
    PasswordResetRequestView,
    PasswordResetVerifyView,
    PasswordResetConfirmView,
)
router = DefaultRouter()
router.register(r'', UserViewSet, basename="user")

urlpatterns = [

    # パスワードリセット系
    path("password/reset/", PasswordResetRequestView.as_view(), name="password_reset"),
    path("password/verify/", PasswordResetVerifyView.as_view(), name="password_verify"),
    path("password/confirm/", PasswordResetConfirmView.as_view(), name="password_confirm"),

    # ユーザー管理
    path("", include(router.urls)),
]