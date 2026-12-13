"""
Turn model changes into webhook events. Hooked on the models themselves
(not on any one view) so events fire whichever channel caused them —
staff screens, M-Pesa callbacks, the USSD menu, Celery jobs or the partner
API itself.
"""
from django.db.models.signals import post_init, post_save
from django.dispatch import receiver

from finance.models.general_ledger import GeneralLedger
from loans.models.loan_application import LoanApplication
from loans.models.loan_collateral import LoanCollateral
from members.models.member import Member
from partner_api.webhooks import emit

S = LoanApplication.LoanStatus
LOAN_STATUS_EVENTS = {
    S.APPROVED: "loan.approved",
    S.REJECTED: "loan.rejected",
    S.DISBURSEMENT_FAILED: "loan.disbursement_failed",
    S.CLOSED: "loan.closed",
    S.WRITTEN_OFF: "loan.written_off",
}
# Manual disbursement and the B2C callback both move a loan straight to
# Active, so "disbursed" is any move from pre-disbursement into a live state.
PRE_DISBURSEMENT = {S.APPROVED, S.DISBURSING, S.DISBURSEMENT_FAILED}
DISBURSED_STATES = {S.DISBURSED, S.ACTIVE}
REPAYMENT_TYPES = {GeneralLedger.TransactionType.REPAYMENT, GeneralLedger.TransactionType.MANUAL_REPAYMENT}


# __dict__.get, not attribute access: on a .only()/.defer() queryset the
# field may be deferred, and touching it here would cost a query per row.

@receiver(post_init, sender=LoanApplication)
def _remember_loan_state(sender, instance, **kwargs):
    instance._webhook_state = (instance.__dict__.get("loan_status"), instance.__dict__.get("is_overdue"))


@receiver(post_save, sender=LoanApplication)
def _loan_events(sender, instance, created, **kwargs):
    old_status, old_overdue = getattr(instance, "_webhook_state", (None, None))
    new_status, new_overdue = instance.__dict__.get("loan_status"), instance.__dict__.get("is_overdue")
    instance._webhook_state = (new_status, new_overdue)

    if created:
        emit("loan.created", "loan", instance.pk)
        return
    if new_status is not None and new_status != old_status:
        if new_status in LOAN_STATUS_EVENTS:
            emit(LOAN_STATUS_EVENTS[new_status], "loan", instance.pk)
        elif new_status in DISBURSED_STATES and old_status in PRE_DISBURSEMENT:
            emit("loan.disbursed", "loan", instance.pk)
    if new_overdue and old_overdue is False:
        emit("loan.overdue", "loan", instance.pk)


@receiver(post_init, sender=Member)
def _remember_member_state(sender, instance, **kwargs):
    instance._webhook_activated = instance.__dict__.get("is_activated")


@receiver(post_save, sender=Member)
def _member_events(sender, instance, created, **kwargs):
    was_active = getattr(instance, "_webhook_activated", None)
    now_active = instance.__dict__.get("is_activated")
    instance._webhook_activated = now_active

    if created:
        emit("member.created", "member", instance.pk)
    if now_active and was_active is False:
        emit("member.activated", "member", instance.pk)


@receiver(post_save, sender=GeneralLedger)
def _repayment_events(sender, instance, created, **kwargs):
    if created and instance.transaction_type in REPAYMENT_TYPES:
        emit("repayment.received", "repayment", instance.pk)


# Custody moves a lender's site cares about (the item came in, went to sale, was sold, went back).
CUSTODY_EVENTS = {
    LoanCollateral.Custody.REPOSSESSED: "collateral.repossessed",
    LoanCollateral.Custody.SOLD: "collateral.sold",
    LoanCollateral.Custody.RELEASED: "collateral.released",
}


@receiver(post_init, sender=LoanCollateral)
def _remember_collateral_state(sender, instance, **kwargs):
    instance._webhook_custody = instance.__dict__.get("custody")


@receiver(post_save, sender=LoanCollateral)
def _collateral_events(sender, instance, created, **kwargs):
    old = getattr(instance, "_webhook_custody", None)
    new = instance.__dict__.get("custody")
    instance._webhook_custody = new
    if created:
        emit("collateral.added", "collateral", instance.pk)
        return
    if new is not None and new != old and new in CUSTODY_EVENTS:
        emit(CUSTODY_EVENTS[new], "collateral", instance.pk)

