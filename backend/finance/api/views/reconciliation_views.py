"""
/api/v1/finance/reconciliation/... — the Reconciliation screen.

Reading: business admins, branch managers and auditors. Moving money:
business admins and branch managers; approving: another business admin.
Moves themselves: finance.services.reconciliation_service.
"""
from decimal import Decimal, InvalidOperation

from django.db.models import Q, Sum
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from finance.models.general_ledger import GeneralLedger
from finance.models.member_wallet import MemberAccountType, MemberWalletAccount
from finance.models.reconciliation import ReconciliationAction, ReconciliationSettings, SuspenseItem
from finance.services import reconciliation_service as recon
from lendpoint.common.permissions.base import HasTenantProfile, IsAuthenticated, requires_feature
from lendpoint.common.scoping import GL_LOOKUPS, scope_request

MEMBER_LOOKUPS = {"branch_lookup": "tenant_user__branch", "officer_lookup": None}
LOAN_LOOKUPS = {"branch_lookup": "branch", "officer_lookup": "assigned_officer"}


class CanReadReconciliation(BasePermission):
    """Reading needs reconciliation.view; matching, refunds and settings need reconciliation.reconcile."""
    def has_permission(self, request, view):
        tenant_user = getattr(request.user, "tenant_profile", None)
        if tenant_user is None:
            return False
        action = "view" if request.method in ("GET", "HEAD", "OPTIONS") else "reconcile"
        return tenant_user.has_module_perm("reconciliation", action)


class _ReconView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, CanReadReconciliation,
                          requires_feature("reconciliation")]

    @property
    def me(self):
        return self.request.user.tenant_profile


def _money(v):
    return str(Decimal(v or 0).quantize(Decimal("0.01")))


def _member_json(m):
    if m is None:
        return None
    return {"id": m.pk, "name": m.full_name, "membership_number": m.membership_number,
            "id_number": m.id_number or "", "phone": getattr(m.tenant_user, "phone_number", "") or ""}


def _open_loans(member):
    from loans.models.loan_application import LoanApplication
    loans = LoanApplication.objects.filter(applicant=member, loan_status__in=recon.OPEN_LOAN_STATUSES)
    return [{"id": l.pk, "ref": l.application_ref, "outstanding": _money(l.outstanding_balance),
             "status": l.loan_status} for l in loans.order_by("-disbursement_date")]


def _type_json(t):
    return None if t is None else {"id": t.pk, "name": t.name, "code": t.code}


def _item_json(item):
    from finance.services.member_accounts import split_account_code
    meant_for = split_account_code(item.account_reference)[1] if item.account_reference else None
    return {
        # "30111222#REPO" → the client meant their Repossession account
        "suggested_account_type": _type_json(meant_for),
        "id": item.pk, "source": item.source, "source_label": item.get_source_display(),
        "status": item.status, "amount": _money(item.amount), "received_at": item.received_at,
        "receipt": item.receipt, "payer_phone": item.payer_phone, "payer_name": item.payer_name,
        "account_reference": item.account_reference,
        # Which paybill/till it was paid into — tenants can have several.
        "paybill": (item.c2b_transaction.business_short_code or None) if item.c2b_transaction_id else None,
        "original_member": _member_json(item.original_member),
        "allocated_member": _member_json(item.allocated_member),
        "allocated_loan": item.allocated_loan.application_ref if item.allocated_loan_id else None,
        "resolved_at": item.resolved_at, "resolution_note": item.resolution_note,
    }


Kind = ReconciliationAction.Kind


def _account_name(t):
    from finance.services.member_accounts import label
    return label(t)


