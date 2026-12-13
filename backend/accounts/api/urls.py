from django.urls import path
from accounts.api.views.login import LoginView, LoginOTPVerifyView
from accounts.api.views.logout import LogoutView
from accounts.api.views.identity_login import IdentityLoginView
from accounts.api.views import pin_login
from accounts.api.views.mobile_account import (
    DeleteAccountView,
    MemberJoinRequestView,
    PasswordResetOTPConfirmView,
    PasswordResetOTPRequestView,
)
from accounts.api.views.token_refresh import TenantTokenRefreshView
from accounts.api.views.profile import UserProfileView
from accounts.api.views.password import (
    
    PasswordChangeView,
    PasswordResetRequestView,
    PasswordResetConfirmView,
)

urlpatterns = [
    path("login/", LoginView.as_view()),
    path("login/verify-otp/", LoginOTPVerifyView.as_view()),
    # Mobile app (no tenant subdomain — called with X-Tenant: public)
    path("identity-login/", IdentityLoginView.as_view()),
    path("pin/start/", pin_login.PinStartView.as_view()),
    path("pin/verify/", pin_login.PinVerifyView.as_view()),
    path("pin/set/", pin_login.PinSetView.as_view()),
    path("pin/login/", pin_login.PinLoginView.as_view()),
    path("pin/reverify/", pin_login.PinReverifyView.as_view()),
    path("pin/login-phone/", pin_login.PinPhoneLoginView.as_view()),
    path("pin/enroll/", pin_login.PinEnrollView.as_view()),
    path("password/reset-otp/request/", PasswordResetOTPRequestView.as_view()),
    path("password/reset-otp/confirm/", PasswordResetOTPConfirmView.as_view()),
    path("delete-account/", DeleteAccountView.as_view()),
    path("join/", MemberJoinRequestView.as_view()),
    path("token/refresh/", TenantTokenRefreshView.as_view()),
    path("logout/", LogoutView.as_view()),
    path("profile/", UserProfileView.as_view()),
    path("password/change/", PasswordChangeView.as_view()),
    path("password/reset/", PasswordResetRequestView.as_view()),
    path("password/reset/confirm/", PasswordResetConfirmView.as_view()),
]
