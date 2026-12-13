# loans/services/action_approval.py
"""
Maker-checker for sensitive staff actions (see ActionApproval).

Each gated action has one executor below. The direct path (no approval
needed) and the approval path both call it, so an approved action does
exactly what the staff member would have done themselves — credited to the
staff member who submitted it, with the approver recorded alongside.

Views use hold_if_required(): it returns a 202 Response when the action was
held for approval, or None to go ahead.
"""
import datetime
import logging
from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import ValidationError as DRFValidationError
from rest_framework.response import Response

from loans.models.action_approval import ActionApproval
from loans.models.loan_audit_log import LoanAuditLog

logger = logging.getLogger("loans.action_approval")

Kind = ActionApproval.Kind
VERIFY = ("loans", "verify_actions")


class ApprovalError(Exception):
    pass


def _label(tenant_user):
    user = getattr(tenant_user, "user", None)
    return getattr(user, "email", None) or str(tenant_user or "")


def _gov():
    from settings.models.governance_settings import GovernanceSettings
    return GovernanceSettings.objects.only("approval_required_actions", "approvers_need_second_person").first()


def required_actions():
    gov = _gov()
    return set((gov.approval_required_actions or []) if gov else [])


def needs_approval(kind, tenant_user) -> bool:
    gov = _gov()
    if gov is None or kind not in (gov.approval_required_actions or []):
        return False
    if not (tenant_user and tenant_user.has_module_perm(*VERIFY)):
        return True
    # An approver (admins included) is held only under "No self-approval", and only
    # when someone else can approve it: approve() refuses one's own request, so with
    # no other approver (a new workspace with one admin) it would be stuck for good.
    return gov.approvers_need_second_person and _another_approver(tenant_user)


def _another_approver(tenant_user) -> bool:
    from tenant_accounts.models import TenantUser
    others = TenantUser.objects.filter(is_active=True).exclude(pk=tenant_user.pk).exclude(role="member")
    return any(u.has_module_perm(*VERIFY) for u in others.only("role", "permissions", "admin_restrictions"))


def _date(value):
    if not value:
        return None
    if isinstance(value, datetime.date):
        return value
    try:
        return datetime.date.fromisoformat(str(value))
    except ValueError:
        raise DjangoValidationError("Use YYYY-MM-DD for dates.")


def _flag(data, key, default=False):
    return str(data.get(key, default)).lower() in ("1", "true", "yes", "on")


# ── Executors: (approval-shaped ctx, actor TenantUser) → result dict ──────────

def _write_off(ctx, actor):
    from loans.services.write_off_service import write_off
    loan = write_off(ctx.loan, reason=ctx.payload.get("reason") or "", performed_by=_label(actor),
                     sub_status=ctx.payload.get("sub_status"))
    return {"loan_status": loan.loan_status, "written_off_amount": str(loan.written_off_amount)}


def _waive_penalty(ctx, actor):
    from loans.services import penalty_waiver
    rows = ctx.payload.get("rows")
    if rows is not None and not isinstance(rows, list):
        raise DjangoValidationError("rows must be a list of penalty row ids.")
    waived = penalty_waiver.waive(ctx.loan, row_ids=rows, reason=ctx.payload.get("reason"),
                                  waived_by=actor.full_name, stop_future=_flag(ctx.payload, "stop_future"))
    ctx.loan.refresh_from_db()
    return {"waived": str(waived), "outstanding_balance": str(ctx.loan.outstanding_balance)}


def _charge(ctx, actor):
    from loans.services import manual_charge
    p = ctx.payload
    manual_charge.charge(ctx.loan, kind=p.get("kind"), amount=p.get("amount"), reason=p.get("reason"),
                         date=_date(p.get("date")), charged_by=actor.full_name)
    ctx.loan.refresh_from_db()
    return {"outstanding_balance": str(ctx.loan.outstanding_balance)}


def _manual_disbursement(ctx, actor):
    from loans.services.disbursement_service import LoanDisbursementService
    loan = LoanDisbursementService.disburse(
        ctx.loan, enqueue=False, disbursement_date=ctx.payload.get("disbursement_date"),
        disbursed_by=actor, payment_reference=ctx.payload.get("payment_reference", ""),
        allow_unpaid_fee=bool(ctx.payload.get("allow_unpaid_fee")),
        payment_method=ctx.payload.get("payment_method") or "",
        payment_account=ctx.payload.get("payment_account") or "",
    )
    return {"loan_status": loan.loan_status}


