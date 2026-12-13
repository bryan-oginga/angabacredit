from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import ProtectedError
from django.http import HttpResponseForbidden
from django.views.decorators.http import require_POST
from django.shortcuts import get_object_or_404, redirect
from members.models.member import Member


@login_required(login_url="login")
@require_POST
def delete_member_view(request, member_id):
    tenant_user = getattr(request.user, "tenant_profile", None)
    if not tenant_user or tenant_user.role != "business_admin":
        return HttpResponseForbidden("You do not have permission to delete members.")

    member = get_object_or_404(Member, id=member_id)
    try:
        member.delete()
    except ProtectedError:
        # member has ledger entries and/or loans (PROTECT) — financial
        # history must never be silently destroyed by a member delete.
        messages.error(
            request,
            f"Client {member.membership_number} cannot be deleted: "
            "they have loan or ledger records on file.",
        )
        return redirect('dashboard:members_list')
    return redirect('dashboard:members_list')
