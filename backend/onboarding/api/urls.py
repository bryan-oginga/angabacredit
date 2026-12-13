from django.urls import path
from .views.wizard_view import WizardRecommendView
from .views.signup_view import PublicSignupView
from .views.verify_email_view import VerifyEmailView
from .views.set_password_view import SetPasswordView

urlpatterns = [
    path("wizard/",       WizardRecommendView.as_view(), name="onboarding-wizard"),
    path("signup/",       PublicSignupView.as_view(),    name="onboarding-signup"),
    path("verify-email/", VerifyEmailView.as_view(),     name="onboarding-verify-email"),
    path("set-password/", SetPasswordView.as_view(),     name="onboarding-set-password"),
]
