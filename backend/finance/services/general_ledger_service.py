# finance/services/general_ledger_service.py
from __future__ import annotations

import logging
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation
from typing import Optional

from django.db import connection, transaction, IntegrityError
from django.db.models import Sum, Q
from django.utils import timezone

from finance.models.general_ledger import GeneralLedger
from members.models.member import Member
from loans.models.loan_application import LoanApplication

logger = logging.getLogger("finance.general_ledger_service")


# ── Money helper ───────────────────────────────────────────────────────────────

def _q(amount) -> Decimal:
    """
    Coerce any numeric value to Decimal rounded to 2 dp (ROUND_HALF_UP).
    Uses str() to avoid float → Decimal precision issues.
    Raises ValueError on non-numeric input.
    """
    if amount is None:
        return Decimal("0.00")
    try:
        return Decimal(str(amount)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, TypeError) as exc:
        raise ValueError(f"Invalid monetary amount: {amount!r}") from exc


# ── Service ────────────────────────────────────────────────────────────────────

class GeneralLedgerService:
    """
    Single point of authority for all GeneralLedger writes.

    Rules:
      - ONLY this service creates GeneralLedger rows.
      - ONLY this service updates member.account_balance.
      - All writes happen inside transaction.atomic() with member row locked
        via select_for_update() to prevent concurrent balance corruption.
      - Idempotency is enforced at two levels:
          1. Pre-check query (fast path)
          2. DB unique constraint on (mpesa_receipt, transaction_type) — hard guarantee
    """

    # ── Internal helpers ───────────────────────────────────────────────────────

    @staticmethod
    def _last_balance(member: Member) -> Decimal:
        """
        Return balance_after from the most recent ledger entry for this member.
        Uses select_for_update() so concurrent writes block until this transaction
        commits — prevents two simultaneous payments from reading the same baseline.

        Must be called inside a transaction.atomic() block with member already locked.

        Known limitation: "most recent" means insertion order (-id), not
        transaction_date. A backdated manual repayment/disbursement chains off
        whatever was inserted last, not its chronological predecessor, so its
        balance_before/after can look out of order in a per-entry audit view.
        This does NOT affect correctness of the actual balance: get_member_balance()
        and reconcile_member_balance() sum credits/debits independent of order.
        Fixing the display would mean rewriting every entry's balance_before/after
        chronologically after each backdated insert — high-risk for a purely
        cosmetic gain, so it's intentionally left as-is.
        """
        last = (
            GeneralLedger.objects
            .select_for_update()
            .filter(member=member)
            # Wallet entries track their own separate balance
            # (MemberWalletAccount.balance, not member.account_balance) and
            # must not feed into the loan balance chain, or a wallet
            # credit/debit would look like a loan repayment to the next
            # disbursement/repayment call.
            .exclude(transaction_type__in=[
                GeneralLedger.TransactionType.WALLET_CREDIT,
                GeneralLedger.TransactionType.WALLET_DEBIT,
            ])
            .order_by("-id")
            .first()
        )
        return last.balance_after if last else Decimal("0.00")

    @staticmethod
    def _idempotency_check(
        member: Member,
        mpesa_receipt: Optional[str],
        transaction_type: str,
    ) -> bool:
        """
        Return True if a ledger entry already exists for this receipt + type.
        Callers should raise or return early if True.
        """
        if not mpesa_receipt:
            return False
        return GeneralLedger.objects.filter(
            member=member,
            mpesa_receipt=mpesa_receipt,
            transaction_type=transaction_type,
        ).exists()

    # ── Disbursement ───────────────────────────────────────────────────────────

    @staticmethod
    def record_disbursement(
        member: Member,
        loan: Optional[LoanApplication],
        amount: Decimal,
        b2c_transaction=None,
        mpesa_receipt: Optional[str] = None,
        description: Optional[str] = None,
        user=None,
        ledger_origin: str = "mpesa_b2c_callback",
        transaction_date=None,
        reference: Optional[str] = None,
    ) -> GeneralLedger:
        """
        Record a disbursement (DEBIT — money leaves the platform).

        Responsibilities:
          - Create GeneralLedger DEBIT entry
          - Update member.account_balance cache
          - Set loan.disbursement_date and loan.loan_status = DISBURSED

        Does NOT touch loan.net_disbursement — that field is set during approval
        by _calculate_loan_details() and must not be modified here.

        Idempotent: raises ValueError if mpesa_receipt already recorded.
        """
        amount = _q(amount)
        if amount <= Decimal("0.00"):
            raise ValueError("Disbursement amount must be positive.")

        with transaction.atomic():
            # Lock member row — all balance reads/writes for this member
            # in this transaction are now serialized
            member = Member.objects.select_for_update().get(pk=member.pk)

            # ── Idempotency guard ──────────────────────────────────────────
            if GeneralLedgerService._idempotency_check(
                member, mpesa_receipt, GeneralLedger.TransactionType.DISBURSEMENT
            ):
                logger.warning(
                    "[Ledger] Duplicate disbursement receipt=%s member=%s — skipping",
                    mpesa_receipt, member.pk,
                )
                raise ValueError(
                    f"Disbursement already recorded for receipt {mpesa_receipt}"
                )

            # ── Running balance ────────────────────────────────────────────
            # DEBIT: member owes more → balance decreases (negative for loan accounts)
            balance_before = GeneralLedgerService._last_balance(member)
            balance_after  = _q(balance_before - amount)

            # ── Create ledger entry ────────────────────────────────────────
            try:
                entry = GeneralLedger.objects.create(
                    member=member,
                    entry_type=GeneralLedger.EntryType.DEBIT,
                    transaction_type=GeneralLedger.TransactionType.DISBURSEMENT,
                    amount=amount,
                    balance_before=balance_before,
                    balance_after=balance_after,
                    loan_application=loan,
                    b2c_transaction=b2c_transaction,
                    mpesa_receipt=mpesa_receipt,
                    description=description or (
                        f"Loan disbursement: {loan.application_ref}" if loan else "Loan disbursement"
                    ),
                    reference=reference or (loan.application_ref if loan else None),
                    ledger_origin=ledger_origin,
                    transaction_date=transaction_date or timezone.now(),
                )
            except IntegrityError:
                # DB-level unique constraint on (mpesa_receipt, transaction_type) fired
                # — treat as idempotent duplicate, not a real error
                logger.warning(
                    "[Ledger] DB unique constraint hit for receipt=%s — already recorded",
                    mpesa_receipt,
                )
                raise ValueError(
                    f"Disbursement already recorded for receipt {mpesa_receipt} (constraint)"
                )

            # ── Update member balance cache ────────────────────────────────
            member.account_balance = balance_after
            member.save(update_fields=["account_balance"])

            logger.info(
                "[Ledger] Disbursement recorded | member=%s | amount=KES %s | "
                "balance %s → %s | receipt=%s",
                member.pk, amount, balance_before, balance_after, mpesa_receipt,
            )

            # ── Update loan status — NOT net_disbursement ──────────────────
            # net_disbursement was already set correctly by _calculate_loan_details()
            # during approval. Writing it here would corrupt it (especially on retries).
            if loan:
                loan = LoanApplication.objects.select_for_update().get(pk=loan.pk)

                if loan.loan_status not in (
                    LoanApplication.LoanStatus.DISBURSED,
                    LoanApplication.LoanStatus.ACTIVE,
                ):
                    loan.disbursement_date = timezone.now()
                    loan.loan_status = LoanApplication.LoanStatus.DISBURSED
                    loan.save(update_fields=["disbursement_date", "loan_status"])
                    logger.info(
                        "[Ledger] Loan %s marked DISBURSED", loan.application_ref
                    )
                else:
                    logger.info(
                        "[Ledger] Loan %s already %s — skipping status update",
                        loan.application_ref, loan.loan_status,
                    )

            # A top-up: the old loan's balance came off this payout — close it now
            # (before the posting below, which reads topup_payoff).
            refinanced = []
            if loan is not None and loan.topup_of_id:
                from loans.services import topup_service
                refinanced = topup_service.settle(loan, amount, performed_by=getattr(user, "email", None))
                entry.loan_application = loan   # the posting must see the payoff just fixed

            # Double-entry books — no-op unless this tenant has accounting enabled.
            from finance.services import accounting_service
            accounting_service.hook_disbursement(entry)
            if refinanced:
                topup_service.retire_rows(refinanced)

            # Processing fee the client paid before disbursement → Fee Income now.
            if loan is not None and ledger_origin != "bulk_import":
                from loans.services import upfront_fee
                upfront_fee.settle(loan)
                # A registration fee withheld from this payout is paid now.
                from members.services import registration_fee
                registration_fee.on_disbursed(loan)

            # Commission for whoever brought the client in, on their first loan.
            # Never for loans imported from an old system.
            if loan is not None and ledger_origin != "bulk_import":
                from commissions.services.commission_service import CommissionService
                CommissionService.on_loan_disbursed(loan)

            return entry

    # ── Repayment ──────────────────────────────────────────────────────────────

    @staticmethod
    def record_repayment(
        member: Member,
        loan: Optional[LoanApplication],
        amount: Decimal,
        c2b_transaction=None,
        mpesa_receipt: Optional[str] = None,
        description: Optional[str] = None,
        user=None,
        ledger_origin: str = "mpesa_c2b_callback",
        transaction_date=None,
        transaction_type: Optional[str] = None,
        reference: Optional[str] = None,
        notify: bool = True,
    ) -> GeneralLedger:
        """
        Record a repayment CREDIT in the general ledger.

        notify:           False skips the borrower SMS/email (repayment confirmation /
                          loan-completed). Use for historic payments being imported.

        transaction_date: when provided (datetime), overrides timezone.now() as the
                          ledger entry's transaction_date.  Use for backdated manual
                          repayments.
        transaction_type: when provided, overrides TransactionType.REPAYMENT.  Use
                          "MANUAL_REPAYMENT" for staff-entered cash/bank payments.
        reference:        when provided, overrides the default loan.application_ref
                          reference field.  Use the payment reference number for
                          manual repayments.
        """
        amount = _q(amount)
        if amount <= Decimal("0.00"):
            raise ValueError("Repayment amount must be positive.")

        tx_type = transaction_type or GeneralLedger.TransactionType.REPAYMENT
        tx_date = transaction_date or timezone.now()

        newly_completed_loan_id = None
        partially_repaid_loan_id = None
        current_schema = connection.schema_name

        with transaction.atomic():
            member = Member.objects.select_for_update().get(pk=member.pk)

            # ── Idempotency guard ──────────────────────────────────────────
            if GeneralLedgerService._idempotency_check(
                member, mpesa_receipt, tx_type
            ):
                logger.warning(
                    "[Ledger] Duplicate repayment receipt=%s member=%s — skipping",
                    mpesa_receipt, member.pk,
                )
                raise ValueError(
                    f"Repayment already recorded for receipt {mpesa_receipt}"
                )

            # ── Running balance ────────────────────────────────────────────
            # CREDIT: member paid in → balance increases (reduces negative debt balance)
            balance_before = GeneralLedgerService._last_balance(member)
            balance_after  = _q(balance_before + amount)

            # ── Create ledger entry ────────────────────────────────────────
            try:
                entry = GeneralLedger.objects.create(
                    member=member,
                    entry_type=GeneralLedger.EntryType.CREDIT,
                    transaction_type=tx_type,
                    amount=amount,
                    balance_before=balance_before,
                    balance_after=balance_after,
                    loan_application=loan,
                    c2b_transaction=c2b_transaction,
                    mpesa_receipt=mpesa_receipt,
                    description=description or (
                        f"Loan repayment: {loan.application_ref}" if loan else "Loan repayment"
                    ),
                    reference=reference or (loan.application_ref if loan else None),
                    ledger_origin=ledger_origin,
                    transaction_date=tx_date,
                )
            except IntegrityError:
                logger.warning(
                    "[Ledger] DB unique constraint hit for repayment receipt=%s",
                    mpesa_receipt,
                )
                raise ValueError(
                    f"Repayment already recorded for receipt {mpesa_receipt} (constraint)"
                )

            # ── Update member balance cache ────────────────────────────────
            member.account_balance = balance_after
            member.save(update_fields=["account_balance"])

            logger.info(
                "[Ledger] Repayment recorded | member=%s | amount=KES %s | "
                "balance %s → %s | receipt=%s",
                member.pk, amount, balance_before, balance_after, mpesa_receipt,
            )

            # ── Update loan outstanding balance & completion ───────────────
            if loan:
                loan = LoanApplication.objects.select_for_update().get(pk=loan.pk)
                was_complete = loan.payment_complete

                # Recalculate from schedule (single aggregate query — source of truth)
                # Schedule rows must already be updated by the caller before this point
                loan.recalculate_outstanding_balance()
                loan.update_completion_status()
                if loan.loan_status == LoanApplication.LoanStatus.CLOSED:
                    from loans.services.settlement_service import mark_paid_if_closed
                    mark_paid_if_closed(loan)

                logger.info(
                    "[Ledger] Loan %s | outstanding=KES %s | status=%s",
                    loan.application_ref,
                    loan.outstanding_balance,
                    loan.loan_status,
                )

                if loan.payment_complete and not was_complete:
                    newly_completed_loan_id = loan.pk
                else:
                    partially_repaid_loan_id = loan.pk

            # Double-entry books — no-op unless this tenant has accounting enabled.
            # After the schedule/status updates above, so the split sees this payment.
            from finance.services import accounting_service
            accounting_service.hook_repayment(entry)

            # Staff commission on the interest this payment collected (never raises).
            from commissions.services.commission_service import CommissionService
            CommissionService.on_repayment(entry)

        if not notify:
            return entry

        if newly_completed_loan_id is not None:
            # Outside the atomic block — Celery worker (possibly a separate
            # process) must see the committed loan/ledger rows when it runs.
            from loans.tasks.loan_completion_notification import send_loan_completion_notification_task
            send_loan_completion_notification_task.delay(
                tenant_schema=current_schema,
                loan_id=newly_completed_loan_id,
            )
        elif partially_repaid_loan_id is not None:
            # Balance + next due date SMS — skipped when the loan just closed,
            # since loan_fully_repaid covers that case instead.
            from loans.tasks.repayment_notification import send_repayment_confirmation_task
            send_repayment_confirmation_task.delay(
                tenant_schema=current_schema,
                loan_id=partially_repaid_loan_id,
                amount_paid=str(amount),
            )

        return entry

    # ── Reversal ───────────────────────────────────────────────────────────────

    @staticmethod
    def record_reversal(original: GeneralLedger, amount: Decimal, description: str, user=None) -> GeneralLedger:
        """
        Take a repayment back off a member (Reconciliation → reverse): a
        REVERSAL DEBIT on their loan-balance chain, mirroring the CREDIT the
        repayment wrote. The caller has already taken the money back off the
        schedule (and wallet) — this records it and refreshes the loan.
        """
        amount = _q(amount)
        if amount <= Decimal("0.00"):
            raise ValueError("Reversal amount must be positive.")
        with transaction.atomic():
            member = Member.objects.select_for_update().get(pk=original.member_id)
            balance_before = GeneralLedgerService._last_balance(member)
            balance_after = _q(balance_before - amount)
            entry = GeneralLedger.objects.create(
                member=member,
                entry_type=GeneralLedger.EntryType.DEBIT,
                transaction_type=GeneralLedger.TransactionType.REVERSAL,
                amount=amount,
                balance_before=balance_before,
                balance_after=balance_after,
                loan_application=original.loan_application,
                description=description,
                reference=original.mpesa_receipt or original.reference,
                ledger_origin="reconciliation",
                transaction_date=timezone.now(),
                is_reconciled=True,
                reconciled_at=timezone.now(),
                reconciled_by=user,
            )
            member.account_balance = balance_after
            member.save(update_fields=["account_balance"])
            logger.info(
                "[Ledger] Reversal recorded | member=%s | amount=KES %s | of entry %s",
                member.pk, amount, original.pk,
            )
            return entry

    # ── Wallet ─────────────────────────────────────────────────────────────────

    @staticmethod
    def record_wallet_transaction(
        member: Member,
        amount: Decimal,
        transaction_type: str,
        balance_before: Decimal,
        balance_after: Decimal,
        c2b_transaction=None,
        mpesa_receipt: Optional[str] = None,
        description: Optional[str] = None,
        reference: Optional[str] = None,
        ledger_origin: str = "wallet_service",
        transaction_date=None,
    ) -> Optional[GeneralLedger]:
        """
        Record a wallet credit/debit as an audit entry in GeneralLedger.

        Unlike record_disbursement/record_repayment, this does NOT update
        member.account_balance (that field caches the loan-debt balance only)
        and does NOT chain off _last_balance(member). balance_before/after here
        reflect MemberWalletAccount.balance — a separate pool of money — and
        must be passed in by the caller (WalletService), which already
        computed them under its own account-level lock.
        """
        if transaction_type not in (
            GeneralLedger.TransactionType.WALLET_CREDIT,
            GeneralLedger.TransactionType.WALLET_DEBIT,
        ):
            raise ValueError(f"Invalid wallet transaction_type: {transaction_type}")

        amount = _q(amount)
        if amount <= Decimal("0.00"):
            raise ValueError("Wallet transaction amount must be positive.")

        entry_type = (
            GeneralLedger.EntryType.CREDIT
            if transaction_type == GeneralLedger.TransactionType.WALLET_CREDIT
            else GeneralLedger.EntryType.DEBIT
        )

        if GeneralLedgerService._idempotency_check(member, mpesa_receipt, transaction_type):
            logger.warning(
                "[Ledger] Duplicate wallet %s receipt=%s member=%s — skipping",
                transaction_type, mpesa_receipt, member.pk,
            )
            return None

        try:
            entry = GeneralLedger.objects.create(
                member=member,
                entry_type=entry_type,
                transaction_type=transaction_type,
                amount=amount,
                balance_before=_q(balance_before),
                balance_after=_q(balance_after),
                c2b_transaction=c2b_transaction,
                mpesa_receipt=mpesa_receipt,
                description=description or f"Wallet {transaction_type.lower()}",
                reference=reference,
                ledger_origin=ledger_origin,
                transaction_date=transaction_date or timezone.now(),
            )
        except IntegrityError:
            logger.warning(
                "[Ledger] DB unique constraint hit for wallet receipt=%s", mpesa_receipt
            )
            return None

        logger.info(
            "[Ledger] Wallet %s recorded | member=%s | amount=KES %s | balance %s → %s",
            transaction_type, member.pk, amount, balance_before, balance_after,
        )
        return entry

    # ── Balance queries ────────────────────────────────────────────────────────

    @staticmethod
    def get_member_balance(member: Member) -> Decimal:
        """
        Calculate true balance from ledger (source of truth).
        Formula: total_credits - total_debits across all ledger entries.
        """
        agg = GeneralLedger.objects.filter(member=member).aggregate(
            total_credits=Sum(
                "amount", filter=Q(entry_type=GeneralLedger.EntryType.CREDIT)
            ),
            total_debits=Sum(
                "amount", filter=Q(entry_type=GeneralLedger.EntryType.DEBIT)
            ),
        )
        credits = agg.get("total_credits") or Decimal("0.00")
        debits  = agg.get("total_debits")  or Decimal("0.00")
        return _q(credits - debits)

    @staticmethod
    def reconcile_member_balance(member: Member, user=None) -> dict:
        """
        Rebuild member.account_balance from ledger and create an ADJUSTMENT
        entry if the cache has drifted.

        Returns a dict describing the action taken:
          {"status": "ok",       "balance": Decimal}
          {"status": "adjusted", "difference": Decimal, "entry": GeneralLedger}
        """
        calculated = GeneralLedgerService.get_member_balance(member)
        cached     = _q(member.account_balance or Decimal("0.00"))
        diff       = _q(calculated - cached)

        if abs(diff) <= Decimal("0.01"):
            return {"status": "ok", "balance": calculated}

        with transaction.atomic():
            member = Member.objects.select_for_update().get(pk=member.pk)

            entry = GeneralLedger.objects.create(
                member=member,
                entry_type=(
                    GeneralLedger.EntryType.CREDIT
                    if diff > 0
                    else GeneralLedger.EntryType.DEBIT
                ),
                transaction_type=GeneralLedger.TransactionType.ADJUSTMENT,
                amount=abs(diff),
                balance_before=cached,
                balance_after=calculated,
                description=f"Balance reconciliation — {timezone.now().date()}",
                reference=f"recon-{timezone.now().date()}",
                ledger_origin="reconciliation",
                transaction_date=timezone.now(),
                is_reconciled=True,
                reconciled_at=timezone.now(),
                reconciled_by=user,
            )

            member.account_balance = calculated
            member.save(update_fields=["account_balance"])

            logger.info(
                "[Ledger] Reconciliation | member=%s | cached=%s → correct=%s | diff=%s",
                member.pk, cached, calculated, diff,
            )

            return {"status": "adjusted", "difference": diff, "entry": entry}

    @staticmethod
    def get_member_statement(
        member: Member,
        start_date=None,
        end_date=None,
    ):
        """Return ordered ledger entries for a member, optionally date-filtered."""
        qs = GeneralLedger.objects.filter(member=member)
        if start_date:
            qs = qs.filter(transaction_date__gte=start_date)
        if end_date:
            qs = qs.filter(transaction_date__lte=end_date)
        return qs.order_by("transaction_date", "id")