def _action_json(a):
    who = lambda u: u.full_name if u else None  # noqa: E731
    return {
        "id": a.pk, "kind": a.kind, "kind_label": a.get_kind_display(), "status": a.status,
        "amount": _money(a.amount), "reason": a.reason, "result": a.result,
        "requested_by": who(a.requested_by), "requested_by_id": a.requested_by_id, "requested_at": a.requested_at,
        "decided_by": who(a.decided_by), "decided_at": a.decided_at, "decision_note": a.decision_note,
        "from_member": _member_json(a.from_member), "to_member": _member_json(a.to_member),
        "to_loan": a.to_loan.application_ref if a.to_loan_id else None,
        "from_account": _account_name(a.from_account_type) if a.kind in recon.WALLET_OUT_KINDS else None,
        "to_account": _account_name(a.to_account_type) if a.kind in (
            Kind.ALLOCATE_TO_WALLET, Kind.WALLET_TO_WALLET, Kind.REPAYMENT_TO_ACCOUNT) else None,
        "suspense_item": a.suspense_item_id, "receipt": a.suspense_item.receipt if a.suspense_item_id else
        (a.ledger_entry.mpesa_receipt or a.ledger_entry.reference if a.ledger_entry_id else None),
        "refund_method": a.refund_method,
    }


class ReconciliationSummaryView(_ReconView):
    def get(self, request):
        recon.sync_unmatched_mpesa()
        open_items = SuspenseItem.objects.filter(status__in=[SuspenseItem.Status.OPEN, SuspenseItem.Status.PENDING])
        wallets = scope_request(MemberWalletAccount.objects.filter(balance__gt=0), request,
                                branch_lookup="member__tenant_user__branch", officer_lookup=None)
        settings = ReconciliationSettings.get()
        return Response({
            "unmatched_count": open_items.count(),
            "unmatched_total": _money(open_items.aggregate(t=Sum("amount"))["t"]),
            "balances_count": wallets.count(),
            "balances_total": _money(wallets.aggregate(t=Sum("balance"))["t"]),
            "pending_count": ReconciliationAction.objects.filter(status=ReconciliationAction.Status.PENDING).count(),
            "require_approval": settings.require_approval,
            "approval_threshold": _money(settings.approval_threshold),
            "can_act": self.me.has_module_perm("reconciliation", "reconcile"),
            "can_record_capital": self.me.role == "business_admin",
            "can_approve": self.me.role == "business_admin",
            "me": self.me.pk,
        })


class UnmatchedListView(_ReconView):
    def get(self, request):
        recon.sync_unmatched_mpesa()
        state = request.query_params.get("state", "open")
        qs = SuspenseItem.objects.select_related(
            "original_member__tenant_user", "allocated_member__tenant_user", "allocated_loan",
            "c2b_transaction")
        if state == "open":
            qs = qs.filter(status__in=[SuspenseItem.Status.OPEN, SuspenseItem.Status.PENDING])
        else:
            qs = qs.filter(status__in=[SuspenseItem.Status.ALLOCATED, SuspenseItem.Status.REFUNDED,
                                       SuspenseItem.Status.CAPITAL])
        q = (request.query_params.get("search") or "").strip()
        if q:
            qs = qs.filter(Q(receipt__icontains=q) | Q(payer_phone__icontains=q) | Q(payer_name__icontains=q)
                           | Q(account_reference__icontains=q))
        return Response({"results": [_item_json(i) for i in qs[:200]]})


class UnmatchedDetailView(_ReconView):
    def get(self, request, pk):
        item = SuspenseItem.objects.filter(pk=pk).first()
        if item is None:
            return Response({"detail": "Not found."}, status=404)
        suggestions = [{"member": _member_json(m), "why": why, "loans": _open_loans(m),
                        "balance": _money(recon.wallet_available(m))}
                       for m, why in recon.suggest_members(item)]
        return Response({**_item_json(item), "suggestions": suggestions})


