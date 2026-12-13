# members/views.py
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseForbidden
from django.shortcuts import redirect, render
from django.utils.decorators import method_decorator
from django.views import View
from django.db import connection
from members.forms.add_member import AddMemberForm
from members.services.member_registration_service import MemberRegistrationService


@method_decorator(login_required(login_url="login"), name="dispatch")
class AddMemberView(View):
    """
    No auth check existed here at all — anyone could POST a new member
    into any tenant with zero credentials. Gated behind
    members.can_add_member (business_admin/branch_manager/loan_officer
    per tenant_accounts/policy/role_policy.py), matching the check
    already used elsewhere (e.g. AssignScoreView).
    """
    template_name = "tenants/add_member.html"

    def dispatch(self, request, *args, **kwargs):
        if not request.user.has_perm("members.can_add_member"):
            return HttpResponseForbidden("You do not have permission to add members.")
        return super().dispatch(request, *args, **kwargs)

    def get(self, request, *args, **kwargs):
        form = AddMemberForm(tenant=request.tenant)
        return render(request, self.template_name, {"form": form})

    def post(self, request, *args, **kwargs):
        form = AddMemberForm(request.POST, request.FILES, tenant=request.tenant)
        if form.is_valid():
            try:
                MemberRegistrationService.create_from_form(form, tenant=request.tenant)
                messages.success(request, "✅ Client added successfully!")
                return redirect("dashboard:members_list")
            except Exception as e:
                form.add_error(None, str(e))
        return render(request, self.template_name, {"form": form})
