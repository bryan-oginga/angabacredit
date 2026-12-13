# integrations/views/c2b_callback.py
import json
import logging
from decimal import Decimal
from datetime import datetime

from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.utils.decorators import method_decorator
from django.views import View
from django.db import transaction
from django.utils.timezone import make_aware
from django_tenants.utils import schema_context

from clients.models.client import Client

logger = logging.getLogger("integrations.c2b_callback")


@method_decorator(csrf_exempt, name="dispatch")
class MpesaConfirmationView(View):
    """
    M-Pesa C2B Confirmation Handler.

    Flow:
      1. Validate tenant from slug
      2. Parse and persist MpesaC2BTransaction (idempotent via update_or_create)
      3. Route (_route — STK push echoes first, then
         loans.services.repayment_allocation.open_loan_for_payment):
           - BillRefNumber == an open loan's ref (e.g. LN26006) → that loan
           - BillRefNumber == national ID, membership number or a phone
             (0712…/0112…/254…/+254…), or MSISDN == the member's phone or
             Safaricom's SHA-256 hash of it → the first of that member's open
             loans in the organisation's repayment order
           - otherwise (no match, several members match, no open loan)
             → left unallocated. The MpesaC2BTransaction row is already
               persisted, so the payment isn't lost — it sits on
               Reconciliation → Unmatched payments for staff.
    """

    # Where the cash lands in the books, and how the ledger describes it.
    # KopoKopoC2BRouter (integrations.services.kopokopo_payments) reuses this
    # routing for Kopo Kopo till payments with its own values.
    ledger_origin = "mpesa_c2b_callback"
    channel_label = "M-Pesa C2B"

    def dispatch(self, request, *args, **kwargs):
        if request.method in ("HEAD", "GET"):
            return JsonResponse({"ResultCode": 0, "ResultDesc": "Endpoint active"})
        return super().dispatch(request, *args, **kwargs)

    def post(self, request, schema_slug, *args, **kwargs):
        logger.info("=" * 80)
        logger.info("[C2B Confirmation] NEW CALLBACK | tenant: %s", schema_slug)

        from integrations.utils.mpesa_helpers import get_callback_source_ip, log_callback_source_ip
        from_safaricom = log_callback_source_ip(request, "C2B Confirmation", schema_slug)
        from integrations.utils.mpesa_helpers import callback_token_ok
        if not callback_token_ok("C2B Confirmation", schema_slug, kwargs.get("token")):
            return JsonResponse({"ResultCode": 0, "ResultDesc": "Accepted"})

        # ── 1. Validate tenant ─────────────────────────────────────────────────
        try:
            Client.objects.get(schema_name=schema_slug)
        except Client.DoesNotExist:
            logger.error("[C2B Confirmation] Unknown tenant slug: %s", schema_slug)
            return JsonResponse({"ResultCode": 0, "ResultDesc": "Accepted"})

        # ── 2. Parse payload ───────────────────────────────────────────────────
        try:
            data = json.loads(request.body.decode())
            logger.info("[C2B Confirmation] Data: %s", json.dumps(data, indent=2))
        except (json.JSONDecodeError, UnicodeDecodeError):
            logger.error("[C2B Confirmation] Invalid JSON body")
            return JsonResponse({"ResultCode": 0, "ResultDesc": "Accepted"})

        trans_id        = data.get("TransID")
        raw_trans_time  = data.get("TransTime")
        bill_ref_number = data.get("BillRefNumber", "").strip()

        if not trans_id:
            logger.error("[C2B Confirmation] Missing TransID")
            return JsonResponse({"ResultCode": 0, "ResultDesc": "Accepted"})

        try:
            trans_time = make_aware(datetime.strptime(raw_trans_time, "%Y%m%d%H%M%S"))
        except (ValueError, TypeError):
            logger.error("[C2B Confirmation] Invalid TransTime: %s", raw_trans_time)
            return JsonResponse({"ResultCode": 0, "ResultDesc": "Accepted"})

        trans_amount = Decimal(str(data.get("TransAmount", "0.00")))
        business_short_code = data.get("BusinessShortCode")

        # ── 3. Persist transaction + route ─────────────────────────────────────
        try:
            with schema_context(schema_slug):
                from finance.models.c2b_transactions import MpesaC2BTransaction
                from integrations.models.mpesa_config import TenantMpesaConfig

                # M-Pesa callbacks are unsigned — the only thing standing between
                # an attacker who knows/guesses this tenant's slug and a forged
                # "payment confirmed" credit is checking that the shortcode in
                # the payload actually matches this tenant's configured one.
                # Without this, anyone could POST a fake TransID/BillRefNumber
                # to this URL and have it routed as a real loan repayment or
                # savings deposit. A tenant may have several paybills, all
                # registered to this same URL — any of them is accepted.
                config = TenantMpesaConfig.for_shortcode(business_short_code)
                if not config:
                    logger.error(
                        "[C2B Confirmation] Rejected — BusinessShortCode mismatch "
                        "for tenant %s (got=%s)",
                        schema_slug, business_short_code,
                    )
                    from lendpoint.common.security_alerts import SecurityAlertService
                    SecurityAlertService.alert(
                        "C2B shortcode mismatch",
                        f"tenant={schema_slug} got_shortcode={business_short_code}",
                        key=schema_slug,
                    )
                    return JsonResponse({"ResultCode": 0, "ResultDesc": "Accepted"})

                # The shortcode check alone isn't enough: a tenant's paybill is
                # public, and so is its slug (the subdomain). A confirmation
                # from outside Safaricom's ranges is saved for the record but
                # never credited, never booked to suspense, and never
                # overwrites a real TransID. A genuine payment held here by
                # mistake can be routed by hand with _route(); none has been
                # seen in production.
                if not from_safaricom and settings.MPESA_ENFORCE_CALLBACK_IPS:
                    source_ip = get_callback_source_ip(request)
                    MpesaC2BTransaction.objects.get_or_create(
                        trans_id=trans_id,
                        defaults={
                            "transaction_type":    data.get("TransactionType"),
                            "trans_amount":        trans_amount,
                            "trans_time":          trans_time,
                            "raw_trans_time":      raw_trans_time,
                            "business_short_code": business_short_code,
                            "bill_ref_number":     bill_ref_number,
                            "msisdn":              data.get("MSISDN"),
                            "first_name":          data.get("FirstName", ""),
                            "middle_name":         data.get("MiddleName", ""),
                            "last_name":           data.get("LastName", ""),
                            "status":              "pending",
                            "is_validated":        False,
                        },
                    )
                    logger.error(
                        "[C2B Confirmation] HELD — source_ip=%s is not Safaricom; "
                        "%s KES %s bill_ref=%s saved as pending, not credited",
                        source_ip, trans_id, trans_amount, bill_ref_number,
                    )
                    from lendpoint.common.security_alerts import SecurityAlertService
                    SecurityAlertService.alert(
                        "C2B forged source",
                        f"tenant={schema_slug} ip={source_ip} trans={trans_id} amt={trans_amount}",
                        key=f"{schema_slug}:{source_ip}",
                    )
                    return JsonResponse({"ResultCode": 0, "ResultDesc": "Accepted"})

                c2b_tx, created = MpesaC2BTransaction.objects.update_or_create(
                    trans_id=trans_id,
                    defaults={
                        "transaction_type":    data.get("TransactionType"),
                        "trans_amount":        trans_amount,
                        "trans_time":          trans_time,
                        "raw_trans_time":      raw_trans_time,
                        "business_short_code": data.get("BusinessShortCode"),
                        "bill_ref_number":     bill_ref_number,
                        "msisdn":              data.get("MSISDN"),
                        "first_name":          data.get("FirstName", ""),
                        "middle_name":         data.get("MiddleName", ""),
                        "last_name":           data.get("LastName", ""),
                        "status":              "completed",
                        "is_validated":        True,
                    },
                )

                logger.info(
                    "[C2B Confirmation] Transaction %s | created=%s | amount=KES %s",
                    trans_id, created, trans_amount,
                )

                self._route(c2b_tx)

        except Exception:
            logger.exception("[C2B Confirmation] Error processing callback")

        logger.info("=" * 80)
        return JsonResponse({"ResultCode": 0, "ResultDesc": "Confirmation received successfully"})

    # ── Routing ────────────────────────────────────────────────────────────────

    def _route(self, c2b_tx):
        """
        Credit the payment to a loan, or leave it on Reconciliation → Unmatched
        payments. Every payment ends up in exactly one place:

          - already handled (M-Pesa re-sent the confirmation) → nothing
          - the echo of an STK push that already credited the loan → the push
            gets this real receipt, nothing is credited again
          - the echo of an STK push still waiting for its callback → credit the
            push's loan now and mark the push paid, so its late callback or the
            STK query fallback doesn't credit it again
          - matched by open_loan_for_payment() → that loan
          - no match, or crediting failed → Unmatched payments
        """
        from finance.services.reconciliation_service import record_unmatched_c2b

        if self._already_handled(c2b_tx):
            logger.info("[C2B Confirmation] %s already handled — repeat confirmation ignored", c2b_tx.trans_id)
            return
        try:
            with transaction.atomic():
                if self._route_locked(c2b_tx):
                    return
        except Exception:
            if self._already_handled(c2b_tx):        # e.g. credited by a concurrent STK callback
                logger.info("[C2B Confirmation] %s credited elsewhere meanwhile", c2b_tx.trans_id)
                return
            logger.exception("[C2B Confirmation] Crediting %s failed — moving it to Unmatched payments",
                             c2b_tx.trans_id)
        record_unmatched_c2b(c2b_tx)

    @staticmethod
    def _already_handled(c2b_tx):
        from django.db.models import Q
        from finance.models.general_ledger import GeneralLedger
        from finance.models.reconciliation import SuspenseItem

        return (
            GeneralLedger.objects.filter(Q(mpesa_receipt=c2b_tx.trans_id) | Q(c2b_transaction=c2b_tx)).exists()
            or SuspenseItem.objects.filter(c2b_transaction=c2b_tx).exists()
        )

    def _route_locked(self, c2b_tx):
        """True once the payment is credited (or was, via its STK push); False → Unmatched."""
        from integrations.services import stk_c2b_link as link
        from loans.services.repayment_allocation import OPEN_STATUSES, open_loan_for_payment

        stk = link.stk_for_c2b(c2b_tx)
        if stk is not None and stk.status == stk.TransactionStatus.COMPLETED:
            link.adopt_receipt(stk, c2b_tx.trans_id, c2b=c2b_tx)
            logger.info("[C2B Confirmation] %s is STK push %s, already credited — not crediting again",
                        c2b_tx.trans_id, stk.pk)
            return True

        routed = self._route_to_account(c2b_tx) if stk is None else None
        if routed is not None:
            return routed

        if stk is not None and stk.loan_application.loan_status in OPEN_STATUSES:
            loan, matched_by = stk.loan_application, "stk_push"
        else:
            loan, matched_by = open_loan_for_payment(c2b_tx.bill_ref_number, c2b_tx.msisdn)

        if loan is None:
            # A processing fee paid before the client's loan is disbursed
            # (loans.services.upfront_fee) — tie it to the waiting loan.
            from loans.services import upfront_fee
            if stk is None and upfront_fee.match_c2b(c2b_tx):
                logger.info("[C2B Confirmation] %s recorded as a processing fee paid before disbursement",
                            c2b_tx.trans_id)
                return True
            # The registration fee of a client waiting to be activated.
            from members.services import registration_fee
            if stk is None and registration_fee.match_c2b(c2b_tx):
                logger.info("[C2B Confirmation] %s recorded as a registration fee", c2b_tx.trans_id)
                return True
            logger.info(
                "[C2B Confirmation] No open loan matched bill_ref=%s (matched_by=%s) — "
                "left on Unmatched payments", c2b_tx.bill_ref_number, matched_by,
            )
            return False

        logger.info(
            "[C2B Confirmation] Routing to loan repayment | loan=%s | matched_by=%s | bill_ref=%s",
            loan.application_ref, matched_by, c2b_tx.bill_ref_number,
        )
        if not self._process_loan_repayment(loan=loan, c2b_tx=c2b_tx):
            return False
        if stk is not None and stk.loan_application_id == loan.pk:
            link.mark_paid_by_c2b(stk, c2b_tx)
        return True

    def _route_to_account(self, c2b_tx):
        """
        Account number <ID>#<code> (e.g. 30111222#REPO) → the client's account of
        that type (finance/services/member_accounts.py), not a loan.

        None → no account code, route as a loan repayment; True → credited;
        False → the code is known but the client isn't (→ Unmatched). Never
        falls through to paying a loan the client didn't name.
        """
        from finance.services.member_accounts import deposit, label, split_account_code
        from loans.services.repayment_allocation import member_for_payment

        reference, account_type = split_account_code(c2b_tx.bill_ref_number)
        if account_type is None:
            return None
        member, how = member_for_payment(reference, c2b_tx.msisdn)
        if member is None:
            logger.info("[C2B Confirmation] %s: no single client matches '%s' for the %s account — "
                        "left on Unmatched payments", c2b_tx.trans_id, reference, account_type.code)
            return False

        from finance.services import accounting_service as acct
        cash = acct.kopokopo_account_code() if c2b_tx.provider == "kopokopo" else acct.MPESA
        payer = f"{c2b_tx.first_name or ''} {c2b_tx.last_name or ''}".strip()
        deposit(
            member, account_type, c2b_tx.trans_amount, cash_account=cash, c2b_transaction=c2b_tx,
            mpesa_receipt=c2b_tx.trans_id, when=c2b_tx.trans_time,
            description=f"{self.channel_label} payment into {label(account_type)}" + (f" from {payer}" if payer else ""),
        )
        c2b_tx.status = "completed"
        c2b_tx.save(update_fields=["status", "updated_at"])
        logger.info("[C2B Confirmation] %s → %s's %s account (matched_by=%s)",
                    c2b_tx.trans_id, member.pk, account_type.code, how)
        return True

    # ── Loan repayment ─────────────────────────────────────────────────────────

    def _process_loan_repayment(self, loan, c2b_tx):
        """
        Allocate a C2B payment to a loan's repayment schedule and record
        the ledger entry.

        Everything runs in ONE atomic block inside an already-active schema_context.

        Order:
          1. Lock unpaid schedule rows, THEN the loan row (select_for_update)
             — schedule-before-loan matches the lock ordering used by
             PenaltyService._apply_penalty() and LoanRolloverService.rollover(),
             both of which lock schedule rows without a prior loan-row lock.
             Locking loan-then-schedule here (the old order) could deadlock
             against a penalty run or rollover that's mid-transaction holding
             a schedule lock and waiting on this loan row.
          2. Allocate payment to installments (LoanScheduleService)
             — updates installment rows but does NOT recalculate outstanding yet
          3. Record ledger entry (GeneralLedgerService.record_repayment)
             — calls loan.recalculate_outstanding_balance() and
               loan.update_completion_status() internally
        """
        from loans.models.loan_application import LoanApplication
        from loans.models.repayment_schedule import LoanRepaymentSchedule
        from loans.services.repayment_schedule_service import LoanScheduleService
        from finance.services.general_ledger_service import GeneralLedgerService

        try:
            with transaction.atomic():
                # Lock schedule rows first (see ordering note above), then the loan row.
                list(
                    LoanRepaymentSchedule.objects
                    .select_for_update()
                    .filter(loan=loan, is_paid=False)
                )

                loan = (
                    LoanApplication.objects
                    .select_for_update()
                    .get(pk=loan.pk)
                )

                active_statuses = [
                    LoanApplication.LoanStatus.DISBURSED,
                    LoanApplication.LoanStatus.ACTIVE,
                ]
                if loan.loan_status not in active_statuses:
                    logger.warning(
                        "[C2B Confirmation] Loan %s status changed to %s between routing and lock — "
                        "leaving the payment unmatched",
                        loan.application_ref, loan.loan_status,
                    )
                    return False

                # Step 1: Allocate payment to installment rows
                overpayment = LoanScheduleService.allocate_payment(
                    loan=loan,
                    amount=c2b_tx.trans_amount,
                )

                # Step 1b: Any amount beyond the outstanding installments goes
                # to the member's other open loans (spill-over, if the
                # organisation has it on), then the rest to their wallet —
                # otherwise it's recorded as cash received in the ledger but
                # never becomes usable by the member.
                from loans.services.repayment_allocation import spill_over
                description = f"{self.channel_label} repayment from {c2b_tx.first_name or ''} {c2b_tx.last_name or ''}".strip()
                spilled, overpayment = spill_over(
                    loan, overpayment, description=description, ledger_origin=self.ledger_origin,
                    mpesa_receipt=c2b_tx.trans_id, transaction_date=c2b_tx.trans_time,
                    c2b_transaction=c2b_tx,
                )
                LoanScheduleService.credit_overpayment(
                    loan=loan,
                    overpayment=overpayment,
                    description=f"Overpayment refund — loan {loan.application_ref}",
                    c2b_transaction=c2b_tx,
                    mpesa_receipt=f"{c2b_tx.trans_id}-overpay",
                )

                # Step 2: Record ledger entry; this also recalculates outstanding
                # balance and closes the loan if fully paid.
                # transaction_date=c2b_tx.trans_time — the actual M-Pesa payment
                # instant (parsed from the callback's TransTime) — not the default
                # timezone.now(), which is when this callback happened to be
                # *processed*. Without this, a payment made late at night could
                # land in the ledger under the next calendar day if the callback
                # was delayed, so it wouldn't match a manual repayment backdated
                # to the day the member actually paid.
                GeneralLedgerService.record_repayment(
                    member=loan.applicant,
                    loan=loan,
                    amount=c2b_tx.trans_amount - spilled,
                    c2b_transaction=c2b_tx,
                    mpesa_receipt=c2b_tx.trans_id,
                    description=description,
                    ledger_origin=self.ledger_origin,
                    transaction_date=c2b_tx.trans_time,
                )

                loan.refresh_from_db()
                logger.info(
                    "[C2B Confirmation] Loan %s | outstanding=KES %s | status=%s",
                    loan.application_ref,
                    loan.outstanding_balance,
                    loan.loan_status,
                )
                return True

        except Exception:
            logger.exception(
                "[C2B Confirmation] Error processing repayment for loan %s",
                getattr(loan, "application_ref", "unknown"),
            )
            raise