class MemberLookupView(_ReconView):
    """Pick a member (and one of their loans) for a move."""
    def get(self, request):
        from members.models import Member
        q = (request.query_params.get("q") or "").strip()
        if len(q) < 2:
            return Response({"results": []})
        qs = Member.objects.select_related("tenant_user").filter(
            Q(tenant_user__first_name__icontains=q) | Q(tenant_user__last_name__icontains=q)
            | Q(membership_number__icontains=q) | Q(id_number__icontains=q) | Q(tenant_user__phone_number__icontains=q)
        )
        qs = scope_request(qs, request, **MEMBER_LOOKUPS)[:15]
        return Response({"results": [{**_member_json(m), "loans": _open_loans(m),
                                      "balance": _money(recon.wallet_available(m))} for m in qs]})


class BalancesView(_ReconView):
    def get(self, request):
        qs = MemberWalletAccount.objects.select_related("member__tenant_user").filter(balance__gt=0)
        qs = scope_request(qs, request, branch_lookup="member__tenant_user__branch", officer_lookup=None)
        q = (request.query_params.get("search") or "").strip()
        if q:
            qs = qs.filter(Q(member__tenant_user__first_name__icontains=q) | Q(member__tenant_user__last_name__icontains=q)
                           | Q(member__membership_number__icontains=q) | Q(member__id_number__icontains=q))
        account_type = request.query_params.get("account_type")
        if account_type == "default":
            qs = qs.filter(account_type__isnull=True)
        elif account_type:
            qs = qs.filter(account_type_id=account_type)
        rows = []
        for w in qs.select_related("account_type").order_by("-balance")[:200]:
            rows.append({"id": w.pk, "member": _member_json(w.member), "balance": _money(w.balance),
                         "account_type": _type_json(w.account_type), "account_label": _account_name(w.account_type),
                         "available": _money(recon.wallet_available(w.member, account_type=w.account_type)),
                         "loans": _open_loans(w.member)})
        return Response({"results": rows})


class RepaymentsView(_ReconView):
    """Repayments that can be reversed or moved — newest first, searchable."""
    def get(self, request):
        qs = GeneralLedger.objects.select_related("member__tenant_user", "loan_application").filter(
            transaction_type__in=recon.REPAYMENT_TYPES, entry_type=GeneralLedger.EntryType.CREDIT,
            loan_application__isnull=False,
        )
        qs = scope_request(qs, request, **GL_LOOKUPS)
        # ?id=<ledger entry> — one repayment, for the Move menu on Finance → Repayments and the loan statement.
        one = request.query_params.get("id")
        if one:
            qs = qs.filter(pk=int(one)) if str(one).isdigit() else qs.none()
        q = (request.query_params.get("search") or "").strip()
        if q:
            qs = qs.filter(Q(mpesa_receipt__icontains=q) | Q(reference__icontains=q)
                           | Q(loan_application__application_ref__icontains=q)
                           | Q(member__tenant_user__first_name__icontains=q)
                           | Q(member__tenant_user__last_name__icontains=q))
        rows = list(qs.order_by("-transaction_date", "-id")[:100])
        reversed_ids = set(SuspenseItem.objects.filter(reversed_entry__in=rows).values_list("reversed_entry_id", flat=True))
        pending_ids = set(ReconciliationAction.objects.filter(
            ledger_entry__in=rows, status=ReconciliationAction.Status.PENDING).values_list("ledger_entry_id", flat=True))
        # Each member's open loans, in one query — where a repayment can be moved to.
        from loans.models.loan_application import LoanApplication
        open_loans = {}
        for l in LoanApplication.objects.filter(applicant_id__in={g.member_id for g in rows},
                                                loan_status__in=recon.OPEN_LOAN_STATUSES).order_by("-disbursement_date"):
            open_loans.setdefault(l.applicant_id, []).append(
                {"id": l.pk, "ref": l.application_ref, "outstanding": _money(l.outstanding_balance), "status": l.loan_status})
        return Response({"results": [{
            "other_loans": [l for l in open_loans.get(g.member_id, []) if l["id"] != g.loan_application_id],
            "id": g.pk, "date": g.transaction_date, "amount": _money(g.amount),
            "receipt": g.mpesa_receipt or g.reference or "", "description": g.description,
            "member": _member_json(g.member), "loan": g.loan_application.application_ref,
            "loan_status": g.loan_application.loan_status,
            "state": "reversed" if g.pk in reversed_ids else ("pending" if g.pk in pending_ids else "ok"),
        } for g in rows]})


