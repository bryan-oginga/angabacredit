"""
ussd/tasks/generate_mini_statement.py
"""

import logging
import os
from datetime import timedelta
from decimal import Decimal

from celery import shared_task
from django.utils import timezone
from django_tenants.utils import schema_context

from ussd.utils.dispatch_notifications import _dispatch_notifications

logger = logging.getLogger("ussd.tasks.mini_statement")


@shared_task(
    bind=True,
    name="ussd.generate_mini_statement",
    max_retries=3,
    default_retry_delay=60,
    acks_late=True,
    reject_on_worker_lost=True,
)
def generate_mini_statement_task(self, member_id: int, months: int, schema_name: str):
    from ussd.utils.generate_pdf import _generate_pdf
    from notifications.services.dispatcher import NotificationDispatcher

    pdf_path = None  # ensure finally block is always safe

    try:
        with schema_context(schema_name):
            # ── Load member ────────────────────────────────────────────
            from members.models.member import Member
            try:
                member = (
                    Member.objects
                    .select_related("tenant_user", "tenant_user__user")
                    .get(id=member_id)
                )
            except Member.DoesNotExist:
                logger.error(f"[MiniStatement] Member {member_id} not found in {schema_name}")
                return

            tenant_user = member.tenant_user
            global_user = tenant_user.user

            # ── Load transactions ──────────────────────────────────────
            transactions = _get_transactions(member, months)

            # ── Build summary figures ──────────────────────────────────
            # GeneralLedger.amount is ALWAYS positive.
            # Direction is determined by entry_type: DEBIT = out, CREDIT = in.
            # TransactionType codes are uppercase: "DISBURSEMENT", "REPAYMENT", etc.
            total_disbursed = sum(
                t.amount for t in transactions
                if t.transaction_type == "DISBURSEMENT"
            )
            total_repaid = sum(
                t.amount for t in transactions
                if t.transaction_type == "REPAYMENT"
            )
            # current_balance = latest balance_after on the most recent entry
            # (safer than computing disbursed - repaid, which ignores fees/adjustments)
            if transactions:
                current_balance = transactions[0].balance_after  # ordered by -transaction_date
            else:
                current_balance = Decimal("0.00")

            # ── Generate PDF ───────────────────────────────────────────
            pdf_path, pdf_password = _generate_pdf(
                member=member,
                tenant_user=tenant_user,
                transactions=transactions,
                months=months,
                total_repaid=total_repaid,
                current_balance=current_balance,
                schema_name=schema_name,
            )

            # ── Dispatch notifications ─────────────────────────────────
            # Must stay inside schema_context — NotificationDispatcher
            # queries tenant-scoped tables (NotificationPreferences, SMSConfig).
            _dispatch_notifications(
                member=member,
                tenant_user=tenant_user,
                global_user=global_user,
                pdf_path=pdf_path,
                pdf_password=pdf_password,
                months=months,
                transaction_count=len(transactions),
                current_balance=current_balance,
                schema_name=schema_name,
            )

    except Exception as exc:
        logger.exception(
            f"[MiniStatement] Task failed — member={member_id} schema={schema_name}"
        )
        raise self.retry(exc=exc)

    finally:
        # ── Clean up temp PDF ──────────────────────────────────────────
        try:
            if pdf_path and os.path.exists(pdf_path):
                os.remove(pdf_path)
                logger.debug(f"[MiniStatement] Cleaned up temp PDF: {pdf_path}")
        except Exception:
            logger.warning(f"[MiniStatement] Could not clean up temp file: {pdf_path}")


def _get_transactions(member, months: int) -> list:
    """Fetch ledger entries for the member over the given period."""
    from finance.models.general_ledger import GeneralLedger

    start_date = timezone.now() - timedelta(days=months * 30)
    try:
        return list(
            GeneralLedger.objects
            .filter(member=member, transaction_date__gte=start_date)
            .order_by("-transaction_date")
        )
    except Exception:
        logger.exception(f"[MiniStatement] Transaction fetch failed for member={member.id}")
        return []