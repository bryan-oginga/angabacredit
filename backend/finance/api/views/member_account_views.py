"""
Member accounts — money held for a client outside their loans.

  /api/v1/finance/account-types/            GET list (any staff) · POST create (business admin)
  /api/v1/finance/account-types/<id>/       PATCH rename / (de)activate (business admin)
  /api/v1/finance/member-accounts/<member>/ GET the client's accounts + recent entries (members.view)

Moving money between accounts goes through Reconciliation
(finance/services/reconciliation_service.py). Rules: finance/services/member_accounts.py.
"""
import re
from decimal import Decimal

from django.db.models import Count, Sum
from rest_framework.permissions import SAFE_METHODS, BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from finance.models.member_wallet import MemberAccountType, MemberWalletAccount, WalletLedgerEntry
from finance.services import reconciliation_service as recon
from finance.services.member_accounts import DEFAULT_LABEL
from lendpoint.common.permissions.base import HasTenantProfile, IsAuthenticated, IsStaff
from lendpoint.common.scoping import scope_members
from tenant_accounts.permissions.base import can

CODE_RE = re.compile(r"^[A-Z0-9]{2,10}$")


def _money(v):
    return str(Decimal(v or 0).quantize(Decimal("0.01")))


class AdminWrites(BasePermission):
    """Anyone on staff can read the list; only a business admin sets account types up (organisation settings)."""
    message = "Only a business admin can set up account types."

    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return True
        tenant_user = getattr(request.user, "tenant_profile", None)
        return tenant_user is not None and tenant_user.role == "business_admin"


def type_json(t, totals=None):
    held = (totals or {}).get(t.pk, {})
    return {
        "id": t.pk, "name": t.name, "code": t.code, "description": t.description, "is_active": t.is_active,
        "accounts": held.get("n", 0), "total_balance": _money(held.get("total")),
    }


def _clean(data, instance=None):
    """Validated (name, code, description) from the request, or raises ValueError."""
    name = (data.get("name", instance.name if instance else "") or "").strip()
    code = "".join((data.get("code", instance.code if instance else "") or "").split()).upper().lstrip("#")
    description = (data.get("description", instance.description if instance else "") or "").strip()
    if not name:
        raise ValueError("Give the account a name, e.g. Repossession.")
    if not CODE_RE.match(code):
        raise ValueError("The code is 2–10 letters or digits, e.g. REPO — clients type it after '#' on the paybill.")
    clash = MemberAccountType.objects.filter(code__iexact=code)
    if instance is not None:
        clash = clash.exclude(pk=instance.pk)
    if clash.exists():
        raise ValueError(f"Another account already uses the code {code}.")
    return name[:80], code, description[:255]


class AccountTypeListView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, IsStaff, AdminWrites]

    def get(self, request):
        totals = {
            r["account_type"]: r for r in MemberWalletAccount.objects.filter(account_type__isnull=False)
            .values("account_type").annotate(total=Sum("balance"), n=Count("id"))
        }
        return Response({"results": [type_json(t, totals) for t in MemberAccountType.objects.all()],
                         "default_label": DEFAULT_LABEL})

    def post(self, request):
        try:
            name, code, description = _clean(request.data)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=400)
        t = MemberAccountType.objects.create(name=name, code=code, description=description)
        return Response(type_json(t), status=201)


class AccountTypeDetailView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, IsStaff, AdminWrites]

    def patch(self, request, pk):
        t = MemberAccountType.objects.filter(pk=pk).first()
        if t is None:
            return Response({"detail": "Not found."}, status=404)
        try:
            t.name, t.code, t.description = _clean(request.data, instance=t)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=400)
        if "is_active" in request.data:
            t.is_active = bool(request.data.get("is_active"))
        t.save()
        return Response(type_json(t))


class MemberAccountsView(APIView):
    """A client's accounts: Client balance first, then each account type (opened or not)."""
    permission_classes = [IsAuthenticated, HasTenantProfile, can("members", "view")]

    def get(self, request, member_id):
        from members.models import Member
        member = scope_members(Member.objects.filter(pk=member_id), request.user.tenant_profile).first()
        if member is None:
            return Response({"detail": "Not found."}, status=404)

        wallets = {w.account_type_id: w for w in MemberWalletAccount.objects.filter(member=member).order_by("pk")}
        rows = []
        for t in [None, *MemberAccountType.objects.all()]:
            w = wallets.get(t.pk if t else None)
            if t is not None and not t.is_active and (w is None or not w.balance):
                continue  # retired type the client never used
            entries = []
            if w is not None:
                entries = [{
                    "id": e.pk, "date": e.transaction_date, "type": e.transaction_type, "amount": _money(e.amount),
                    "balance_after": _money(e.balance_after), "description": e.description,
                    "receipt": e.mpesa_receipt or e.reference or "",
                } for e in WalletLedgerEntry.objects.filter(account=w).order_by("-transaction_date", "-pk")[:50]]
            rows.append({
                "account_type": None if t is None else {"id": t.pk, "name": t.name, "code": t.code,
                                                        "is_active": t.is_active},
                "label": t.name if t else DEFAULT_LABEL,
                "account_number": w.account_number if w else None,
                "balance": _money(w.balance if w else 0),
                "available": _money(recon.wallet_available(member, account_type=t)),
                "total_in": _money(w.total_credits if w else 0),
                "total_out": _money(w.total_debits if w else 0),
                "paybill_account": f"{member.id_number}#{t.code}" if t and member.id_number else None,
                "entries": entries,
            })
        return Response({"member": {"id": member.pk, "name": member.full_name, "id_number": member.id_number},
                         "accounts": rows})
