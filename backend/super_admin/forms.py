# super_admin/forms.py
from django import forms
from django.contrib.auth.forms import AuthenticationForm


class GlobalUserLoginForm(AuthenticationForm):
    username = forms.EmailField(label="Email", widget=forms.EmailInput(attrs={"autofocus": True}))

    # Honeypot — rendered off-screen in templates/admin/login.html, never
    # visible to a real user. Any non-empty value on submit means the form
    # was filled in blindly by a script, not typed by a human. Named/labeled
    # "website" deliberately — NOT anything email/confirm-shaped, which
    # Chrome's autofill heuristics matched against the real email field and
    # silently filled on every login, 401ing every real super-admin. That
    # rename alone wasn't enough for the equivalent React login pages
    # (Chrome's targeting there is mostly positional, not name-based), so
    # the template now also renders this OUTSIDE the <form> entirely —
    # form="super-admin-login-form" is what still submits it as part of
    # that form despite living outside its DOM boundary.
    hp_website = forms.CharField(
        required=False, label="",
        widget=forms.TextInput(attrs={"form": "super-admin-login-form"}),
    )

    def clean(self):
        honeypot = self.cleaned_data.get("hp_website")
        if honeypot:
            self._alert_honeypot()
            raise self.get_invalid_login_error()
        return super().clean()

    def _alert_honeypot(self):
        from lendpoint.common.security_alerts import SecurityAlertService
        from publicaudit.utils import get_client_ip, log_audit

        ip = get_client_ip(self.request) if self.request is not None else None
        username = self.cleaned_data.get("username")

        try:
            log_audit(
                category="auth", action="honeypot_triggered", request=self.request,
                metadata={"success": False, "attempted_username": username},
            )
        except Exception:
            pass

        SecurityAlertService.alert(
            "Super-admin login honeypot triggered",
            f"Hidden form field was filled in on /super-admin/login/ — "
            f"almost certainly a bot. IP={ip} attempted_username={username}",
            key=ip or "unknown",
        )