def _collateral_item(ctx):
    from loans.models.loan_collateral import LoanCollateral
    item = LoanCollateral.objects.filter(pk=ctx.object_id, loan=ctx.loan).first()
    if item is None:
        raise DjangoValidationError("That collateral item no longer exists.")
    return item


def _collateral_sale(ctx, actor):
    from loans.services import collateral_sale
    d = ctx.payload
    item = collateral_sale.sell(
        _collateral_item(ctx), sold_on=_date(d.get("sold_on")) or timezone.localdate(),
        sale_price=d.get("sale_price"), sale_costs=d.get("sale_costs"),
        buyer_name=d.get("buyer_name", ""), buyer_phone=d.get("buyer_phone", ""), reference=d.get("reference", ""),
        apply_to_loan=_flag(d, "apply_to_loan", True), write_off_shortfall=_flag(d, "write_off_shortfall"),
        market_value=d.get("market_value"), market_value_source=d.get("market_value_source", ""),
        below_market_reason=d.get("below_market_reason", ""),
        is_admin=getattr(actor, "role", "") == "business_admin", performed_by=_label(actor),
    )
    return {"custody": item.custody, "sale_price": str(item.sale_price)}


def _collateral_release(ctx, actor):
    from loans.api.views.loan_records import LoanCollateralSerializer, _check_collateral
    item = _collateral_item(ctx)
    custom, item_type = _check_collateral(ctx.payload, item.loan, item)
    s = LoanCollateralSerializer(item, data=ctx.payload, partial=True)
    s.is_valid(raise_exception=True)
    s.save(custom_fields=custom, category=item_type)
    return {"custody": item.custody}


def _limit_change(ctx, actor):
    member = ctx.member
    fields = []
    for field in ("loan_limit", "credit_score"):
        if field in ctx.payload and ctx.payload[field] is not None:
            value = ctx.payload[field]
            setattr(member, field, Decimal(str(value)) if field == "loan_limit" else int(value))
            fields.append(field)
    if fields:
        member.save(update_fields=fields)
    return {f: str(getattr(member, f)) for f in fields}


def _rollover(ctx, actor):
    from loans.services.rollover_service import LoanRolloverService
    new_loan = LoanRolloverService.rollover(
        original_loan=ctx.loan, performed_by=_label(actor), notes=ctx.payload.get("notes", ""),
        override_interest_rate=ctx.payload.get("interest_rate"),
    )
    return {"new_loan_id": new_loan.pk, "new_loan_ref": new_loan.application_ref}


EXECUTORS = {
    Kind.WRITE_OFF: _write_off,
    Kind.WAIVE_PENALTY: _waive_penalty,
    Kind.CHARGE: _charge,
    Kind.MANUAL_DISBURSEMENT: _manual_disbursement,
    Kind.COLLATERAL_SALE: _collateral_sale,
    Kind.COLLATERAL_RELEASE: _collateral_release,
    Kind.LIMIT_CHANGE: _limit_change,
    Kind.ROLLOVER: _rollover,
}


class _Ctx:
    def __init__(self, *, loan=None, member=None, object_id=None, payload=None):
        self.loan, self.member, self.object_id, self.payload = loan, member, object_id, payload or {}


def run(kind, *, actor, loan=None, member=None, object_id=None, payload=None):
    """Do the action now (no approval). Raises Django/DRF ValidationError."""
    return EXECUTORS[kind](_Ctx(loan=loan, member=member, object_id=object_id, payload=payload), actor)


def _clean_payload(data):
    """JSON-safe copy of request data (no files)."""
    out = {}
    for key in data.keys():
        value = data.get(key) if not hasattr(data, "getlist") else (
            data.getlist(key) if len(data.getlist(key)) > 1 else data.get(key))
        if hasattr(value, "read"):
            continue
        out[key] = value if isinstance(value, (str, int, float, bool, list, dict, type(None))) else str(value)
    return out


def submit(kind, *, tenant_user, loan=None, member=None, object_id=None, payload=None, summary="", amount=None):
    payload = _clean_payload(payload or {})
    if ActionApproval.objects.filter(kind=kind, loan=loan, member=member, object_id=object_id,
                                     status=ActionApproval.Status.PENDING).exists():
        raise ApprovalError("The same action is already waiting for approval.")
    label = _label(tenant_user)
    with transaction.atomic():
        approval = ActionApproval.objects.create(
            kind=kind, loan=loan, member=member or (loan.applicant if loan else None), object_id=object_id,
            payload=payload, summary=summary[:300], amount=amount,
            submitted_by=tenant_user, submitted_by_label=label,
        )
        if loan is not None:
            LoanAuditLog.record(
                loan=loan, event_type=LoanAuditLog.EventType.ACTION_SUBMITTED,
                description=f"{approval.get_kind_display()} submitted for approval. {summary}".strip(),
                amount=amount, performed_by=label, metadata={"action_approval_id": approval.pk, "kind": kind},
            )
    return approval


