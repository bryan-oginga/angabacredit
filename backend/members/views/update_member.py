from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseForbidden
from django.shortcuts import redirect, render, get_object_or_404
from django.utils.decorators import method_decorator
from django.views import View
from members.forms.update_member import UpdateMemberForm
from members.services.member_update_service import MemberUpdateService
from members.models.member import Member


@method_decorator(login_required(login_url="login"), name="dispatch")
class UpdateMemberView(View):
    """
    No auth check existed here at all — anyone could POST arbitrary
    credit_score/loan_limit/identification_document/financial_statement
    changes onto any member by ID, with zero credentials. Gated behind
    members.can_edit_member_financials (business_admin/branch_manager
    only per tenant_accounts/policy/role_policy.py) since this form
    edits exactly those financial fields.
    """
    template_name = "tenants/update_member.html"

    def dispatch(self, request, *args, **kwargs):
        if not request.user.has_perm("members.can_edit_member_financials"):
            return HttpResponseForbidden("You do not have permission to edit member financials.")
        return super().dispatch(request, *args, **kwargs)

    def get(self, request, member_id, *args, **kwargs):
        member = get_object_or_404(Member, id=member_id)
        form = UpdateMemberForm(instance=member, tenant=request.tenant)
        return render(request, self.template_name, {"form": form, "member": member})

    def post(self, request, member_id, *args, **kwargs):
        member = get_object_or_404(Member, id=member_id)
        form = UpdateMemberForm(
            request.POST,
            request.FILES,  # ✅ handle image uploads
            instance=member,
            tenant=request.tenant,
        )
        if form.is_valid():
            try:
                MemberUpdateService.update_from_form(form, tenant=request.tenant)
                messages.success(request, "✅ Client updated successfully!")
                return redirect("dashboard:members_list")
            except Exception as e:
                form.add_error(None, str(e))
        return render(request, self.template_name, {"form": form, "member": member})