def _parse_amount(raw):
    if raw in (None, ""):
        return None
    try:
        return Decimal(str(raw))
    except InvalidOperation:
        raise recon.ReconciliationError("Enter a valid amount.")


class ActionsView(_ReconView):
    def get(self, request):
        qs = ReconciliationAction.objects.select_related(
            "requested_by", "decided_by", "from_member__tenant_user", "to_member__tenant_user", "to_loan",
            "suspense_item", "ledger_entry", "from_account_type", "to_account_type")
        status = request.query_params.get("status")
        if status:
            qs = qs.filter(status=status)
        return Response({"results": [_action_json(a) for a in qs[:200]]})

    def post(self, request):
        from loans.models.loan_application import LoanApplication
        from members.models import Member
        d = request.data

        def pick(model, key):
            value = d.get(key)
            if value in (None, ""):
                return None
            obj = model.objects.filter(pk=value).first()
            if obj is None:
                raise recon.ReconciliationError("Something you picked no longer exists — refresh and try again.")
            return obj

        try:
            action = recon.request_action(
                kind=d.get("kind"), amount=_parse_amount(d.get("amount")), reason=d.get("reason"),
                requested_by=self.me,
                suspense_item=pick(SuspenseItem, "suspense_item"),
                ledger_entry=pick(GeneralLedger, "ledger_entry"),
                from_member=pick(Member, "from_member"),
                to_member=pick(Member, "to_member"),
                to_loan=pick(LoanApplication, "to_loan"),
                from_account_type=pick(MemberAccountType, "from_account_type"),
                to_account_type=pick(MemberAccountType, "to_account_type"),
                refund_method=(d.get("refund_method") or "").upper(),
            )
        except recon.ReconciliationError as exc:
            return Response({"detail": str(exc)}, status=400)
        message = action.result if action.status == ReconciliationAction.Status.DONE else \
            "Sent for approval — another business admin needs to approve it."
        return Response({"detail": message, "action": _action_json(action)}, status=201)


class ActionDecisionView(_ReconView):
    def post(self, request, pk, decision):
        action = ReconciliationAction.objects.filter(pk=pk).first()
        if action is None or decision not in ("approve", "reject"):
            return Response({"detail": "Not found."}, status=404)
        note = (request.data.get("note") or "").strip()
        try:
            if decision == "approve":
                action = recon.approve(action, self.me, note)
                message = action.result
            else:
                action = recon.reject(action, self.me, note)
                message = "Request turned down."
        except recon.ReconciliationError as exc:
            return Response({"detail": str(exc)}, status=400)
        return Response({"detail": message, "action": _action_json(action)})


class ReconciliationSettingsView(_ReconView):
    def patch(self, request):
        if self.me.role != "business_admin":
            return Response({"detail": "Only a business admin can change this."}, status=403)
        settings = ReconciliationSettings.get()
        if "require_approval" in request.data:
            settings.require_approval = bool(request.data.get("require_approval"))
        if "approval_threshold" in request.data:
            try:
                threshold = _parse_amount(request.data.get("approval_threshold")) or Decimal("0")
            except recon.ReconciliationError as exc:
                return Response({"detail": str(exc)}, status=400)
            if threshold < 0:
                return Response({"detail": "The threshold can't be negative."}, status=400)
            settings.approval_threshold = threshold
        settings.save()
        return Response({"require_approval": settings.require_approval,
                         "approval_threshold": _money(settings.approval_threshold)})