def hold_if_required(request, kind, *, loan=None, member=None, object_id=None, payload=None, summary="",
                     amount=None):
    """A 202 Response if the action was held for approval; None to go ahead."""
    tenant_user = getattr(request.user, "tenant_profile", None)
    if not needs_approval(kind, tenant_user):
        return None
    try:
        approval = submit(kind, tenant_user=tenant_user, loan=loan, member=member, object_id=object_id,
                          payload=payload if payload is not None else request.data, summary=summary, amount=amount)
    except ApprovalError as exc:
        return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
    return Response({
        "pending_approval": True,
        "approval_id": approval.pk,
        "detail": f"{approval.get_kind_display()}: sent for approval. Nothing changes until it is approved.",
    }, status=status.HTTP_202_ACCEPTED)


def _messages(exc):
    if isinstance(exc, DjangoValidationError):
        return " ".join(exc.messages)
    detail = getattr(exc, "detail", exc)
    if isinstance(detail, dict):
        return " ".join(f"{k}: {v[0] if isinstance(v, list) else v}" for k, v in detail.items())
    if isinstance(detail, list):
        return " ".join(str(d) for d in detail)
    return str(detail)


def _locked(pk):
    # Lock only the approval row: Postgres can't lock the nullable side of the joins.
    approval = ActionApproval.objects.select_for_update(of=("self",)).select_related(
        "loan", "member", "submitted_by").filter(pk=pk).first()
    if approval is None:
        raise ApprovalError("Not found.")
    if approval.status != ActionApproval.Status.PENDING:
        raise ApprovalError(f"This was already {approval.get_status_display().lower()}.")
    return approval


def approve(pk, *, tenant_user, note=""):
    """Carry the action out as the staff member who submitted it."""
    label = _label(tenant_user)
    with transaction.atomic():
        approval = _locked(pk)
        if approval.submitted_by_id == tenant_user.pk:
            raise ApprovalError("You can't approve your own request. Another approver must check it.")
        if approval.submitted_by is None:
            raise ApprovalError("The staff member who submitted this no longer exists. Reject it and redo it.")
        try:
            with transaction.atomic():
                result = EXECUTORS[approval.kind](
                    _Ctx(loan=approval.loan, member=approval.member, object_id=approval.object_id,
                         payload=approval.payload), approval.submitted_by)
        except (DjangoValidationError, DRFValidationError) as exc:
            # Something changed since it was submitted (e.g. the loan was paid off).
            raise ApprovalError(f"Couldn't carry it out: {_messages(exc)}")

        approval.status = ActionApproval.Status.APPROVED
        approval.result = result or {}
        approval.reviewed_by, approval.reviewed_by_label = tenant_user, label
        approval.reviewed_at, approval.review_note = timezone.now(), (note or "")[:500]
        approval.save()
        if approval.loan_id:
            LoanAuditLog.record(
                loan=approval.loan, event_type=LoanAuditLog.EventType.ACTION_APPROVED,
                description=f"{approval.get_kind_display()} by {approval.submitted_by_label} approved by {label}.",
                amount=approval.amount, performed_by=label,
                metadata={"action_approval_id": approval.pk, "kind": approval.kind, "result": approval.result},
            )
    return approval


def reject(pk, *, tenant_user, reason):
    reason = (reason or "").strip()
    if not reason:
        raise ApprovalError("Give a reason so the staff member knows what to fix.")
    label = _label(tenant_user)
    with transaction.atomic():
        approval = _locked(pk)
        approval.status = ActionApproval.Status.REJECTED
        approval.reviewed_by, approval.reviewed_by_label = tenant_user, label
        approval.reviewed_at, approval.review_note = timezone.now(), reason[:500]
        approval.save()
        if approval.loan_id:
            LoanAuditLog.record(
                loan=approval.loan, event_type=LoanAuditLog.EventType.ACTION_REJECTED,
                description=f"{approval.get_kind_display()} by {approval.submitted_by_label} rejected. Reason: {reason}",
                amount=approval.amount, performed_by=label,
                metadata={"action_approval_id": approval.pk, "kind": approval.kind},
            )
    return approval
