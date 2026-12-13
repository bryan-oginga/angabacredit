# members/views.py
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseForbidden
from django.views.decorators.http import require_POST
from django.core.exceptions import ValidationError
from django.contrib import messages
from django.shortcuts import get_object_or_404,redirect

from members.models.member import Member


@login_required(login_url="login")
@require_POST
def member_activation_view(request, member_id):
    tenant_user = getattr(request.user, "tenant_profile", None)
    if not tenant_user or tenant_user.role not in ("business_admin", "branch_manager"):
        return HttpResponseForbidden("You do not have permission to activate members.")

    member = get_object_or_404(Member, id=member_id)

    try:
        if not member.is_activated:
            member.is_activated = True
            member.save()
            messages.success(request, f"Client {member.membership_number} activation successful.")
        else:
            messages.warning(request, f"Client {member.membership_number} is already activated.")

        return redirect('dashboard:members_list')

    except ValidationError as e:
        messages.error(request, f"Validation failed: {e}")
       